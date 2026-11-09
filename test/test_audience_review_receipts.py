import uuid
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from api.audience_review import fingerprint
from test_base import TestBase


class TestAudienceReviewReceipts(TestBase):
    def setUp(self):
        super().setUp();self.ident='ui-audience-'+uuid.uuid4().hex
        self.document={'name':'Owned review fixture','subject':'Review fixture','fromname':'Owned sender','returnpath':'sender@example.invalid','when':'draft','type':'raw','rawText':'<p>Owned body</p>','parts':[],
                       'lists':[],'segments':[],'tags':[],'supplists':[],'suppsegs':[],'supptags':[],'route':'fixture-route'}
        self.db.set_cid(None)
        self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',self.ident,self.user_cookie['cid'],self.document)
        self.db.execute('insert into taskgather(id,cid,data) values(%s,null,%s)',self.ident,
                        {'owner_cid':self.user_cookie['cid'],'campaign_id':self.ident,'audience_fingerprint':fingerprint(self.document),'name':'campaign_calculate_segment','count':1,'limit':1})
        self.db.execute('insert into taskgatherdata(id,cid,data) values(%s,null,%s)',self.ident,{'gatherid':self.ident,'count':8,'remaining':5,'suppressed':2,'unavailable':1})
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.db.execute('delete from campaigns where id=%s',self.ident)
        self.db.execute('delete from taskgather where id=%s',self.ident)
        self.db.execute('delete from taskgatherdata where id=%s',self.ident)

    def reviewed_headers(self):
        headers={'X-Auth-UID':self.user_cookie['uid'],'X-Auth-Cookie':self.user_cookie['id']}
        token=self.simulate_get('/api/broadcasts/'+self.ident,headers=headers).headers['etag']
        return {**headers,'If-Match':token,'X-EDCOM-Reviewed':'true','X-EDCOM-Audience-Review':self.ident}

    def complete(self):return self.user_get('/api/broadcastcalculate/'+self.ident)

    def test_result_is_owned_durable_and_idempotent_after_response_retry(self):
        path='/api/broadcastcalculate/'+self.ident
        first=self.user_get(path);second=self.user_get(path)
        self.assertEqual(first,second)
        self.assertEqual((first['count'],first['remaining'],first['suppressed'],first['unavailable']),(8,5,2,1))
        self.assertTrue(first['complete']);self.assertIn('checked_at',first)
        self.assertIsNotNone(self.db.single('select data from taskgather where id=%s',self.ident))
        self.assertIsNone(self.db.single('select data from taskgatherdata where id=%s',self.ident))

    def test_other_account_cannot_consume_or_read_a_result_even_with_its_identifier(self):
        self.db.execute('update taskgather set data=data || %s where id=%s',{'owner_cid':self.admin_cookie['cid']},self.ident)
        headers={'X-Auth-UID':self.user_cookie['uid'],'X-Auth-Cookie':self.user_cookie['id']}
        result=self.simulate_get('/api/broadcastcalculate/'+self.ident,headers=headers)
        self.assertEqual(result.status_code,404,result.text)
        self.assertIsNotNone(self.db.single('select data from taskgatherdata where id=%s',self.ident))

    def test_modern_schedule_rejects_past_or_timezone_free_instants_without_mutation(self):
        self.complete()
        for instant in ['2020-01-01T09:00:00Z','2099-01-01T09:00:00','invalid']:
            result=self.simulate_patch('/api/broadcasts/'+self.ident,json={'when':'schedule','scheduled_for':instant},headers=self.reviewed_headers())
            self.assertEqual(result.status_code,400,result.text)
            self.assertEqual(self.db.single("select data->>'when' from campaigns where id=%s",self.ident),'draft')

    def test_changed_audience_and_expired_receipts_require_another_review(self):
        self.complete()
        result=self.simulate_patch('/api/broadcasts/'+self.ident,json={'when':'now','tags':['different']},headers=self.reviewed_headers())
        self.assertEqual(result.status_code,409,result.text)
        result=self.complete();result['checked_at']='2020-01-01T00:00:00Z'
        self.db.execute('update taskgather set data=data || %s where id=%s',{'result':result},self.ident)
        stale=self.simulate_patch('/api/broadcasts/'+self.ident,json={'when':'now'},headers=self.reviewed_headers())
        self.assertEqual(stale.status_code,409,stale.text)

    def test_valid_reviewed_schedule_preserves_the_exact_future_instant(self):
        self.complete();instant=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
        result=self.simulate_patch('/api/broadcasts/'+self.ident,json={'when':'schedule','scheduled_for':instant},headers=self.reviewed_headers())
        self.assertEqual(result.status_code,200,result.text)
        stored=self.db.single('select data from campaigns where id=%s',self.ident)
        self.assertEqual(stored['when'],'schedule');self.assertEqual(stored['scheduled_for'],instant)

    def test_reviewed_start_admits_and_queues_once_after_the_saved_revision(self):
        self.complete()
        headers=self.reviewed_headers()
        saved=self.simulate_patch('/api/broadcasts/'+self.ident,json={'when':'now'},headers=headers)
        self.assertEqual(saved.status_code,200,saved.text)
        headers['If-Match']=saved.headers['etag']
        with patch('api.campaigns.validate_campaign_sender'),patch('api.campaigns.run_task') as queue:
            first=self.simulate_post('/api/broadcasts/'+self.ident+'/start',json={},headers=headers)
            second=self.simulate_post('/api/broadcasts/'+self.ident+'/start',json={},headers=headers)
        self.assertEqual(first.status_code,200,first.text)
        self.assertEqual(second.status_code,412,second.text)
        self.assertEqual(queue.call_count,1)
        self.assertTrue(self.db.single("select data->>'sent_at' from campaigns where id=%s",self.ident))
