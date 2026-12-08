"""Versioned native token authenticity and compatibility, real database keys."""
import hashlib
import hmac
import shortuuid
import test_base
from api.shared.native_tokens import signing_key,verified_uid
from api.shared.send import encrypt

class NativeRecipientTokenSafety(test_base.TestBase):
    def setUp(self):
        super().setUp();self.sink=shortuuid.uuid();self.send=shortuuid.uuid();self.cid=self.user_cookie['cid']
        self.db.execute('insert into sinks(id,cid,data) values(%s,%s,%s)',self.sink,self.cid,{'name':'token fixture','accesskey':'first-key'})
        self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',self.send,self.cid,{'name':'token fixture','lists':[],'supplists':[]})
        self.key=signing_key(self.db,self.sink);self.uid=encrypt('owned@example.invalid')
    def tearDown(self):
        self.db.execute('delete from delivery_admissions where sink_id=%s',self.sink)
        for table in ('native_unsubscribe_keys','native_feedback_events','native_feedback_batches'):
            self.db.execute('delete from '+table+' where sink_id=%s',self.sink)
        self.db.execute('delete from sinks where id=%s',self.sink);self.db.execute('delete from campaigns where id=%s',self.send)
        super().tearDown()
    def token(self,send=None,uid=None):
        send=send or self.send;uid=uid or self.uid
        signature=hmac.new(bytes.fromhex(self.key),(send+':'+self.sink+':'+uid).encode(),hashlib.sha256).hexdigest()
        return 'v1.'+self.sink+'.'+uid+'.'+signature
    def test_key_is_stable_across_settings_and_api_password_rotation(self):
        token=self.token();self.assertEqual(verified_uid(self.db,self.send,token),self.uid)
        self.db.execute("update sinks set data=jsonb_set(data,'{accesskey}',%s) where id=%s",'"rotated-key"',self.sink)
        self.assertEqual(signing_key(self.db,self.sink),self.key)
        self.assertEqual(verified_uid(self.db,self.send,token),self.uid)
    def test_campaign_recipient_and_signature_tampering_are_rejected(self):
        token=self.token()
        for changed in (token.replace(self.uid,encrypt('other@example.invalid')),token[:-1]+('0' if token[-1]!='0' else '1'),token+'.extra'):
            self.assertIsNone(verified_uid(self.db,self.send,changed))
        self.assertIsNone(verified_uid(self.db,'other-send',token))
    def test_valid_signature_cannot_cross_sink_tenant_scope(self):
        self.db.execute('update campaigns set cid=%s where id=%s','foreign-owner',self.send)
        self.assertIsNone(verified_uid(self.db,self.send,self.token()))
    def test_customer_scoped_verification_accepts_its_parent_sink_only(self):
        parent=self.db.single('select cid from companies where id=%s',self.cid)
        self.assertTrue(parent);self.assertNotEqual(parent,self.cid)
        self.db.execute('update sinks set cid=%s where id=%s',parent,self.sink)
        before=self.db.get_cid();self.db.set_cid(self.cid)
        try:
            self.assertEqual(verified_uid(self.db,self.send,self.token()),self.uid)
            self.assertEqual(self.db.get_cid(),self.cid)
            self.db.execute('update sinks set cid=%s where id=%s','foreign-owner',self.sink)
            self.assertIsNone(verified_uid(self.db,self.send,self.token()))
        finally:self.db.set_cid(before)
    def test_legacy_tokens_remain_an_explicit_compatibility_path(self):
        self.assertEqual(verified_uid(self.db,self.send,self.uid),self.uid)
    def test_native_receiver_rejects_tampered_signed_token_before_suppression(self):
        doc={'accesskey':'first-key','format':1,'batch_id':'a'*32,
            'events':[{'j':'b'*32,'t':'unsub','c':self.send,'u':self.token()[:-1]+'x','n':1}],'statevents':[]}
        response=self.simulate_post('/api/events/'+self.sink,json=doc)
        self.assertEqual(response.status_code,202);self.assertEqual(response.json['status'],'held')
        self.assertIsNone(self.db.single('select true from unsublogs where cid=%s and email=%s',self.cid,'owned@example.invalid'))

    def test_signed_platform_link_applies_without_provider_tracking_and_is_idempotent(self):
        email='signed-'+shortuuid.uuid().lower()+'@example.invalid';self.uid=encrypt(email)
        lid=self.user_post('/api/lists',json={'name':'signed platform link'})['id']
        self.user_post('/api/lists/'+lid+'/feed',json={'email':email})
        params={'t':'unsub','c':self.send,'u':self.token(),'r':'native-tracking-id-not-in-provider-tables'}
        self.assertEqual(self.simulate_get('/l',params=params).status_code,200)
        self.assertIsNone(self.db.single('select unsubscribed from unsublogs where cid=%s and email=%s',self.cid,email))
        for _ in range(2):
            response=self.simulate_post('/l',params=params,body='List-Unsubscribe=One-Click',headers={'Content-Type':'application/x-www-form-urlencoded'})
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.headers['X-EDCOM-Unsubscribe-Applied'],'1')
        self.assertTrue(self.db.single('select unsubscribed from unsublogs where cid=%s and email=%s',self.cid,email))
        self.assertEqual(self.db.lists.get(lid)['unsubscribed'],1)

    def test_platform_head_confirms_without_changing_consent_or_engagement(self):
        email='head-'+shortuuid.uuid().lower()+'@example.invalid';self.uid=encrypt(email)
        lid=self.user_post('/api/lists',json={'name':'HEAD confirmation fixture'})['id']
        self.user_post('/api/lists/'+lid+'/feed',json={'email':email})
        before=self.db.single(f'select props from contacts."contacts_{self.cid}" where email=%s',email)
        params={'t':'unsub','c':self.send,'u':self.token()}
        response=self.simulate_head('/l',params=params)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.content,b'')
        self.assertNotIn('X-EDCOM-Unsubscribe-Applied',response.headers)
        self.assertEqual(self.db.single(f'select props from contacts."contacts_{self.cid}" where email=%s',email),before)
        self.assertIsNone(self.db.single('select unsubscribed from unsublogs where cid=%s and email=%s',self.cid,email))
        params['t']='open'
        self.assertEqual(self.simulate_head('/l',params=params).status_code,405)
        self.assertEqual(self.db.single(f'select count(*) from contacts."contact_open_logs_{self.cid}" where campid=%s',self.send),0)

    def test_tampered_signed_platform_link_cannot_apply(self):
        response=self.simulate_post('/l',params={'t':'unsub','c':self.send,'u':self.token()+'x'},body='confirm=1',headers={'Content-Type':'application/x-www-form-urlencoded'})
        self.assertEqual(response.status_code,400)
        self.assertIsNone(self.db.single('select unsubscribed from unsublogs where cid=%s and email=%s',self.cid,'owned@example.invalid'))

    def admit_recipient(self,email):
        lid=self.user_post('/api/lists',json={'name':'token contract fixture'})['id']
        self.user_post('/api/lists/'+lid+'/feed',json={'email':email})
        return self.simulate_post('/api/delivery-admissions/'+self.sink,json={
            'accesskey':'first-key','attempt_id':shortuuid.uuid().encode().hex()[:32].ljust(32,'0'),
            'send_id':self.send,'delivery_id':'fixture-delivery','recipient':email,'token_version':1})

    def test_stripping_signature_cannot_downgrade_a_new_native_delivery(self):
        email='new-'+shortuuid.uuid().lower()+'@example.invalid';self.uid=encrypt(email)
        result=self.admit_recipient(email);self.assertEqual(result.status_code,200,result.text);self.assertTrue(result.json['allowed'])
        self.assertIsNone(verified_uid(self.db,self.send,self.uid))
        self.assertEqual(verified_uid(self.db,self.send,self.token()),self.uid)

    def test_proven_legacy_link_survives_a_later_signed_delivery(self):
        email='old-'+shortuuid.uuid().lower()+'@example.invalid';self.uid=encrypt(email)
        lid=self.user_post('/api/lists',json={'name':'old native link fixture'})['id']
        self.user_post('/api/lists/'+lid+'/feed',json={'email':email})
        self.db.execute(f"""insert into contacts."contact_send_logs_{self.cid}"(contact_id,campid)
            select contact_id,%s from contacts."contacts_{self.cid}" where email=%s""",self.send,email)
        result=self.admit_recipient(email);self.assertTrue(result.json['allowed'],result.text)
        self.assertEqual(verified_uid(self.db,self.send,self.uid),self.uid)
        self.assertEqual(verified_uid(self.db,self.send,self.token()),self.uid)
