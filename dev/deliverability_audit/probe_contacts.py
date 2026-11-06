"""Disposable-only safety assertions. Expected to expose current audit findings.

Not part of normal test discovery. Exit 1 means an invariant failed, not a
successful compliance check. No real sends or provider calls are performed.
"""
import os
import sys
import unittest

if os.environ.get("EDCOM_DISPOSABLE_VOLUME_CHECK") != "1":
    raise SystemExit("Refusing to run outside the isolated disposable fixture runner")

sys.path.insert(0, "/test")
sys.path.insert(0, "/")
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




from unittest.mock import patch
import shortuuid
from test_automation_email_events import TestAutomationEmailEvents
from api.automations import _automation_send_suppression_reason


class NativeFeedbackSafety(TestAutomationEmailEvents):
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

if __name__ == "__main__":
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(SuppressionSafety)
    for name in ("test_native_automation_complaint_is_suppressed",
                 "test_native_automation_hard_bounce_is_suppressed",
                 "test_native_failure_is_not_acknowledged_as_success"):
        suite.addTest(NativeFeedbackSafety(name))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
