import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import shortuuid
from cryptography.fernet import Fernet
from falcon import testing
import test_base
from api import customer_connections as c
from api.shared.db import DB
from api.migrations import add_customer_connections as migration


class TestCustomerConnections(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.owner=self.user_cookie['cid']
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.key=Path(self.temp.name)/'key';self.key.write_bytes(Fernet.generate_key());self.key.chmod(0o600)
        self.env=patch.dict(os.environ,{'CUSTOMER_CONNECTIONS_KEY_FILE':str(self.key)});self.env.start();self.addCleanup(self.env.stop)
        self.other=shortuuid.uuid()
        self.db.execute('insert into companies(id,cid,data) values(%s,%s,%s)',self.other,self.admin_cookie['cid'],{'name':'Owned connection fixture','admin':False})
        self.clear();self.addCleanup(self.clear)
        self.addCleanup(lambda:self.db.execute('delete from companies where id=%s',self.other))
    def clear(self):
        for table in ('customer_connections','customer_connection_audit'):
            self.db.execute('delete from '+table+' where owner_cid=any(%s)',[self.owner,self.other])
    def headers(self,other=False,**extra):
        cookie=self.admin_cookie if other else self.user_cookie
        return {'X-Auth-UID':cookie['uid'],'X-Auth-Cookie':cookie['id'],c.ACTION_HEADER:'1',**({'X-Auth-Impersonate':self.other} if other else {}),**extra}
    def config(self,provider='postmark',**extra):
        return {**c.DEFAULTS[provider],**({'username':'owned-access','password':'owned-secret-value'} if provider=='postmark' else {'token':'owned-token-value'}),'revision':0,**extra}
    def save(self,provider='postmark',doc=None,other=False):
        return self.simulate_put('/api/customer-connections/'+provider,json=doc or self.config(provider),headers=self.headers(other))
    def read(self,other=False):
        return self.simulate_get('/api/customer-connections',headers=self.headers(other))
    def remove(self,provider,revision):
        return self.simulate_post('/api/customer-connections/'+provider+'/remove',json={'revision':revision},headers=self.headers())
    def test_migration_is_additive_and_repeatable(self):
        self.assertEqual(self.save().status_code,200)
        migration.run(self.db)
        self.assertEqual(c.current(self.db,self.owner,'postmark')[1],1)
        self.assertTrue(self.db.single("select count(*) from migrations where name='add_customer_connections'"))
    def test_both_providers_roundtrip_encrypted_and_write_only(self):
        for provider in c.PROVIDERS:
            result=self.save(provider);self.assertEqual(result.status_code,200,result.text)
            self.assertTrue(result.json['configured']);self.assertFalse(result.json['verified'])
            row=c.current(self.db,self.owner,provider)
            secret='owned-secret-value' if provider=='postmark' else 'owned-token-value'
            self.assertNotIn(secret,row[3]);self.assertNotIn(secret,json.dumps(row[2]))
            self.assertEqual(c.unseal(self.owner,row[0],provider,row[2],row[3]),secret)
            read=self.read();self.assertEqual(read.status_code,200,read.text)
            self.assertIn('no-store',read.headers['cache-control'])
            self.assertNotIn(secret,read.text);self.assertNotIn(row[3],read.text)
            self.assertNotIn('secret',json.dumps(self.db.execute('select action,revision from customer_connection_audit where owner_cid=%s',self.owner).fetchall()))
    def test_omitted_secret_preserved_replacement_changes_and_blank_rejected(self):
        self.save();before=c.current(self.db,self.owner,'postmark')
        doc={**before[2],'revision':1}
        self.assertEqual(self.save(doc=doc).status_code,200)
        self.assertEqual(c.current(self.db,self.owner,'postmark')[3],before[3])
        for bad in ('','   ','********','bad\r\nsecret'):
            self.assertEqual(self.save(doc={**doc,'revision':2,'password':bad}).status_code,400)
        result=self.save(doc={**doc,'revision':2,'password':'new-fixture-secret'})
        self.assertEqual(result.status_code,200,result.text)
        row=c.current(self.db,self.owner,'postmark');self.assertNotEqual(row[3],before[3])
        self.assertEqual(c.unseal(self.owner,row[0],'postmark',row[2],row[3]),'new-fixture-secret')
    def test_server_username_stream_and_auth_changes_require_fresh_secret(self):
        self.save('ntfy')
        row=c.current(self.db,self.owner,'ntfy')
        for changes in ({'server_url':'https://notify.example.com'},{'auth_mode':'password','username':'owned'}):
            doc={**row[2],'revision':1,**changes}
            self.assertEqual(self.save('ntfy',doc).status_code,400)
        result=self.save('ntfy',{**row[2],'revision':1,'server_url':'https://notify.example.com','auth_mode':'password','username':'owned','password':'new-password'})
        self.assertEqual(result.status_code,200,result.text)
        new=c.current(self.db,self.owner,'ntfy')
        self.assertEqual(c.unseal(self.owner,new[0],'ntfy',new[2],new[3]),'new-password')
        self.save()
        p=c.current(self.db,self.owner,'postmark')
        for changes in ({'username':'other'},{'stream_id':'different'}):
            self.assertEqual(self.save(doc={**p[2],'revision':1,**changes}).status_code,400)
    def test_topic_change_retains_secret_and_removal_preserves_revision_barrier(self):
        self.save('ntfy');row=c.current(self.db,self.owner,'ntfy')
        self.assertEqual(self.save('ntfy',{**row[2],'revision':1,'default_topic':'owned-test'}).status_code,200)
        self.assertEqual(c.current(self.db,self.owner,'ntfy')[3],row[3])
        result=self.remove('ntfy',2);self.assertEqual(result.status_code,200,result.text)
        self.assertFalse(result.json['configured']);self.assertIsNone(c.current(self.db,self.owner,'ntfy')[3])
        self.assertEqual(self.save('ntfy').status_code,409)
        self.assertEqual(self.save('ntfy',self.config('ntfy',revision=3)).status_code,200)
        self.assertEqual(self.remove('ntfy',2).status_code,409)
        self.assertTrue(c.current(self.db,self.owner,'ntfy')[3])
    def test_account_isolation_impersonation_and_no_owner_injection(self):
        self.assertEqual(self.save(other=True).status_code,200)
        self.assertFalse(self.read().json['connections'][0]['configured'])
        self.assertEqual(self.save().status_code,200)
        self.assertNotEqual(c.current(self.db,self.owner,'postmark')[0],c.current(self.db,self.other,'postmark')[0])
        self.assertEqual(self.save(doc=self.config(owner_cid=self.other)).status_code,400)
        self.assertEqual(self.read(other=True).status_code,200)
        self.assertEqual(self.simulate_get('/api/customer-connections',headers={'X-Auth-UID':self.admin_cookie['uid'],'X-Auth-Cookie':self.admin_cookie['id']}).status_code,401)
        self.assertEqual(self.simulate_put('/api/customer-connections/other',json={},headers=self.headers()).status_code,404)
    def test_session_account_moves_role_revocation_and_foreign_provider_denied(self):
        uid=self.user_cookie['uid'];old=self.db.users.get(uid)['cid']
        try:
            self.db.execute('update users set cid=%s where id=%s',self.other,uid)
            self.assertEqual(self.read().status_code,401)
        finally:self.db.execute('update users set cid=%s where id=%s',old,uid)
        admin=self.admin_cookie['uid'];old_admin=self.db.users.get(admin).get('admin',False)
        try:
            self.db.users.patch(admin,{'admin':False})
            self.assertEqual(self.read(other=True).status_code,401)
        finally:self.db.users.patch(admin,{'admin':old_admin})
        old_parent=self.db.single('select cid from companies where id=%s',self.other)
        try:
            self.db.execute('update companies set cid=%s where id=%s','foreign-provider',self.other)
            self.assertEqual(self.read(other=True).status_code,401)
        finally:self.db.execute('update companies set cid=%s where id=%s',old_parent,self.other)
        self.assertEqual(self.read().status_code,200)
    def test_mutations_require_action_header_and_bad_revisions_rejected(self):
        h=self.headers();h.pop(c.ACTION_HEADER)
        self.assertEqual(self.simulate_put('/api/customer-connections/postmark',json=self.config(),headers=h).status_code,403)
        for revision in (True,-1,'0',None):
            self.assertEqual(self.save(doc=self.config(revision=revision)).status_code,400)
        self.save()
        self.assertEqual(self.save().status_code,409)
        self.assertEqual(c.current(self.db,self.owner,'postmark')[1],1)
    def test_credential_and_destination_validation(self):
        cases=[{'smtp_host':'evil.example.com'},{'smtp_port':25},{'smtp_port':True},{'tls':'none'}, {'username':''},{'stream_id':'bad\r\nheader'},{'password':12},{'password':'x'*4097},{'revision':0,'extra':'secret'}]
        for extra in cases:
            with self.subTest(fields=list(extra)):
                self.assertEqual(self.save(doc=self.config(**extra)).status_code,400)
        for server in ('http://ntfy.sh','https://127.0.0.1','https://[::1]','https://localhost','https://notify.internal','https://user:pass@ntfy.sh','https://ntfy.sh/topic','https://ntfy.sh?token=secret','https://ntfy.sh#x','https://ntfy.sh:8080','https://ntfy.sh.','https://bad..example.com'):
            self.assertEqual(self.save('ntfy',self.config('ntfy',server_url=server)).status_code,400)
        for extra in ({'default_topic':'bad/topic'},{'default_topic':'x'*65},{'auth_mode':'none'},{'username':'unexpected'},{'password':'unexpected'},{'token':''}):
            self.assertEqual(self.save('ntfy',self.config('ntfy',**extra)).status_code,400)
    def test_missing_unsafe_and_tampered_keys_fail_closed(self):
        for path in (self.temp.name+'/missing',self.temp.name+'/directory'):
            Path(path).mkdir() if path.endswith('/directory') else None
            with patch.dict(os.environ,{'CUSTOMER_CONNECTIONS_KEY_FILE':path}):self.assertEqual(self.save().status_code,503)
        link=Path(self.temp.name)/'link';link.symlink_to(self.key)
        with patch.dict(os.environ,{'CUSTOMER_CONNECTIONS_KEY_FILE':str(link)}):self.assertEqual(self.save().status_code,503)
        self.key.chmod(0o644);self.assertEqual(self.save().status_code,503);self.key.chmod(0o600)
        self.assertIsNone(c.current(self.db,self.owner,'postmark'))
        self.save();row=c.current(self.db,self.owner,'postmark')
        for owner,ident,provider,config,encrypted in ((self.other,row[0],'postmark',row[2],row[3]),(self.owner,'other','postmark',row[2],row[3]),(self.owner,row[0],'ntfy',c.DEFAULTS['ntfy'],row[3]),(self.owner,row[0],'postmark',{**row[2],'username':'other'},row[3]),(self.owner,row[0],'postmark',row[2],row[3][:-5]+'wrong')):
            with self.assertRaises(c.SecretUnavailable):c.unseal(owner,ident,provider,config,encrypted)
    def test_encryption_is_nondeterministic(self):
        config=self.config();config,_=c.validate('postmark',config)
        self.assertNotEqual(c.seal(self.owner,'id','postmark',config,'same'),c.seal(self.owner,'id','postmark',config,'same'))
    def test_private_parser_bounds_and_never_logs_secret_bodies(self):
        with patch('api.app.log') as log:
            self.assertEqual(self.save().status_code,200)
            response=self.simulate_put('/api/customer-connections/postmark',body='{"password":"owned-log-secret",',headers={**self.headers(),'Content-Type':'application/json'})
            self.assertEqual(response.status_code,400)
            large=self.simulate_put('/api/customer-connections/postmark',body='x'*(128*1024+1),headers={**self.headers(),'Content-Type':'application/json'})
            self.assertEqual(large.status_code,400)
            self.assertNotIn('owned-secret-value',repr(log.mock_calls));self.assertNotIn('owned-log-secret',repr(log.mock_calls))
    def test_save_and_remove_have_no_transport_side_effects(self):
        with patch('smtplib.SMTP') as smtp,patch('requests.sessions.Session.request') as http,patch('api.shared.send.send_backend_mail') as send:
            self.assertEqual(self.save().status_code,200);self.assertEqual(self.save('ntfy').status_code,200)
            self.assertEqual(self.remove('ntfy',1).status_code,200)
            smtp.assert_not_called();http.assert_not_called();send.assert_not_called()
    def test_concurrent_initial_save_has_exactly_one_winner(self):
        def create(_):
            db=DB();db.set_cid(self.owner)
            req=testing.create_req(headers={c.ACTION_HEADER:'1'})
            req.context={'db':db,'admin':False,'api':False,'uid':self.user_cookie['uid'],'doc':self.config()}
            try:
                c.change(req,'postmark');return 200
            except c.falcon.HTTPConflict:return 409
            finally:db.close()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(create,range(2)))
        self.assertEqual(sorted(results),[200,409]);self.assertEqual(c.current(self.db,self.owner,'postmark')[1],1)
    def test_api_key_and_query_owner_cannot_access_connections(self):
        user=self.db.users.get(self.user_cookie['uid']);old=user.get('apikey');key=shortuuid.uuid()
        self.db.users.patch(user['id'],{'apikey':key})
        try:
            self.assertEqual(self.simulate_get('/api/customer-connections',headers={'X-Auth-APIKey':key}).status_code,400)
            self.assertEqual(self.simulate_put('/api/customer-connections/postmark',json=self.config(),headers={'X-Auth-APIKey':key,c.ACTION_HEADER:'1'}).status_code,400)
        finally:self.db.users.patch(user['id'],{'apikey':old})
        self.assertEqual(self.simulate_get('/api/customer-connections?owner='+self.other,headers=self.headers()).status_code,403)
    def test_sql_trace_does_not_log_credential_envelopes(self):
        with patch.dict(os.environ,{'sql_trace':'1'}),patch('api.shared.db.log') as log:
            self.assertEqual(self.save().status_code,200)
            self.assertNotIn('owned-secret-value',repr(log.mock_calls))
            self.assertNotIn('gAAAA',repr(log.mock_calls))
    def test_explicit_test_checks_saved_revision_only_and_is_rate_limited(self):
        self.save()
        result={'passed':True,'code':'postmark_authenticated','message':'Login accepted; no email sent.','message_sent':False}
        with patch('api.connection_checks.check_connection',return_value=result) as check:
            response=self.simulate_post('/api/customer-connections/postmark/test',json={'revision':1},headers=self.headers())
            self.assertEqual(response.status_code,200,response.text)
            self.assertTrue(response.json['passed']);self.assertFalse(response.json['message_sent'])
            self.assertIn('no-store',response.headers['cache-control'])
            check.assert_called_once_with('postmark',c.current(self.db,self.owner,'postmark')[2],'owned-secret-value')
            self.assertNotIn('owned-secret-value',response.text)
            self.assertEqual(self.simulate_post('/api/customer-connections/postmark/test',json={'revision':1},headers=self.headers()).status_code,429)
            self.assertEqual(check.call_count,1)
        self.assertEqual(c.current(self.db,self.owner,'postmark')[1],1)
        self.assertEqual(self.db.single("select count(*) from customer_connection_audit where owner_cid=%s and action='test'",self.owner),1)
    def test_test_rejects_unsaved_foreign_removed_and_unavailable_secrets_before_network(self):
        with patch('api.connection_checks.check_connection') as check:
            for doc in ({'revision':0},{'revision':1,'password':'unsubmitted'},{'revision':True}):
                self.assertEqual(self.simulate_post('/api/customer-connections/postmark/test',json=doc,headers=self.headers()).status_code,400)
            self.assertEqual(self.simulate_post('/api/customer-connections/postmark/test',json={'revision':1},headers=self.headers()).status_code,409)
            self.save()
            self.assertEqual(self.simulate_post('/api/customer-connections/postmark/test',json={'revision':2},headers=self.headers()).status_code,409)
            self.assertEqual(self.simulate_post('/api/customer-connections/postmark/test',json={'revision':1},headers=self.headers(True)).status_code,409)
            self.key.write_bytes(Fernet.generate_key())
            self.assertEqual(self.simulate_post('/api/customer-connections/postmark/test',json={'revision':1},headers=self.headers()).status_code,503)
            self.remove('postmark',1)
            self.assertEqual(self.simulate_post('/api/customer-connections/postmark/test',json={'revision':2},headers=self.headers()).status_code,400)
            check.assert_not_called()
    def test_test_retains_session_admin_header_and_owner_boundaries(self):
        self.save()
        with patch('api.connection_checks.check_connection') as check:
            for headers in ({},self.headers(**{c.ACTION_HEADER:'0'}),{'X-Auth-UID':self.admin_cookie['uid'],'X-Auth-Cookie':self.admin_cookie['id'],c.ACTION_HEADER:'1'}):
                self.assertIn(self.simulate_post('/api/customer-connections/postmark/test',json={'revision':1},headers=headers).status_code,(400,401,403))
            self.assertEqual(self.simulate_post('/api/customer-connections/postmark/test?owner='+self.other,json={'revision':1},headers=self.headers()).status_code,403)
            check.assert_not_called()
    def test_failed_provider_check_is_safe_does_not_change_secret_and_has_cooldown(self):
        self.save('ntfy');before=c.current(self.db,self.owner,'ntfy')
        with patch('api.connection_checks.check_connection',return_value={'passed':False,'code':'authentication_failed','message':'Login rejected.','message_sent':False}):
            response=self.simulate_post('/api/customer-connections/ntfy/test',json={'revision':1},headers=self.headers())
            self.assertEqual(response.status_code,200,response.text);self.assertFalse(response.json['passed'])
        self.assertEqual(c.current(self.db,self.owner,'ntfy'),before)
        self.assertFalse(self.read().json['connections'][1]['verified'])
