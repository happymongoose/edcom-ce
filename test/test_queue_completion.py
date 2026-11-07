import copy
import shortuuid
import test_base

class TestQueueCompletion(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.sink_id=shortuuid.uuid()
        self.campaign_id=shortuuid.uuid()
        self.cid=self.user_cookie['cid']
        self.db.execute('insert into sinks(id,cid,data) values(%s,%s,%s)',self.sink_id,self.cid,{'accesskey':'owned-key'})
    def tearDown(self):
        self.db.execute('delete from campaigns where id=%s',self.campaign_id)
        self.db.execute('delete from sinkdomainqueues where sinkid=%s',self.sink_id)
        self.db.execute('delete from sinks where id=%s',self.sink_id)
        super().tearDown()
    def seed(self,status,subject_test=False):
        self.db.execute('delete from campaigns where id=%s',self.campaign_id)
        doc={'name':'Owned completion fixture','sinkstatus':status}
        if subject_test:doc['subject_test']={'enabled':True}
        self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',self.campaign_id,self.cid,doc)
    def post(self,ids=None,key='owned-key'):
        return self.simulate_post('/api/queue/'+self.sink_id,json={'accesskey':key,'queue':7,'domainqueues':{'example.test':7},'completecampaigns':ids if ids is not None else [self.campaign_id]})
    def state(self):
        return self.db.single('select data from campaigns where id=%s',self.campaign_id)
    def test_null_and_malformed_completion_state_does_not_break_queue_reporting(self):
        for status in [None,[],[False],'invalid',False,{}, {'other-sink':False}, {self.sink_id:'false'}]:
            with self.subTest(status=status):
                self.seed(status);before=copy.deepcopy(self.state())
                self.assertEqual(self.post().status_code,200)
                self.assertEqual(self.state(),before)
                self.assertEqual(self.db.single("select (data->>'queue')::int from sinks where id=%s",self.sink_id),7)
    def test_only_the_reporting_sink_is_completed_and_last_sink_finishes(self):
        self.seed({self.sink_id:False,'other-sink':False})
        self.assertEqual(self.post().status_code,200)
        self.assertEqual(self.state()['sinkstatus'],{self.sink_id:True,'other-sink':False})
        self.assertNotIn('finished_at',self.state())
        self.seed({self.sink_id:False,'other-sink':True})
        self.assertEqual(self.post().status_code,200)
        finished=self.state()['finished_at']
        self.assertEqual(self.post().status_code,200)
        self.assertEqual(self.state()['finished_at'],finished)
    def test_missing_campaign_and_non_string_ids_do_not_mutate_other_campaigns(self):
        self.seed({self.sink_id:False})
        self.assertEqual(self.post(['missing',None,5,{},[],True,'x'*31]).status_code,200)
        self.assertFalse(self.state()['sinkstatus'][self.sink_id])
    def test_subject_experiment_and_bad_key_cannot_complete(self):
        self.seed({self.sink_id:False},subject_test=True)
        self.assertEqual(self.post().status_code,200)
        self.assertFalse(self.state()['sinkstatus'][self.sink_id])
        self.assertEqual(self.post(key='bad').status_code,401)
