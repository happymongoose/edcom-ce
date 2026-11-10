"""Real unsubscribe state transitions, using only disposable owned contacts."""
import unittest
from unittest.mock import patch
import test_automation_pause as fixtures
from api import automations as a

class TestUnsubscribeNode(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.TestAutomationPause();self.f.setUp();self.db=self.f.db;self.cid=self.f.user_cookie['cid'];self.db.set_cid(self.cid)
    def tearDown(self):
        if self.f.created_emails:
            for table in ('marketing_consent_events','marketing_consent_states','unsublogs'):
                self.db.execute('delete from '+table+' where cid=%s and email=any(%s)',self.cid,self.f.created_emails)
        self.f.tearDown()
    def nodes(self):
        return [{'id':'unsubscribe','type':'unsubscribe_contact','label':'Unsubscribe contact'},
            {'id':'never','type':'add_tag','label':'Must not run','draft_tag':'must-not-run'}]
    def test_execute_records_suppression_exits_all_active_passes_and_blocks_next_action(self):
        email=self.f.create_contact();source=self.f.create_automation(nodes=self.nodes());other=self.f.create_automation(nodes=self.f.wait_nodes())
        current=self.f.enrol(source['id'],email);waiting=self.f.enrol(other['id'],email)
        self.assertEqual(self.f.run_next(other['id'],waiting['id']).status_code,200)
        control_email=self.f.create_contact();control=self.f.enrol(other['id'],control_email)
        with patch('api.automations.send_backend_mail') as send:
            result=self.f.run_next(source['id'],current['id']);self.assertEqual(result.status_code,200,result.text);send.assert_not_called()
        result=result.json
        self.assertEqual(result['enrolment']['status'],'exited')
        self.assertEqual(result['step_run']['action'],'unsubscribe_contact');self.assertTrue(result['step_run']['unsubscribed'])
        props=self.db.single('select props from contacts."contacts_'+self.cid+'" where email=%s',email)
        self.assertEqual(props['Unsubscribed'],['true'])
        self.assertTrue(self.db.single('select unsubscribed from unsublogs where cid=%s and email=%s',self.cid,email))
        self.assertEqual(self.db.single("select count(*) from marketing_consent_events where cid=%s and email=%s and event_type='withdrawn'",self.cid,email),1)
        self.assertEqual(self.f.list_enrolments(other['id'])[0]['status'],'exited')
        self.assertEqual(next(e for e in self.f.list_enrolments(other['id']) if e['id']==control['id'])['status'],'ready')
        self.assertNotEqual(self.f.run_next(source['id'],current['id']).status_code,200)
        self.assertEqual(self.db.single('select count(*) from automation_step_runs where cid=%s and enrolment_id=%s',self.cid,current['id']),1)
        self.assertEqual(self.db.single("select count(*) from marketing_consent_events where cid=%s and email=%s",self.cid,email),1)
        self.assertFalse(self.db.single('select props from contacts."contacts_'+self.cid+'" where email=%s',control_email).get('Unsubscribed'))
    def test_pending_running_pass_keeps_claim_until_its_owner_acknowledges(self):
        email=self.f.create_contact();source=self.f.create_automation(nodes=self.nodes());other=self.f.create_automation()
        current=self.f.enrol(source['id'],email);running=self.f.enrol(other['id'],email)
        self.db.execute('update automation_enrolments set data=data||%s where cid=%s and id=%s',{'status':'running','claim_token':'owned-running-claim'},self.cid,running['id'])
        result=self.f.run_next(source['id'],current['id']);self.assertEqual(result.status_code,200,result.text)
        pending=next(e for e in self.f.list_enrolments(other['id']) if e['id']==running['id'])
        self.assertEqual(pending['status'],'running');self.assertEqual(pending['claim_token'],'owned-running-claim');self.assertTrue(pending['pending_rule_exit'])
        a._advance_claimed_enrolment(self.db,self.cid,other['id'],running['id'],'owned-running-claim',{'status':'ready'})
        self.assertEqual(self.f.list_enrolments(other['id'])[0]['status'],'exited')
    def test_claim_loss_and_failed_acknowledgement_cannot_commit_unsubscribe(self):
        for fault in ('lost','ack'):
            email=self.f.create_contact();source=self.f.create_automation(nodes=self.nodes());enrol=self.f.enrol(source['id'],email)
            if fault=='lost':
                self.db.execute('update automation_enrolments set data=data||%s where cid=%s and id=%s',{'claim_token':'actual'},self.cid,enrol['id'])
            else:
                self.db.execute('update automation_enrolments set data=data||%s where cid=%s and id=%s',{'claim_token':'expected'},self.cid,enrol['id'])
            with patch('api.automations._patch_step_run',side_effect=RuntimeError('owned rollback fixture')):
                with self.assertRaises((a.falcon.HTTPConflict,RuntimeError)):
                    a._commit_automation_unsubscribe(self.db,self.cid,source['id'],enrol,'expected','owned-run',{}, {'status':'exited'})
            self.assertFalse(self.db.single('select unsubscribed from unsublogs where cid=%s and email=%s',self.cid,email))
            self.assertFalse(self.db.single('select props from contacts."contacts_'+self.cid+'" where email=%s',email).get('Unsubscribed'))
    def test_save_publish_and_schema_do_not_unsubscribe_until_execution(self):
        email=self.f.create_contact();source=self.f.create_automation(nodes=self.nodes())
        self.assertFalse(self.db.single('select props from contacts."contacts_'+self.cid+'" where email=%s',email).get('Unsubscribed'))
        result=self.f.simulate_patch('/api/automations/'+source['id'],json={'draft':{'nodes':[dict(self.nodes()[0],contact_email='foreign@example.com')]}},headers=self.f.headers())
        self.assertEqual(result.status_code,400)
    def test_exit_condition_arriving_after_claim_prevents_unsubscribe_at_commit(self):
        email=self.f.create_contact();source=self.f.create_automation(nodes=self.nodes())
        self.f.user_patch('/api/automations/'+source['id'],json={'exit_rules':[{'type':'has_tag','tags':['stop_before_unsubscribe']}]})
        review=self.f.user_get('/api/automations/'+source['id']+'/publish-impact')['review']
        self.f.user_post('/api/automations/'+source['id']+'/publish',json={'request_id':'owned-late-exit-'+source['id'],'review':review,'resolutions':{},'accept_exit_rules':True})
        enrol=self.f.enrol(source['id'],email)
        original=a._commit_automation_unsubscribe
        def late_exit(db,cid,aid,current,*args):
            self.assertTrue(db.conn.autocommit, 'Late observation must commit independently before the action transaction')
            db.execute('insert into contacts."contact_values_'+cid+'"(contact_id,type,value) values(%s,%s,%s)',current['contact_id'],'tag','stop_before_unsubscribe')
            published=db.automations.get(aid)['published']
            self.assertTrue(published.get('exit_rules'), 'Published fixture must contain the authoritative exit rule')
            self.assertIsNotNone(a.exit_rules.matching_rule(db,cid,current['contact_id'],published), 'The late tag must match before the action starts')
            return original(db,cid,aid,current,*args)
        with patch('api.automations._commit_automation_unsubscribe',side_effect=late_exit):
            result=self.f.run_next(source['id'],enrol['id'])
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json['enrolment']['status'],'exited')
        self.assertEqual(result.json['step_run']['status'],'skipped')
        self.assertFalse(self.db.single('select props from contacts."contacts_'+self.cid+'" where email=%s',email).get('Unsubscribed'))
        self.assertFalse(self.db.single('select unsubscribed from unsublogs where cid=%s and email=%s',self.cid,email))
