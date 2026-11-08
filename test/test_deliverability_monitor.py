from datetime import datetime,timedelta,timezone
import secrets
from unittest.mock import patch
import falcon
import test_base
from api import deliverability_monitor as m
from api import deliverability_checks as c
from api.shared.db import open_db
from test_deliverability_checks import config

class TestDeliverabilityMonitor(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.owner=self.admin_cookie['cid'];self.config=dict(config(),owner_cid=self.owner)
        self.config_patch=patch('api.deliverability_checks.configuration',return_value=self.config);self.config_patch.start()
        self.addCleanup(self.config_patch.stop)
        self.at=datetime.now(timezone.utc)
        self.clear()
        self.addCleanup(self.clear)
    def clear(self):
        for name in ['deliverability_monitor_observations','deliverability_monitor_runs','deliverability_monitor_incidents','deliverability_monitor_audit','deliverability_monitor_state']:
            self.db.execute('delete from '+name+' where owner_cid=any(%s)',[self.owner,'other-owner-fixture'])
    def headers(self,cookie=None,action=False,**extra):
        cookie=cookie or self.admin_cookie
        value={'X-Auth-UID':cookie['uid'],'X-Auth-Cookie':cookie['id'],**extra}
        if action:value['X-Deliverability-Action']='1'
        return value
    def run_tick(self,rows,at=None):
        at=at or self.at
        with patch('api.deliverability_monitor.now',return_value=at):
            return m.tick(self.config,lambda conf,groups:rows,at)
    def finding(self,status='failure',key='fixture-health',category='operations'):
        return c.observation(key,'fixture.example',category,status,'Independent expected fixture finding',{'count':2},'Review fixture')
    def test_admin_only_and_no_impersonated_or_api_access(self):
        for path in ['/api/admin/deliverability','/api/admin/deliverability/runs/'+'a'*32]:
            self.assertEqual(self.simulate_get(path,headers=self.headers(self.user_cookie)).status_code,403)
            self.assertIn(self.simulate_get(path,headers=self.headers(**{'X-Auth-Impersonate':self.user_cookie['cid']})).status_code,(401,403))
        self.assertEqual(self.simulate_get('/api/admin/deliverability',headers=self.headers()).status_code,200)
        user=self.db.users.get(self.user_cookie['uid']);old=user.get('apikey');key=secrets.token_hex(24)
        self.db.users.patch(user['id'],{'apikey':key})
        try:self.assertEqual(self.simulate_get('/api/admin/deliverability',headers={'X-Auth-APIKey':key}).status_code,403)
        finally:self.db.users.patch(user['id'],{'apikey':old})
    def test_run_requests_require_header_forbid_overrides_and_deduplicate(self):
        path='/api/admin/deliverability/actions/run'
        self.assertEqual(self.simulate_post(path,headers=self.headers(),json={}).status_code,403)
        self.assertEqual(self.simulate_post(path,headers=self.headers(action=True),json={'ip':'127.0.0.1'}).status_code,400)
        first=self.simulate_post(path,headers=self.headers(action=True),json={})
        second=self.simulate_post(path,headers=self.headers(action=True),json={})
        self.assertEqual(first.status_code,200);self.assertEqual(second.json['id'],first.json['id'])
        self.assertTrue(second.json['deduplicated'])
        self.assertEqual(self.db.single('select count(*) from deliverability_monitor_runs where owner_cid=%s',self.owner),1)
        self.assertIn('no-store',first.headers['cache-control'])
        result=self.run_tick([self.finding()])
        self.assertEqual(result['id'],first.json['id'])
        self.assertEqual(self.simulate_post(path,headers=self.headers(action=True),json={}).status_code,429)
    def test_manual_and_scheduled_runs_share_checks_and_do_not_overlap(self):
        with open_db() as lock:
            lock.execute('select pg_advisory_lock(%s)',m.LOCK)
            try:self.assertEqual(self.run_tick([])['status'],'already_running')
            finally:lock.execute('select pg_advisory_unlock(%s)',m.LOCK)
        result=self.run_tick([self.finding('pass')])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(self.run_tick([],self.at+timedelta(seconds=299))['status'],'not_due')
        seen=[]
        with patch('api.deliverability_monitor.now',return_value=self.at+timedelta(minutes=5)):
            result=m.tick(self.config,lambda conf,groups:seen.extend(groups) or [self.finding('pass')],self.at+timedelta(minutes=5))
        self.assertEqual(result['status'],'completed')
        self.assertEqual(seen,['operations'])
        self.assertEqual(self.run_tick([],self.at+timedelta(seconds=301))['status'],'not_due')
        self.assertEqual(self.run_tick([self.finding('pass')],self.at+timedelta(minutes=16))['status'],'completed')
    def test_acknowledgement_does_not_hide_failure_fresh_pass_resolves_and_recurrence_reopens(self):
        self.run_tick([self.finding()])
        response=self.simulate_post('/api/admin/deliverability/actions/acknowledge',headers=self.headers(action=True),
            json={'key':'fixture-health','reason':'Investigating the fixture'})
        self.assertEqual(response.status_code,200)
        view=m.overview(self.db,self.owner,self.at)
        self.assertTrue(view['attention_required'])
        incident=next(x for x in view['incidents'] if x['key']=='fixture-health')
        self.assertEqual(incident['acknowledgement']['reason'],'Investigating the fixture')
        self.run_tick([self.finding('pass')],self.at+timedelta(minutes=16))
        incident=self.db.single('select data from deliverability_monitor_incidents where owner_cid=%s and check_key=%s',self.owner,'fixture-health')
        self.assertTrue(incident['resolved_at'])
        self.run_tick([self.finding()],self.at+timedelta(minutes=32))
        incident=self.db.single('select data from deliverability_monitor_incidents where owner_cid=%s and check_key=%s',self.owner,'fixture-health')
        self.assertIsNone(incident['resolved_at']);self.assertNotIn('acknowledgement',incident)
        self.assertEqual(incident['episode_count'],2)
    def test_partial_run_preserves_observations_and_retry_does_not_wait_a_day(self):
        result=self.run_tick([self.finding('pass','good-dns','dns'),self.finding('unknown','dns-timeout','dns')])
        self.assertEqual(result['status'],'partial')
        view=m.overview(self.db,self.owner,self.at)
        self.assertTrue(any(x['key']=='good-dns' and x['status']=='pass' for x in view['observations']))
        self.assertIsNone(view['state'].get('last_successful_run_at'))
        self.assertEqual(self.run_tick([],self.at+timedelta(seconds=299))['status'],'not_due')
        seen=[]
        m.tick(self.config,lambda conf,groups:seen.extend(groups) or [],self.at+timedelta(minutes=16))
        self.assertIn('dns',seen)
    def test_stale_heartbeat_and_stale_results_are_explicit(self):
        self.run_tick([self.finding('pass')])
        view=m.overview(self.db,self.owner,self.at+timedelta(hours=2))
        self.assertTrue(view['state']['scheduler_stale']);self.assertTrue(view['attention_required'])
        self.assertEqual(next(x for x in view['observations'] if x['key']=='fixture-health')['status'],'stale')
    def test_interrupted_process_is_abandoned_without_touching_delivery(self):
        rid='f'*32
        self.db.execute("insert into deliverability_monitor_runs(id,owner_cid,status,started_at,data) values(%s,%s,'running',%s,%s)",
            rid,self.owner,self.at-timedelta(minutes=20),{'groups':['operations']})
        before=self.db.single('select count(*) from delivery_admissions')
        result=self.run_tick([self.finding('pass')])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(self.db.single('select status from deliverability_monitor_runs where id=%s',rid),'abandoned')
        self.assertEqual(self.db.single('select count(*) from delivery_admissions'),before)
    def test_worker_exception_is_sanitised_and_next_run_can_recover(self):
        def failure(*args):raise RuntimeError('secret-password recipient@example.test')
        result=m.tick(self.config,failure,self.at)
        self.assertEqual(result['status'],'failed')
        self.assertNotIn('secret-password',str(m.overview(self.db,self.owner)))
        self.run_tick([self.finding('pass')],self.at+timedelta(minutes=5))
        incident=self.db.single("select data from deliverability_monitor_incidents where owner_cid=%s and check_key='monitor-execution'",self.owner)
        self.assertIsNotNone(incident['resolved_at'])
    def test_run_detail_and_acknowledgement_are_owner_scoped(self):
        rid='e'*32
        self.db.execute("insert into deliverability_monitor_runs(id,owner_cid,status,data) values(%s,'other-owner-fixture','completed',%s)",rid,{'private':'other owner'})
        self.assertEqual(self.simulate_get('/api/admin/deliverability/runs/'+rid,headers=self.headers()).status_code,404)
        self.assertNotIn('other owner',str(m.overview(self.db,self.owner)))
        self.assertEqual(self.simulate_post('/api/admin/deliverability/actions/acknowledge',headers=self.headers(action=True),
            json={'key':'other-key','reason':'test'}).status_code,404)
    def test_config_absence_disabled_and_invalid_cannot_start_monitoring(self):
        path='/api/admin/deliverability/actions/run'
        with patch('api.deliverability_checks.configuration',return_value=None):
            response=self.simulate_get('/api/admin/deliverability',headers=self.headers())
            self.assertFalse(response.json['configured'])
            self.assertEqual(self.simulate_post(path,headers=self.headers(action=True),json={}).status_code,409)
        with patch('api.deliverability_checks.configuration',side_effect=ValueError('secret-path')):
            self.assertNotIn('secret-path',str(self.simulate_get('/api/admin/deliverability',headers=self.headers()).json))
        with patch('api.deliverability_checks.configuration',return_value=dict(self.config,enabled=False)):
            self.assertEqual(self.simulate_post(path,headers=self.headers(action=True),json={}).status_code,409)

    def _assert_operational_fixture(self,email):
        from api.shared import contacts
        from psycopg2 import sql
        owner='monitor-root-'+secrets.token_hex(5);child='monitor-child-'+secrets.token_hex(5)
        sid='monitor-sink-'+secrets.token_hex(5);other='other-sink-'+secrets.token_hex(5)
        class RollbackFixture(Exception):pass
        try:
            with self.db.transaction():
                self.db.execute('insert into companies(id,cid,data) values(%s,%s,%s)',owner,owner,{'admin':True,'name':'Disposable monitor root'})
                self.db.execute('insert into companies(id,cid,data) values(%s,%s,%s)',child,owner,{'admin':False,'name':'Disposable audit contact'})
                contacts.initialize_cid(self.db,child)
                table=sql.Identifier('contacts','contacts_'+child)
                contact=self.db.single(sql.SQL("insert into {}(email,added,props) values(%s,extract(epoch from now())::bigint,%s) returning contact_id").format(table),email,{'Email':[email]})
                self.db.execute('insert into unsublogs(cid,email,rawhash,unsubscribed,complained,bounced) values(%s,%s,%s,true,false,false)',child,email.lower(),1)
                self.db.execute('insert into automation_enrolments(id,cid,automation_id,contact_id,contact_email,data) values(%s,%s,%s,%s,%s,%s)',
                    'enrolment-'+secrets.token_hex(8),child,'fixture-automation',contact,email,{'status':'waiting','wake_at':'2026-11-07T00:00:00Z'})
                for identifier,scope in [(sid,owner),(other,'other-owner-fixture')]:
                    self.db.execute('insert into sinks(id,cid,data) values(%s,%s,%s)',identifier,scope,{'url':'https://mta.sender.example:8443',
                        'ipdata':[{'ip':'8.8.8.8','domain':'mta.sender.example','linkdomain':'links.sender.example'}]})
                    self.db.execute("insert into native_feedback_batches(sink_id,batch_id,payload_hash,payload,status) values(%s,%s,%s,%s,'held')",
                        identifier,'a'*64,'b'*64,{'fixture':True})
                before=self.db.single(sql.SQL('select props from {} where contact_id=%s').format(table),contact)
                # Independently defined sender counts must reach exactly the
                # owning operator's report, never an unrelated sink's report.
                part={'files':0,'bytes':0,'oldest_age_seconds':None,'temporary_files':0,
                      'oldest_temporary_age_seconds':None,'complete':True,'issues':[]}
                sender_report={'format':1,'scope':'campaign_spools_and_feedback',
                    'observed_at':datetime.now(timezone.utc).isoformat(),
                    'campaigns':{'spools':2,'active':1,'unknown_age':0,
                                 'oldest_age_seconds':12,'complete':True,'issues':[]},
                    'feedback':{name:dict(part) for name in ('records','batches','held')},
                    'complete':True}
                conf=dict(self.config,owner_cid=owner)
                with patch.object(c.native_telemetry,'fetch',return_value=sender_report) as fetch:
                    rows=c.operational_checks(self.db,conf)
                self.assertEqual(fetch.call_count,1)
                self.assertEqual(fetch.call_args.args[0]['url'],'https://mta.sender.example:8443')
                self.assertEqual(fetch.call_args.args[1]['owner_cid'],owner)
                by_key={row['key']:row for row in rows}
                self.assertEqual(by_key['sender-queue:'+sid]['status'],'pass')
                self.assertEqual(by_key['sender-queue:'+sid]['evidence']['campaigns']['spools'],2)
                self.assertNotIn('sender-queue:'+other,by_key)
                for reason,status in [('unsupported','not configured'),('authentication_failed','failure'),
                                      ('unavailable','unavailable'),('stale','stale'),
                                      ('invalid_response','unknown')]:
                    with self.subTest(telemetry_reason=reason):
                        with patch.object(c.native_telemetry,'fetch',side_effect=c.native_telemetry.TelemetryError(reason)):
                            unavailable=c.operational_checks(self.db,conf)
                        row=next(r for r in unavailable if r['key']=='sender-queue:'+sid)
                        self.assertEqual(row['status'],status)
                        self.assertEqual(row['evidence'],{'reason':reason})
                self.assertEqual(by_key['inventory']['status'],'pass')
                self.assertEqual(by_key['feedback']['evidence']['counts'],{'held':1})
                self.assertEqual(by_key['suppression']['evidence'],{'partitions_checked':1,'profile_mismatches':1,'active_blocked_enrolments':1})
                self.assertEqual(by_key['suppression']['status'],'failure')
                self.assertEqual(before,self.db.single(sql.SQL('select props from {} where contact_id=%s').format(table),contact))
                self.assertTrue(self.db.single('select unsubscribed from unsublogs where cid=%s and email=%s',child,email.lower()))
                raise RollbackFixture()
        except RollbackFixture:pass
    def test_monitoring_migration_is_additive_and_idempotent(self):
        from api.migrations import add_deliverability_monitoring
        before=self.db.single('select count(*) from unsublogs')
        for _ in range(2):add_deliverability_monitoring.run(self.db)
        self.assertEqual(self.db.single('select count(*) from unsublogs'),before)
        self.assertEqual(self.db.single("select count(*) from migrations where name='add_deliverability_monitoring'"),1)

    def test_wall_clock_limit_marks_failure_and_releases_overlap_lock(self):
        import time
        started=time.monotonic()
        with patch('api.deliverability_monitor.MAX_SECONDS',1):
            result=m.tick(self.config,lambda *args:time.sleep(3),self.at)
        self.assertEqual(result['status'],'failed')
        self.assertLess(time.monotonic()-started,2.5)
        result=self.run_tick([self.finding('pass')],self.at+timedelta(minutes=5))
        self.assertEqual(result['status'],'completed')
    def test_configuration_change_forces_fresh_checks_before_daily_deadline(self):
        self.run_tick([self.finding('pass')])
        self.config['tracking']=[]
        seen=[]
        result=m.tick(self.config,lambda conf,groups:seen.extend(groups) or [],self.at+timedelta(minutes=5))
        self.assertEqual(result['status'],'completed')
        self.assertEqual(set(seen),set(c.CADENCE))

    def test_operational_audit_has_known_counts_is_scoped_and_read_only(self):
        self._assert_operational_fixture('owned@fixture.invalid')
    def test_operational_audit_matches_historical_case_variant_profile(self):
        self._assert_operational_fixture('OWNED@fixture.invalid')

    def test_per_sender_check_retires_legacy_queue_entry_without_hiding_unavailable_health(self):
        self.run_tick([self.finding('not configured','sender-queue')])
        self.db.execute('insert into deliverability_monitor_incidents(owner_cid,check_key,data) values(%s,%s,%s)',
            'other-owner-fixture','sender-queue',{'last_status':'not configured','resolved_at':None})
        at=self.at+timedelta(minutes=20)
        self.run_tick([self.finding('unavailable','sender-queue:fixture-sink')],at)
        result=m.overview(self.db,self.owner,at)
        keys={row['key']:row for row in result['observations']}
        self.assertNotIn('sender-queue',keys)
        self.assertEqual(keys['sender-queue:fixture-sink']['status'],'unavailable')
        self.assertTrue(result['attention_required'])
        old=self.db.single('select data from deliverability_monitor_incidents where owner_cid=%s and check_key=%s',self.owner,'sender-queue')
        self.assertTrue(old['resolved_at'])
        self.assertEqual(old['last_status'],'not configured')
        self.assertEqual(old['resolution_reason'],'superseded_by_per_sender_telemetry')
        self.assertEqual(self.db.single("select data->>'status' from deliverability_monitor_observations where owner_cid=%s and check_key=%s",self.owner,'sender-queue'),'not configured')
        self.assertIsNone(self.db.single("select data->>'resolved_at' from deliverability_monitor_incidents where owner_cid=%s and check_key=%s",'other-owner-fixture','sender-queue'))
        self.run_tick([self.finding('unavailable','sender-queue:fixture-sink')],at+timedelta(minutes=20))
        self.assertEqual(self.db.single("select count(*) from deliverability_monitor_audit where owner_cid=%s and action='incident_superseded'",self.owner),1)

    def test_newer_inventory_gap_is_not_hidden_by_old_per_sender_observation(self):
        self.run_tick([self.finding('pass','sender-queue:fixture-sink')])
        at=self.at+timedelta(minutes=20)
        self.run_tick([self.finding('unknown','sender-queue')],at)
        result=m.overview(self.db,self.owner,at)
        self.assertEqual(next(row for row in result['observations'] if row['key']=='sender-queue')['status'],'unknown')
        self.assertTrue(result['attention_required'])

    def test_reserved_execution_identity_fails_closed_without_orphaned_run(self):
        result=self.run_tick([self.finding('pass',key='monitor-execution')])
        self.assertEqual(result['status'],'failed')
        state=self.db.single('select data from deliverability_monitor_state where owner_cid=%s',self.owner)
        self.assertIsNone(state['active_run_id'])
        self.assertEqual(state['last_error'],'bounded_execution_failed')
        records=list(self.db.execute('select check_key,data from deliverability_monitor_observations where owner_cid=%s and run_id=%s',self.owner,result['id']))
        self.assertEqual(len(records),1)
        self.assertEqual(records[0][0],'monitor-execution')
        self.assertEqual(records[0][1]['status'],'unknown')
        self.assertEqual(self.db.single("select count(*) from deliverability_monitor_runs where owner_cid=%s and status='running'",self.owner),0)
