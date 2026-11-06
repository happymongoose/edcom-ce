"""Permanent suppression and native negative-event regression tests."""
import unittest
import test_base
from api.shared.utils import get_contact_id

class SuppressionSafety(test_base.TestBase):
    def seed(self, reason, existing=False):
        lst = self.user_post("/api/lists", json={"name": "audit_" + self._testMethodName})
        cid, lid = lst["cid"], lst["id"]
        address = self._testMethodName + "@example.invalid"
        if existing:
            self.user_post("/api/lists/" + lid + "/feed", json={"email": address})
        self.db.execute(
            """insert into unsublogs(cid,email,rawhash,unsubscribed,complained,bounced)
               values(%s,%s,%s,%s,%s,%s)""",
            cid, address, get_contact_id(self.db,cid,address),
            reason == "Unsubscribed", reason == "Complained", reason == "Bounced",
        )
        if existing:
            self.db.execute(
                f'update contacts."contacts_{cid}" set props=props || %s where email=%s',
                {reason:["true"]},address,
            )
        return cid,lid,address

    def feed(self, reason, existing=False, override=False):
        cid,lid,address=self.seed(reason,existing)
        self.user_post("/api/lists/"+lid+"/feed",
                       json={"email":address,"resubscribe":override,"tags":["audit"]})
        props=self.db.single(f'select props from contacts."contacts_{cid}" where email=%s',address)
        retained=self.db.row("select unsubscribed,complained,bounced from unsublogs where cid=%s and email=%s",cid,address)
        return props,retained

    def test_restored_unsubscribe_preserves_its_reason(self):
        props,retained=self.feed("Unsubscribed")
        self.assertEqual(props.get("Unsubscribed"),["true"])
        self.assertNotEqual(props.get("Bounced"),["true"])
        self.assertEqual(retained,(True,False,False))

    def test_restored_hard_bounce_preserves_its_reason(self):
        props,retained=self.feed("Bounced")
        self.assertEqual(props.get("Bounced"),["true"])
        self.assertNotEqual(props.get("Unsubscribed"),["true"])
        self.assertEqual(retained,(False,False,True))

    def test_resubscribe_cannot_clear_complaint(self):
        props,retained=self.feed("Complained",True,True)
        self.assertEqual(props.get("Complained"),["true"])
        self.assertIsNotNone(retained)
        self.assertTrue(retained[1])

    def test_resubscribe_cannot_clear_hard_bounce(self):
        props,retained=self.feed("Bounced",True,True)
        self.assertEqual(props.get("Bounced"),["true"])
        self.assertIsNotNone(retained)
        self.assertTrue(retained[2])

    def test_resubscribe_requires_evidence_for_opt_out(self):
        props,retained=self.feed("Unsubscribed",True,True)
        self.assertEqual(props.get("Unsubscribed"),["true"])
        self.assertIsNotNone(retained)
        self.assertTrue(retained[0])

    def test_ordinary_update_preserves_complaint(self):
        props,retained=self.feed("Complained",True)
        self.assertEqual(props.get("Complained"),["true"])
        self.assertTrue(retained[1])

    def test_ordinary_update_preserves_unsubscribe(self):
        props,retained=self.feed("Unsubscribed",True)
        self.assertEqual(props.get("Unsubscribed"),["true"])
        self.assertTrue(retained[0])

    def test_restored_complaint_preserves_its_reason(self):
        props,retained=self.feed("Complained")
        self.assertEqual(props.get("Complained"),["true"])
        self.assertEqual(retained,(False,True,False))




    def test_resubscribe_response_reports_retained_block_and_keeps_profile_updates(self):
        cid,lid,address=self.seed('Unsubscribed',True)
        result=self.user_post('/api/lists/'+lid+'/feed',json={
            'email':address,'resubscribe':True,'tags':['profile-still-updated'],'data':{'First Name':'Updated'}})
        self.assertEqual(result['result'],'ok')
        self.assertFalse(result['marketing_eligible'])
        self.assertEqual(result['suppression_reason'],'unsubscribed')
        self.assertEqual(result['resubscribe'],'consent_evidence_required')
        props=self.db.single(f'select props from contacts."contacts_{cid}" where email=%s',address)
        self.assertEqual(props['First Name'],['Updated']);self.assertEqual(props['Unsubscribed'],['true'])


    def test_existing_profile_merges_retained_reasons_once_across_lists(self):
        import shortuuid
        for prop,column,old_value in (('Unsubscribed','unsubscribed',['0']),('Complained','complained',[]),('Bounced','bounced',['off'])):
            with self.subTest(reason=column):
                address='retained-'+shortuuid.uuid().lower()+'@example.invalid'
                control='control-'+shortuuid.uuid().lower()+'@example.invalid'
                first=self.user_post('/api/lists',json={'name':'retained first '+column})['id']
                second=self.user_post('/api/lists',json={'name':'retained second '+column})['id']
                for lid in (first,second):
                    self.user_post('/api/lists/'+lid+'/feed',json={'email':address,'data':{'First Name':'Preserve'}})
                self.user_post('/api/lists/'+first+'/feed',json={'email':control})
                cid=self.user_cookie['cid']
                self.db.execute('update contacts."contacts_'+cid+'" set props=props||%s::jsonb where email=%s',{prop:old_value},address)
                self.db.execute('insert into unsublogs(cid,email,rawhash,unsubscribed,complained,bounced) values(%s,%s,%s,%s,%s,%s)',
                    cid,address,get_contact_id(self.db,cid,address),column=='unsubscribed',column=='complained',column=='bounced')
                from concurrent.futures import ThreadPoolExecutor
                from threading import Barrier
                barrier=Barrier(3)
                def feed_concurrently():
                    barrier.wait(timeout=10)
                    return self.user_post('/api/lists/'+first+'/feed',
                        json={'email':address,'resubscribe':True,'tags':['updated']})
                with ThreadPoolExecutor(max_workers=2) as pool:
                    pending=[pool.submit(feed_concurrently) for _ in range(2)]
                    barrier.wait(timeout=10)
                    for result in pending:
                        self.assertFalse(result.result(timeout=15)['marketing_eligible'])
                for _ in range(2):
                    self.user_post('/api/lists/'+first+'/feed',json={'email':address,'resubscribe':True,'tags':['updated']})
                    props=self.db.single('select props from contacts."contacts_'+cid+'" where email=%s',address)
                    self.assertEqual(props[prop],['true'])
                    self.assertEqual(props['First Name'],['Preserve'])
                    for lid in (first,second):
                        self.assertEqual(self.db.lists.get(lid)[column],1)
                control_props=self.db.single('select props from contacts."contacts_'+cid+'" where email=%s',control)
                self.assertNotEqual(control_props.get(prop),['true'])



from unittest.mock import patch
import shortuuid
import test_automation_email_events as _automation_fixtures
from api.automations import _automation_send_suppression_reason

class NativeFeedbackSafety(unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.fixture=_automation_fixtures.TestAutomationEmailEvents()
        self.fixture.setUp()
        for name in ("db","user_cookie","created_campaign_ids","create_contact",
                     "create_automation_send_step_run","create_sink","velocity_unsubscribe"):
            setattr(self,name,getattr(self.fixture,name))

    def tearDown(self):
        self.fixture.tearDown()
        super().tearDown()

    def assert_native_suppression(self,kind,reason):
        address,contact_id=self.create_contact()
        send=self.create_automation_send_step_run(contact_id,address)
        sink,key=self.create_sink()
        result=self.velocity_unsubscribe(send,address,sink,key,t=kind)
        self.assertEqual(result.status_code,200)
        actual=_automation_send_suppression_reason(
            self.db,self.user_cookie["cid"],contact_id,address)
        self.assertEqual(actual,reason,
            "native automation feedback acknowledged without persisted suppression")

    def test_native_automation_complaint_is_suppressed(self):
        self.assert_native_suppression("complaint","complained")

    def test_native_automation_hard_bounce_is_suppressed(self):
        self.assert_native_suppression("hard","bounced")

    def test_native_failure_is_not_acknowledged_as_success(self):
        address,contact_id=self.create_contact()
        campid=shortuuid.uuid()
        self.created_campaign_ids.append(campid)
        self.db.execute("insert into campaigns(id,cid,data) values(%s,%s,%s)",
            campid,self.user_cookie["cid"],{"name":"Audit failure"})
        sink,key=self.create_sink()
        with patch("api.events.write_list",side_effect=RuntimeError("audit injected failure")) as writer:
            result=self.velocity_unsubscribe({"step_run_id":campid},address,sink,key,t="complaint")
            writer.assert_called_once()
        self.assertEqual(result.status_code,202)
        self.assertEqual(result.json["status"],"held")
        self.assertTrue(result.json["owned"])
        self.assertEqual(self.db.single(
            "select status from native_feedback_batches where sink_id=%s and batch_id=%s",
            sink,result.json["batch_id"]),"held")
