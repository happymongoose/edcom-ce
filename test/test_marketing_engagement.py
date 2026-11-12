"""Owned, disposable DB fixtures: shared segmentation/automation engagement rules."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import shortuuid
import test_automation_execution as execution
import test_automation_email_events as engagement
from api import automations, events, marketing_engagement as history
from api.shared import segments


class TestLookback(unittest.TestCase):
    def test_calendar_months_and_inclusive_boundaries(self):
        now=datetime(2028,5,31,14,20)
        self.assertEqual(history.cutoff({'amount':3,'unit':'months'},now),datetime(2028,2,29,14,20,tzinfo=timezone.utc))
        window={'amount':28,'unit':'days'};start=history.cutoff(window,now).timestamp()
        self.assertTrue(history.matches(start,window,now));self.assertFalse(history.matches(start-0.001,window,now))
        self.assertTrue(history.matches(history.utc(now).timestamp(),window,now))
        self.assertFalse(history.matches(history.utc(now).timestamp()+1,window,now))
        self.assertFalse(history.matches(None,None,now))
    def test_invalid_periods_fail_closed(self):
        for value in [None,{}, {'amount':True,'unit':'days'},{'amount':0,'unit':'days'},
                      {'amount':1.5,'unit':'days'},{'amount':3651,'unit':'days'},
                      {'amount':121,'unit':'months'},{'amount':1,'unit':'years'},
                      {'amount':28,'unit':'days','extra':True}]:
            with self.subTest(value=value),self.assertRaises(ValueError):history.validate_lookback(value)


class TestMarketingClicks(unittest.TestCase):
    def setUp(self):
        self.f=execution.TestAutomationExecution();self.f.setUp()
        self.cid=self.f.user_cookie['cid'];self.owned=[];self.campaigns=[]
    def tearDown(self):
        if self.campaigns:
            self.f.db.execute('delete from camplogs where campid=any(%s)',self.campaigns)
            self.f.db.execute('delete from campaigns where id=any(%s)',self.campaigns)
        if self.owned:self.f.cleanup(*self.owned)
        self.f.tearDown()
    def evaluate(self,contact,negative=False,window=None):
        item={'type':history.CLICK_TYPES[int(negative)]}
        if window is not None:item['lookback']=window
        return automations._evaluate_automation_condition_item(self.f.db,self.cid,'any-journey','any-enrolment',contact,item,0)['result']
    def campaign(self,email,stamp):
        camp={'id':shortuuid.uuid(),'cid':self.cid,'name':'Owned engagement campaign'}
        self.campaigns.append(camp['id'])
        self.f.db.execute('insert into campaigns (id,cid,data) values (%s,%s,%s)',camp['id'],self.cid,{'name':camp['name']})
        self.campaign_event(camp,email,stamp)
        return camp
    def campaign_event(self,camp,email,stamp,kind='click',tracked=True):
        events.write_list(self.f.db,email,kind,camp,True,'','','',self.cid,'',stamp,'',2,tracked,'','')
    def segment_result(self,email,negative=False,window=None):
        rows=segments.get_segment_rows(self.f.db,self.cid,0,self.f.created_list_ids,1,{email})
        self.assertEqual(len(rows),1)
        part={'type':'MarketingClicks','action':'not_clicked' if negative else 'clicked'}
        if window is not None:part['lookback']=window
        return segments.segment_eval_parts([part],'and',rows[0],{},1,{}, {},None,1,segments.Cache())
    def test_campaign_repeat_clicks_refresh_latest_without_changing_unique_history(self):
        email,contact=self.f.create_contact();now=datetime.utcnow();old=now-timedelta(days=130)
        self.assertFalse(self.evaluate(contact));self.assertTrue(self.evaluate(contact,True))
        camp=self.campaign(email,old)
        window={'amount':28,'unit':'days'}
        # Existing unique log is intentionally backdated: new recency must use the private last-click marker.
        self.f.db.execute(f'update contacts."contact_click_logs_{self.cid}" set ts=%s where contact_id=%s',int(history.utc(old).timestamp()),contact)
        self.assertFalse(self.evaluate(contact,window=window));self.assertFalse(self.segment_result(email,window=window))
        self.campaign_event(camp,email,now-timedelta(minutes=1))
        self.assertTrue(self.evaluate(contact,window=window));self.assertFalse(self.evaluate(contact,True,window))
        self.assertTrue(self.segment_result(email,window=window));self.assertFalse(self.segment_result(email,True,window))
        self.assertEqual(self.f.db.single(f'select count(*) from contacts."contact_click_logs_{self.cid}" where contact_id=%s',contact),1)
        self.assertEqual(self.f.db.single(f'select ts from contacts."contact_click_logs_{self.cid}" where contact_id=%s',contact),int(history.utc(old).timestamp()))
        marker=history.latest_contact_click(self.f.db,self.cid,contact)
        self.campaign_event(camp,email,old)
        self.assertEqual(history.latest_contact_click(self.f.db,self.cid,contact),marker)
        self.f.user_patch('/api/contactdata/'+email,json={'properties':{'First Name':'Edited',history.LAST_CLICK_PROP:'1'},'tags':[]})
        self.assertEqual(history.latest_contact_click(self.f.db,self.cid,contact),marker)
        self.assertNotIn(history.LAST_CLICK_PROP, str(self.f.user_get('/api/contactdata/'+email)))
    def test_legacy_other_automation_and_enrolment_history_is_account_contact_scoped(self):
        email,contact=self.f.create_contact();other_email,other=self.f.create_contact()
        event=self.f.insert_open_event('other-journey','old-enrolment',contact,email,'other-email',event_type='click')
        window={'amount':28,'unit':'days'}
        self.assertTrue(self.evaluate(contact,window=window));self.assertTrue(self.segment_result(email,window=window))
        self.assertFalse(self.evaluate(other,window=window));self.assertFalse(self.segment_result(other_email,window=window))
        self.f.db.execute('update automation_email_events set cid=%s where id=%s','foreign-account',event)
        self.assertFalse(self.evaluate(contact));self.assertFalse(self.segment_result(email))
        self.f.db.execute('delete from automation_email_events where id=%s',event)
    def test_opens_and_untracked_clicks_do_not_count(self):
        email,contact=self.f.create_contact();camp=self.campaign(email,datetime.utcnow()-timedelta(days=1))
        self.f.db.execute(f'update contacts."contacts_{self.cid}" set props=props-%s where contact_id=%s',history.LAST_CLICK_PROP,contact)
        self.f.db.execute(f'delete from contacts."contact_click_logs_{self.cid}" where contact_id=%s',contact)
        self.campaign_event(camp,email,datetime.utcnow(),kind='open')
        self.campaign_event(camp,email,datetime.utcnow(),tracked=False)
        self.assertFalse(self.evaluate(contact));self.assertFalse(self.segment_result(email))
    def test_malformed_history_holds_inactivity_checks_instead_of_treating_it_as_no_click(self):
        import falcon
        email,contact=self.f.create_contact()
        self.f.db.execute(f'update contacts."contacts_{self.cid}" set props=props||%s where contact_id=%s',
            {history.LAST_CLICK_PROP:['invalid']},contact)
        with self.assertRaises(falcon.HTTPBadRequest):self.evaluate(contact,True,{'amount':28,'unit':'days'})
        with self.assertRaises(ValueError):self.segment_result(email,True,{'amount':28,'unit':'days'})
        self.assertFalse(self.f.db.single('select unsubscribed from unsublogs where cid=%s and email=%s',self.cid,email))
    def test_transactional_clicks_do_not_mark_marketing_activity(self):
        email,contact=self.f.create_contact();message=shortuuid.uuid();tag='owned-'+shortuuid.uuid()
        try:
            events.write_txn(self.f.db,email,'click','txn'+self.cid,tag,message,'','','',self.cid,'',datetime.utcnow(),'',1,True,'','')
            self.assertFalse(self.evaluate(contact));self.assertTrue(self.evaluate(contact,True))
            self.assertFalse(self.segment_result(email));self.assertTrue(self.segment_result(email,True))
        finally:
            self.f.db.execute('delete from txnlogs where msgid=%s and tag=%s',message,tag)
            self.f.db.execute('delete from txnstats where cid=%s and tag=%s',self.cid,tag)

    def test_publication_and_segments_reject_malformed_periods(self):
        a=self.f.create_compound_condition_automation(items=[{'type':history.CLICK_TYPES[0],'lookback':{'amount':3,'unit':'months'}}]);self.owned.append(a['id'])
        self.assertIn('published',a)
        bad={'type':'MarketingClicks','action':'not_clicked','lookback':{'amount':0,'unit':'days'}}
        response=self.f.simulate_post('/api/segments',headers=self.f.headers(),json={'name':'Invalid history period','parts':[bad]})
        self.assertEqual(response.status_code,400,response.text)
        self.assertNotIn('id',response.json)
    def test_negative_branch_unsubscribes_only_the_inactive_owned_contact(self):
        active,active_id=self.f.create_contact();inactive,inactive_id=self.f.create_contact()
        self.campaign(active,datetime.utcnow()-timedelta(minutes=2))
        nodes=[{'id':'check','type':'if_conditions','label':'Inactive','condition':{'mode':'all','items':[{'type':history.CLICK_TYPES[1],'lookback':{'amount':28,'unit':'days'}}]},'yes_node_id':'unsubscribe','no_node_id':'keep'},
            {'id':'unsubscribe','type':'unsubscribe_contact','label':'Unsubscribe inactive fixture'},
            {'id':'keep','type':'exit','label':'Keep engaged fixture'}]
        a=self.f.create_automation(nodes=nodes);self.owned.append(a['id'])
        for email,contact,expected in [(active,active_id,'keep'),(inactive,inactive_id,'unsubscribe')]:
            enrolment=self.f.enrol(a['id'],email)
            result=self.f.run_next(a['id'],enrolment['id']);self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json['enrolment']['current_node_id'],expected)
            done=self.f.run_next(a['id'],enrolment['id']);self.assertEqual(done.status_code,200,done.text)
            blocked=self.f.db.single('select unsubscribed from unsublogs where cid=%s and email=%s',self.cid,email)
            self.assertEqual(bool(blocked),email==inactive)


class TestTrackedAutomationClicks(engagement.TestAutomationEmailEvents):
    # Existing tracked-link controls run too; the added case checks recency and
    # count preservation through the real authenticated public redirect path.
    def test_tracked_redirect_updates_recency_on_repeat(self):
        email,contact=self.create_contact();send=self.create_automation_send_step_run(contact,email)
        tracking=self.create_mailgun_tracking();link=shortuuid.uuid()
        self.db.execute('insert into links (id,url,campaign,index,track) values (%s,%s,%s,%s,%s)',link,'https://example.invalid/owned',send['step_run_id'],2,True)
        self.created_link_ids.append(link)
        self.assertEqual(self.track('click',send['step_run_id'],email,tracking,link).status_code,301)
        cid=self.user_cookie['cid'];first=history.latest_contact_click(self.db,cid,contact)
        self.db.execute(f'update contacts."contacts_{cid}" set props=props-%s where contact_id=%s',history.LAST_CLICK_PROP,contact)
        self.db.execute('update automation_email_events set ts=now()-interval \'130 days\' where cid=%s and contact_id=%s',cid,contact)
        self.assertEqual(self.track('click',send['step_run_id'],email,tracking,link).status_code,301)
        self.assertGreaterEqual(history.latest_contact_click(self.db,cid,contact),first)
        self.assertEqual(len([row for row in self.event_rows(send['step_run_id']) if row[0]=='click']),1)
