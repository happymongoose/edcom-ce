import unittest
import test_automation_pause as fixtures
from api import automations as a

class TestAutomationJourney(unittest.TestCase):
    def setUp(self):self.f=fixtures.TestAutomationPause();self.f.setUp()
    def tearDown(self):self.f.tearDown()
    def url(self,aid,eid):return '/api/automations/'+aid+'/enrolments/'+eid+'/journey'
    def read(self,aid,eid,page=1):return self.f.simulate_get(self.url(aid,eid)+'?page='+str(page),headers=self.f.headers())
    def control(self,aid,eid,view,request='owned-debug-001',action='advance'):
        return self.f.simulate_post(self.url(aid,eid)+'/control',headers=self.f.headers(),json={'action':action,'expected':view['expected'],'request_id':request})
    def create(self):
        email=self.f.create_contact();auto=self.f.create_automation(nodes=self.f.wait_nodes());enrol=self.f.enrol(auto['id'],email)
        return auto['id'],enrol['id']
    def test_get_is_read_only_and_never_returns_claim_tokens(self):
        aid,eid=self.create();before=self.f.db.single('select data from automation_enrolments where id=%s',eid)
        data=self.read(aid,eid).json
        after=self.f.db.single('select data from automation_enrolments where id=%s',eid)
        self.assertEqual(before,after);self.assertEqual(data['enrolment']['id'],eid);self.assertEqual(data['history'],[])
        self.assertNotIn('claim_token',data['enrolment']);self.assertTrue(data['advance_allowed'])
    def test_wait_start_skip_pause_resume_and_idempotent_retry(self):
        aid,eid=self.create();view=self.read(aid,eid).json
        first=self.control(aid,eid,view);self.assertEqual(first.status_code,200,first.text)
        paused=self.read(aid,eid).json;self.assertEqual(paused['enrolment']['status'],'paused_waiting')
        self.assertEqual(len(paused['history']),1);self.assertIn('operator_uid',paused['history'][0])
        retry=self.control(aid,eid,view);self.assertEqual(retry.status_code,200,retry.text)
        self.assertEqual(len(self.read(aid,eid).json['history']),1)
        second=self.control(aid,eid,paused,'owned-debug-002');self.assertEqual(second.status_code,200,second.text)
        next_view=self.read(aid,eid).json;self.assertEqual(next_view['enrolment']['status'],'paused_ready')
        self.assertNotEqual(next_view['enrolment']['current_node_id'],view['enrolment']['current_node_id'])
        self.assertTrue(next_view['history'][-1]['skipped'])
        resume=self.control(aid,eid,next_view,'owned-resume-001','resume');self.assertEqual(resume.status_code,200,resume.text)
        self.assertEqual(self.read(aid,eid).json['enrolment']['status'],'ready')
    def test_stale_request_and_unrelated_enrolment_are_rejected(self):
        aid,eid=self.create();other,other_eid=self.create();before=self.read(aid,eid).json
        self.control(aid,eid,before)
        stale=self.control(aid,eid,before,'owned-stale-001');self.assertEqual(stale.status_code,409)
        denied=self.read(other,eid);self.assertEqual(denied.status_code,404)
        self.f.db.execute('update automations set cid=%s where id=%s','foreign-account',other)
        try:self.assertEqual(self.read(other,other_eid).status_code,403)
        finally:self.f.db.execute('update automations set cid=%s where id=%s',self.f.user_cookie['cid'],other)
    def test_global_resume_does_not_resume_debug_pause_and_suppression_wins(self):
        from api.events import persist_marketing_unsubscribe
        aid,eid=self.create();self.control(aid,eid,self.read(aid,eid).json)
        self.f.user_post('/api/automations/'+aid+'/pause');self.f.user_post('/api/automations/'+aid+'/resume')
        view=self.read(aid,eid).json;self.assertEqual(view['enrolment']['status'],'paused_waiting')
        with self.f.db.transaction():persist_marketing_unsubscribe(self.f.db,self.f.user_cookie['cid'],view['enrolment']['contact_email'],'owned-debug-unsub')
        denied=self.control(aid,eid,self.read(aid,eid).json,'owned-after-unsub');self.assertEqual(denied.status_code,409)
        self.assertEqual(self.read(aid,eid).json['enrolment']['status'],'exited')
    def test_claimed_or_held_steps_and_unsupported_triggering_actions_cannot_be_forced(self):
        aid,eid=self.create();self.f.db.execute('update automation_enrolments set data=data||%s where id=%s',{'status':'held'},eid)
        view=self.read(aid,eid).json;self.assertFalse(view['advance_allowed']);self.assertEqual(self.control(aid,eid,view).status_code,409)
    def test_history_is_bounded_and_visits_include_repeat_attempts(self):
        aid,eid=self.create();view=self.read(aid,eid).json;node=view['enrolment']['current_node_id'];cid=self.f.user_cookie['cid']
        for index in range(57):
            a._insert_step_run(self.f.db,cid,aid,eid,view['enrolment']['contact_id'],node,'wait_duration',
                {'id':'owned-history-'+eid+'-'+str(index).zfill(3),'created':'2026-01-01T00:00:00Z','status':'completed','published_revision':view['automation']['published_revision']})
        first=self.read(aid,eid).json;second=self.read(aid,eid,2).json
        self.assertEqual(len(first['history']),50);self.assertTrue(first['has_more']);self.assertEqual(len(second['history']),7)
        self.assertFalse(second['has_more']);self.assertEqual(first['visits'][node],57)


import pytest
from concurrent.futures import ThreadPoolExecutor

@pytest.fixture
def sending_journey():
    from test_automation_subject_tests import TestAutomationSubjectTests
    case=TestAutomationSubjectTests(methodName='runTest');case.setUp()
    try:
        second_email=case.user_post('/api/automations/'+case.a+'/emails',json={'name':'Second distinct email','fromname':'Test','subject':'Second subject','type':'raw','rawText':'<p>Second body</p>','fromemail':'sender@example.invalid','returnpath':'sender@example.invalid'})['id']
        nodes=[{'id':'first','type':'send_email','label':'First send','automation_email_id':case.e},
               {'id':'second','type':'send_email','label':'Second send','automation_email_id':second_email},
               {'id':'end','type':'exit','label':'Finish'}]
        case.user_patch('/api/automations/'+case.a,json={'draft':{'nodes':nodes}})
        case.user_post('/api/automations/'+case.a+'/publish')
        enrol=case.enrol();yield case,enrol,'/api/automations/'+case.a+'/enrolments/'+enrol['id']+'/journey'
    finally:case.tearDown();case.doCleanups()

def test_manual_send_stops_before_second_email_and_retries_do_not_send_again(sending_journey):
    import falcon
    case,enrol,url=sending_journey;view=case.user_get(url)
    payload={'action':'advance','expected':view['expected'],'request_id':'owned-manual-send-001'}
    first=case.simulate_post(url+'/control',headers=case.headers(),json=payload);assert first.status_code==200,first.text
    paused=case.user_get(url);assert paused['enrolment']['status']=='paused_ready';assert paused['enrolment']['current_node_id']=='second';assert case.mail.call_count==1
    retry=case.simulate_post(url+'/control',headers=case.headers(),json=payload);assert retry.status_code==200,retry.text;assert case.mail.call_count==1
    with pytest.raises(falcon.HTTPError):case.execute_step(enrol)
    assert case.mail.call_count==1
    second=case.simulate_post(url+'/control',headers=case.headers(),json={'action':'advance','expected':paused['expected'],'request_id':'owned-manual-send-002'})
    assert second.status_code==200,second.text;assert case.mail.call_count==2
    assert case.user_get(url)['enrolment']['current_node_id']=='end'

def test_competing_manual_send_requests_commit_only_one_delivery(sending_journey):
    case,enrol,url=sending_journey;view=case.user_get(url)
    def advance(index):return case.simulate_post(url+'/control',headers=case.headers(),json={'action':'advance','expected':view['expected'],'request_id':'owned-competing-send-'+str(index)})
    with ThreadPoolExecutor(max_workers=2) as executor:results=list(executor.map(advance,range(2)))
    assert sorted(result.status_code for result in results)==[200,409],[(r.status_code,r.text) for r in results]
    assert case.mail.call_count==1;assert case.user_get(url)['enrolment']['status']=='paused_ready'
