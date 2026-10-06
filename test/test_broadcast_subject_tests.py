"""Disposable database tests; all dispatch is logged or explicitly faked."""
import copy
import os
import time
import threading
from io import BytesIO
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch, Mock

import falcon
import shortuuid
import test_base
from api import broadcast_subject_tests as ab, campaigns, events
from api.shared.db import DB
from api.shared.utils import MPDictWriter, redis_connect
from api.shared.s3 import s3_write_stream, s3_write
from api.shared.send import validate_sender_domains
from api.migrations import add_broadcast_subject_tests


def config():
    return {"enabled": True, "variants": [{"subject": "Control {{Name}}", "weight": 50},
            {"subject": "Challenger {{Name}}", "weight": 50}], "maximum_sends": 4, "hours": 3, "metric": "ctr"}


class TestBroadcastSubjects(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.cid = self.user_cookie["cid"]
        self.db.set_cid(None)
        self.company = self.db.companies.get(self.cid)
        self.db.companies.patch(self.cid, {"broadcast_subject_tests_enabled": True})
        self.route_id = self.company["routes"][0]
        self.route = self.db.routes.get(self.route_id)
        self.db.set_cid(self.route["cid"])
        self.backend = self.db.debug_email_backends.add({"name": "Disposable log backend"})
        self.db.set_cid(None)
        self.db.routes.patch(self.route_id, {"published": {"rules": [{"domaingroup": "", "splits": [{"policy": self.backend, "pct": 100}]}]}})
        self.db.set_cid(self.cid)
        self.camp = self.db.campaigns.get(self.db.campaigns.add({
            "name": "Disposable subject test", "subject": "Ordinary", "subject_test": config(),
            "route": self.route_id, "type": "raw", "rawText": "<p>Hello {{Name}}</p>",
            "fromemail": "sender@example.invalid", "returnpath": "sender@example.invalid",
            "replyto": "sender@example.invalid", "fromname": "Synthetic", "preheader": "",
            "parts": [], "bodyStyle": {}, "lists": [], "segments": [], "supplists": [],
            "suppsegs": [], "supptags": [], "tags": [], "disableopens": False,
            "when": "draft", "count": 0, "delivered": 0, "send": 0, "soft": 0, "hard": 0,
            "sinkstatus": {}, "openaddtags": [], "openremtags": [], "clickaddtags": [],
            "clickremtags": [], "sendaddtags": [], "sendremtags": [], "funnel": ""}))
        self.campaign_id = self.camp["id"]
        self.path = "/api/broadcasts/" + self.campaign_id
        self.db.set_cid(None)
        self.addCleanup(self.cleanup)
        patch("api.campaigns.validate_campaign_sender").start()
        patch("api.campaigns.get_camp_screenshot").start()
        self.eligibility = patch("api.broadcast_subject_tests.eligible", side_effect=lambda db, camp, recips: {r.lower() for r in recips})
        self.eligibility.start()
        patch("api.shared.send.check_send_limit", side_effect=lambda *args: args[-1]).start()
        self.addCleanup(patch.stopall)
        s3_write(os.environ["s3_databucket"], "templates/test-%s" % self.campaign_id, b"<p>Hello {{Name}}</p>")

    def cleanup(self):
        self.db.set_cid(None)
        self.db.execute("delete from campaigns where id=%s", self.campaign_id)
        self.db.execute("delete from debug_email_logs where data->'source_ids'->>'campaign_id'=%s", self.campaign_id)
        self.db.execute("delete from debug_email_backends where id=%s", self.backend)
        for table in ("ses", "mailgun", "sparkpost", "sinks"):
            self.db.execute("delete from " + table + " where id=%s", self.backend)
        self.db.execute("delete from sesmessages where campid=%s", self.campaign_id)
        self.db.routes.patch(self.route_id, {"published": self.route["published"]})
        self.db.companies.patch(self.cid, {"broadcast_subject_tests_enabled": self.company.get("broadcast_subject_tests_enabled", False)})
        self.db.close()

    def headers(self):
        return {"X-Auth-UID": self.user_cookie["uid"], "X-Auth-Cookie": self.user_cookie["id"]}

    def stage(self, count=10, policy="debug_log", domains=1):
        buf = BytesIO()
        writer = MPDictWriter(buf, ["Email", "Name"])
        writer.writeheader()
        for i in range(count):
            writer.writerow({"Email": "person%d@%s" % (i, "example.invalid" if domains == 1 else "domain%d.invalid" % (i % domains)), "Name": "Person %d" % i})
        buf.seek(0)
        listkey = "lists/test-%s/a.blk" % self.campaign_id
        s3_write_stream(os.environ["s3_databucket"], listkey, buf)
        payload = {"policytype": policy, "sinkid": self.backend, "sendid": "initial",
            "from": "sender@example.invalid", "returnpath": "sender@example.invalid",
            "fromdomain": "example.invalid", "replyto": "sender@example.invalid", "subject": "Ordinary",
            "template": "templates/test-%s" % self.campaign_id, "listkey": listkey, "settingsid": self.backend}
        ab.ingest(self.db, self.camp, payload)
        ab.finalize(self.db, self.camp)
        return payload

    def doc(self):
        return ab.experiment(self.db, self.cid, self.campaign_id)

    def tick(self):
        ab.tick(self.campaign_id)

    def expire(self):
        doc = self.doc()
        doc["deadline"] = ab.stamp(ab.now()-timedelta(hours=1))
        ab.save(self.db, self.cid, self.campaign_id, doc)

    def tracking_event(self, recipient, kind, *, tracked=True, broadcast=True):
        with patch("api.events.get_geoloc", return_value=(None,) * 7), \
             patch("api.events.contacts.update"), patch("api.events.send_webhooks"):
            events.write_list(self.db, recipient, kind, self.camp, broadcast,
                "", "", "example.invalid", self.cid, "", None, "", -1,
                tracked, "127.0.0.1", "Synthetic test")

    def install_admin_dkim(self, entry):
        self.db.set_cid(self.route["cid"])
        old = self.db.dkimentries.get_singleton()
        self.db.dkimentries.patch_singleton({"entries": {"example.invalid": entry}})
        self.db.set_cid(None)
        self.addCleanup(lambda: self.db.execute("update dkimentries set data=%s where id=%s", {k: v for k, v in old.items() if k not in ("id", "cid")}, old["id"]))

    def test_sender_accepts_completed_admin_dkim_on_assigned_route(self):
        self.install_admin_dkim({"txtvalue": "v=DKIM1; p=synthetic", "private": "synthetic"})
        validate_sender_domains(self.db, self.cid, self.camp["fromemail"], self.camp["returnpath"])

    def test_sender_rejects_incomplete_admin_dkim(self):
        for entry in ({}, {"txtvalue": "v=DKIM1; p=synthetic"}, {"private": "synthetic"}):
            self.install_admin_dkim(entry)
            with self.assertRaises(falcon.HTTPBadRequest):
                validate_sender_domains(self.db, self.cid, self.camp["fromemail"], self.camp["returnpath"])

    def test_sender_rejects_admin_dkim_without_assigned_published_route(self):
        self.install_admin_dkim({"txtvalue": "v=DKIM1; p=synthetic", "private": "synthetic"})
        self.db.companies.patch(self.cid, {"routes": []})
        self.addCleanup(lambda: self.db.companies.patch(self.cid, {"routes": self.company["routes"]}))
        with self.assertRaises(falcon.HTTPBadRequest):
            validate_sender_domains(self.db, self.cid, self.camp["fromemail"], self.camp["returnpath"])

    def test_sender_rejects_admin_dkim_for_another_domain(self):
        self.install_admin_dkim({"txtvalue": "v=DKIM1; p=synthetic", "private": "synthetic"})
        with self.assertRaises(falcon.HTTPBadRequest):
            validate_sender_domains(self.db, self.cid, "sender@other.invalid", self.camp["returnpath"])

    def test_broadcast_handler_attributes_tracked_click_once(self):
        self.stage()
        self.db.execute("update broadcast_subject_recipients set status='accepted' where campaign_id=%s and cohort='sample'", self.campaign_id)
        recipient = self.db.single("select recipient from broadcast_subject_recipients where campaign_id=%s and cohort='sample' limit 1", self.campaign_id)
        self.tracking_event(recipient, "click")
        first = self.db.single("select data from broadcast_subject_recipients where campaign_id=%s and recipient=%s", self.campaign_id, recipient)
        self.assertIn("clicked_at", first)
        self.assertIn("opened_at", first)
        self.tracking_event(recipient, "click")
        self.tracking_event(recipient, "open")
        self.assertEqual(first, self.db.single("select data from broadcast_subject_recipients where campaign_id=%s and recipient=%s", self.campaign_id, recipient))

    def test_broadcast_handler_excludes_untracked_click_and_funnel(self):
        self.stage()
        self.db.execute("update broadcast_subject_recipients set status='accepted' where campaign_id=%s and cohort='sample'", self.campaign_id)
        recipient = self.db.single("select recipient from broadcast_subject_recipients where campaign_id=%s and cohort='sample' limit 1", self.campaign_id)
        self.tracking_event(recipient, "click", tracked=False)
        self.tracking_event(recipient, "click", broadcast=False)
        data = self.db.single("select data from broadcast_subject_recipients where campaign_id=%s and recipient=%s", self.campaign_id, recipient)
        self.assertNotIn("clicked_at", data)
        self.assertNotIn("opened_at", data)

    def test_transactional_handler_does_not_attribute_broadcast(self):
        db = Mock()
        db.single.return_value = None
        with patch("api.events.broadcast_subject_tests.record_event") as record:
            events.write_txn(db, "person@example.invalid", "click", "txn" + self.cid,
                "synthetic", "synthetic", "", "", "example.invalid", self.cid,
                "", None, "", -1, True, "127.0.0.1", "Synthetic test")
        record.assert_not_called()

    def test_disabled_default_and_user_timeframe(self):
        self.assertEqual(ab.configuration(None), {"enabled": False})
        self.assertEqual(ab.configuration({"enabled": False}), {"enabled": False})
        for hours in (1, 1.5, 24, 8760):
            self.assertEqual(ab.configuration(dict(config(), hours=hours))["hours"], hours)
        for hours in (0, -1, True, float("nan"), 8761, "3"):
            with self.assertRaises(falcon.HTTPBadRequest):
                ab.configuration(dict(config(), hours=hours))

    def test_validation(self):
        for changes in ({"metric": "cto"}, {"maximum_sends": True}, {"maximum_sends": 1},
                        {"extra": True}, {"variants": [{"subject": "same", "weight": 50}]*2}):
            with self.assertRaises(falcon.HTTPBadRequest):
                ab.configuration(dict(config(), **changes))
        with self.assertRaises(falcon.HTTPBadRequest):
            ab.configuration(dict(config(), metric="or"), True)

    def test_migration_and_assignment_idempotency(self):
        add_broadcast_subject_tests.run(self.db)
        add_broadcast_subject_tests.run(self.db)
        payload = self.stage(25)
        before = self.db.execute("select recipient,cohort,variant_id from broadcast_subject_recipients where campaign_id=%s order by recipient", self.campaign_id).fetchall()
        ab.ingest(self.db, self.camp, payload, "example.invalid")
        ab.finalize(self.db, self.camp)
        self.assertEqual(before, self.db.execute("select recipient,cohort,variant_id from broadcast_subject_recipients where campaign_id=%s order by recipient", self.campaign_id).fetchall())
        self.assertEqual(4, sum(r[1] == "sample" for r in before))
        self.assertEqual(21, sum(r[1] == "remainder" for r in before))
        self.assertEqual([2, 2], [v["assigned"] for v in ab.statistics(self.db, self.cid, self.campaign_id, self.doc())])

    def test_small_audience_and_weight_balance(self):
        with self.assertRaises(falcon.HTTPBadRequest):
            self.stage(1)
        for n in range(2, 80):
            values = ab.allocations(config()["variants"], n)
            self.assertEqual(n, sum(s for _, s in values))
            self.assertLessEqual(abs(values[0][1]-values[1][1]), 1)

    def test_log_sample_wait_then_rollout(self):
        self.stage()
        self.tick()
        self.assertEqual(4, self.db.single("select count(*) from debug_email_logs where data->'source_ids'->>'campaign_id'=%s", self.campaign_id))
        self.tick()
        self.assertEqual("observing", self.doc()["status"])
        self.assertFalse(self.db.campaigns.get(self.campaign_id).get("finished_at"))
        report = self.user_get(self.path+"/subject-tests")
        self.assertTrue(all(v["ctr"] is None and v["deliveries"] == 0 for v in report["statistics"]))
        self.expire()
        self.tick()
        self.tick()
        self.assertEqual("complete", self.doc()["status"])
        self.assertEqual("no_clear_winner_control", self.doc()["decision"]["reason"])
        logs = self.db.execute("select data from debug_email_logs where data->'source_ids'->>'campaign_id'=%s", self.campaign_id).fetchall()
        self.assertEqual(10, len(logs))
        self.assertEqual(10, len({r[0]["recipient_email"] for r in logs}))
        self.assertTrue(all("Person " in r[0]["subject"] for r in logs))
        self.tick()
        self.assertEqual(10, self.db.single("select count(*) from debug_email_logs where data->'source_ids'->>'campaign_id'=%s", self.campaign_id))

    def test_delivery_events_unique_and_decision_immutable(self):
        self.stage(policy="ses")
        with patch("api.campaigns.send_queued_camp"):
            self.tick()
        doc = self.doc()
        challenger = doc["variants"][1]["id"]
        rows = self.db.execute("select recipient,variant_id from broadcast_subject_recipients where campaign_id=%s and cohort='sample'", self.campaign_id).fetchall()
        for recipient, variant in rows:
            ab.record_event(self.db, self.cid, self.campaign_id, recipient, "send")
            ab.record_event(self.db, self.cid, self.campaign_id, recipient, "send")
            if variant == challenger:
                ab.record_event(self.db, self.cid, self.campaign_id, recipient, "click")
                ab.record_event(self.db, self.cid, self.campaign_id, recipient, "click")
        self.tick()
        self.expire()
        with patch("api.campaigns.send_queued_camp"):
            self.tick()
        decided = self.doc()
        self.assertEqual(challenger, decided["winner_id"])
        self.assertEqual([2, 2], [s["deliveries"] for s in decided["decision"]["statistics"]])
        for recipient, _ in rows:
            ab.record_event(self.db, self.cid, self.campaign_id, recipient, "click")
        self.assertEqual(decided["decision"], self.doc()["decision"])

    def test_manual_winner_and_stale_version(self):
        self.stage()
        doc = self.doc()
        body = {"action": "winner", "version": doc["version"], "variant_id": doc["variants"][1]["id"]}
        self.user_post(self.path+"/subject-tests", json=body)
        self.assertEqual(409, self.simulate_post(self.path+"/subject-tests", headers=self.headers(), json=body).status_code)
        self.tick()
        self.assertEqual(10, self.db.single("select count(*) from debug_email_logs where data->'source_ids'->>'campaign_id'=%s", self.campaign_id))
        self.assertEqual(1, self.db.single("select count(distinct variant_id) from broadcast_subject_recipients where campaign_id=%s", self.campaign_id))

    def test_account_isolation_and_gate_pause(self):
        self.stage()
        self.assertIsNone(ab.experiment(self.db, "another-account", self.campaign_id))
        self.db.companies.patch(self.cid, {"broadcast_subject_tests_enabled": False})
        self.tick()
        self.assertEqual("sampling", self.doc()["status"])
        self.assertEqual(0, self.db.single("select count(*) from broadcast_subject_batches where campaign_id=%s", self.campaign_id))

    def test_cancellation_and_content_lock(self):
        self.stage()
        self.db.campaigns.patch(self.campaign_id, {"sent_at": ab.stamp()})
        self.assertEqual(409, self.simulate_post(self.path+"/update", headers=self.headers(), json={"subject": "Changed"}).status_code)
        self.user_post(self.path+"/cancel")
        self.tick()
        self.assertEqual("canceled", self.doc()["status"])
        self.assertEqual(0, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='pending'", self.campaign_id))

    def test_uncertain_handoff_never_replayed(self):
        self.stage()
        with patch("api.campaigns.send_queued_camp", side_effect=TimeoutError("ambiguous fake acceptance")) as sender:
            self.tick()
            calls = sender.call_count
            for batch, in self.db.execute("select id from broadcast_subject_batches where campaign_id=%s", self.campaign_id):
                ab.send_batch(batch)
            self.assertEqual(calls, sender.call_count)
        self.assertEqual(4, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='uncertain'", self.campaign_id))

    def test_claimed_crash_recovery(self):
        self.stage()
        with patch("api.broadcast_subject_tests.run_task"):
            self.tick()
        self.db.execute("update broadcast_subject_batches set status='claimed',data=data||%s where campaign_id=%s", {"handoff_at": ab.stamp()}, self.campaign_id)
        self.tick()
        self.assertEqual(4, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='uncertain'", self.campaign_id))
        self.assertEqual("observing", self.doc()["status"])

    def test_sampling_cutoff_preserves_unattempted_audience(self):
        self.stage()
        doc = self.doc()
        doc["sampling_deadline"] = ab.stamp(ab.now()-timedelta(hours=1))
        ab.save(self.db, self.cid, self.campaign_id, doc)
        self.tick()
        self.assertTrue(self.doc()["underfilled"])
        self.assertEqual(10, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and cohort='remainder'", self.campaign_id))

    def test_claimed_crash_before_handoff_is_safe_to_retry(self):
        self.stage()
        with patch("api.broadcast_subject_tests.run_task"):
            self.tick()
        self.db.execute("update broadcast_subject_batches set status='claimed' where campaign_id=%s", self.campaign_id)
        with patch("api.campaigns.send_queued_camp") as sender:
            self.tick()
        self.assertEqual(0, sender.call_count)
        self.assertEqual(4, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='not_sent'", self.campaign_id))

    def test_delivery_during_ambiguous_handoff_remains_confirmed(self):
        self.stage()
        def partial_delivery(*args, **kwargs):
            for recipient, in self.db.execute("select recipient from broadcast_subject_recipients where campaign_id=%s and status='claimed'", self.campaign_id).fetchall():
                ab.record_event(self.db, self.cid, self.campaign_id, recipient, "send")
            raise TimeoutError("fake response lost after confirmed delivery")
        with patch("api.campaigns.send_queued_camp", side_effect=partial_delivery):
            self.tick()
        self.assertEqual(4, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='accepted' and data ? 'delivered_at'", self.campaign_id))
        self.assertEqual(0, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='uncertain'", self.campaign_id))

    def test_suppression_at_dispatch(self):
        self.stage()
        with patch("api.broadcast_subject_tests.eligible", return_value=set()):
            self.tick()
        self.assertEqual(4, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='skipped'", self.campaign_id))
        self.assertEqual(0, self.db.single("select count(*) from debug_email_logs where data->'source_ids'->>'campaign_id'=%s", self.campaign_id))

    def test_concurrent_winner_decisions(self):
        self.stage()
        doc = self.doc()
        def choose(variant):
            db = DB()
            try:
                with ab.locked(db, self.campaign_id), db.transaction():
                    ab.select(db, self.cid, self.campaign_id, ab.experiment(db, self.cid, self.campaign_id), variant)
                return "selected"
            except falcon.HTTPConflict:
                return "conflict"
            finally:
                db.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(choose, [v["id"] for v in doc["variants"]]))
        self.assertEqual(["conflict", "selected"], sorted(outcomes))

    def test_duplication_has_no_runtime_state(self):
        self.stage()
        self.db.set_cid(self.cid)
        duplicate = campaigns.dupe_campaign(self.db, copy.deepcopy(self.db.campaigns.get(self.campaign_id)))
        try:
            copied = self.db.campaigns.get(duplicate)
            self.assertTrue(copied["subject_test"]["enabled"])
            self.assertNotIn("subject_test_status", copied)
            self.assertIsNone(ab.experiment(self.db, self.cid, duplicate))
        finally:
            self.db.execute("delete from campaigns where id=%s", duplicate)

    def test_draft_round_trip_and_stale_edits(self):
        cfg = dict(config(), hours=6.5)
        self.user_patch(self.path, json={"subject_test": cfg, "subject_test_revision": 0})
        saved = self.user_get(self.path)
        self.assertEqual(6.5, saved["subject_test"]["hours"])
        self.assertEqual(1, saved["subject_test_revision"])
        self.assertEqual(409, self.simulate_patch(self.path, headers=self.headers(), json={"subject_test": config(), "subject_test_revision": 0}).status_code)
        self.user_patch(self.path, json={"subject_test": {"enabled": False}, "subject_test_revision": 1})
        self.assertFalse(self.user_get(self.path)["subject_test"]["enabled"])

    def test_unverified_sender_can_create_and_edit_both_editor_drafts(self):
        validation=patch("api.campaigns.validate_campaign_sender",side_effect=AssertionError("Drafts must not validate sending domains")).start()
        for editor in ("beefree", "wysiwyg"):
            draft=self.user_post("/api/broadcasts", json={
                "name": "Unverified draft "+editor, "subject": "Draft",
                "fromemail": "sender@unverified.invalid", "fromname": "Synthetic",
                "returnpath": "bounces@unverified.invalid", "type": editor,
                "when": "draft", "parts": [], "bodyStyle": {}, "rawText": ""})
            try:
                self.user_patch("/api/broadcasts/"+draft["id"], json={
                    "subject": "Edited draft", "fromemail": "changed@unverified.invalid"})
                self.assertEqual("Edited draft",self.user_get("/api/broadcasts/"+draft["id"])["subject"])
            finally:
                self.db.execute("delete from campaigns where id=%s",draft["id"])
        validation.assert_not_called()

    def test_unverified_sender_still_blocks_immediate_creation(self):
        with patch("api.campaigns.run_task") as dispatch:
            response=self.simulate_post("/api/broadcasts",headers=self.headers(),json={
                "name": "Rejected immediate send", "subject": "Draft",
                "fromemail": "sender@unverified.invalid", "fromname": "Synthetic",
                "returnpath":"sender@unverified.invalid", "rawText":"", "when": "sendnow"})
        self.assertEqual(400,response.status_code)
        self.assertIn("Custom Domains",response.text)
        dispatch.assert_not_called()

    def test_unverified_draft_still_blocks_broadcast_start(self):
        self.db.set_cid(self.cid)
        self.db.campaigns.patch(self.campaign_id,{"fromemail":"sender@unverified.invalid"})
        def validate(db,camp):
            campaigns.validate_sender_domains(db,camp["cid"],camp.get("fromemail"),camp.get("returnpath"))
        with patch("api.campaigns.validate_campaign_sender",side_effect=validate),patch("api.campaigns.run_task") as dispatch:
            response=self.simulate_post(self.path+"/start",headers=self.headers())
        self.assertEqual(400,response.status_code)
        self.assertIn("Custom Domains",response.text)
        dispatch.assert_not_called()

    def test_unverified_draft_still_blocks_preview_send(self):
        self.db.set_cid(self.cid)
        self.db.campaigns.patch(self.campaign_id,{"fromemail":"sender@unverified.invalid"})
        def validate(db,camp):
            campaigns.validate_sender_domains(db,camp["cid"],camp.get("fromemail"),camp.get("returnpath"))
        with patch("api.campaigns.validate_campaign_sender",side_effect=validate),patch("api.campaigns.send_backend_mail") as dispatch:
            response=self.simulate_post(self.path+"/test",headers=self.headers(),json={
                "to":"preview@example.invalid","route":self.route_id})
        self.assertEqual(400,response.status_code)
        dispatch.assert_not_called()

    def test_update_endpoint_allows_drafts_but_checks_active_senders(self):
        def validate(db,camp):
            campaigns.validate_sender_domains(db,camp["cid"],camp.get("fromemail"),camp.get("returnpath"))
        with patch("api.campaigns.validate_campaign_sender",side_effect=validate):
            self.user_post(self.path+"/update",json={"fromemail":"sender@unverified.invalid"})
            self.db.set_cid(self.cid)
            self.db.campaigns.patch(self.campaign_id,{
                "sent_at":"2026-01-01T00:00:00Z","subject_test":{"enabled":False}})
            response=self.simulate_post(self.path+"/update",headers=self.headers(),json={
                "fromemail":"changed@unverified.invalid"})
        self.assertEqual(400,response.status_code)
        self.assertIn("Custom Domains",response.text)

    def test_preview_selects_subject_without_experiment(self):
        with patch("api.campaigns.generate_html", return_value=("<p>Test</p>", [])), patch("api.campaigns.send_backend_mail") as send:
            self.user_post(self.path+"/test", json={"to": "preview@example.invalid", "route": self.route_id, "subject_variant": 1})
        self.assertIn(config()["variants"][1]["subject"], send.call_args.args)
        self.assertIsNone(self.doc())
        self.assertEqual(400, self.simulate_post(self.path+"/test", headers=self.headers(), json={"to": "preview@example.invalid", "route": self.route_id, "subject_variant": 9}).status_code)

    def test_definite_failure_safe_retry_keeps_assignments(self):
        self.stage()
        with patch("api.broadcast_subject_tests.eligible", side_effect=ValueError("fake prehandoff failure")):
            self.tick()
        failed = self.db.execute("select id from broadcast_subject_batches where campaign_id=%s and status='not_sent'", self.campaign_id).fetchall()
        self.assertTrue(failed)
        self.assertEqual(4, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='not_sent'", self.campaign_id))
        assignments = self.db.execute("select recipient,variant_id from broadcast_subject_recipients where campaign_id=%s order by recipient", self.campaign_id).fetchall()
        for batch, in failed:
            self.user_post(self.path+"/subject-tests", json={"action": "retry", "version": self.doc()["version"], "batch_id": batch})
        self.tick()
        self.assertEqual(4, self.db.single("select count(*) from debug_email_logs where data->'source_ids'->>'campaign_id'=%s", self.campaign_id))
        self.assertEqual(assignments, self.db.execute("select recipient,variant_id from broadcast_subject_recipients where campaign_id=%s order by recipient", self.campaign_id).fetchall())

    def test_route_changes_block_old_backend(self):
        self.stage()
        self.db.routes.patch(self.route_id, {"published": {"rules": [{"domaingroup": "", "splits": [{"policy": "", "pct": 100}]}]}})
        self.tick()
        self.assertEqual(4, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='not_sent'", self.campaign_id))

    def test_remainder_and_log_traffic_cannot_credit_sample(self):
        self.stage()
        self.tick()
        for recipient, in self.db.execute("select recipient from broadcast_subject_recipients where campaign_id=%s", self.campaign_id).fetchall():
            ab.record_event(self.db, self.cid, self.campaign_id, recipient, "send")
            ab.record_event(self.db, self.cid, self.campaign_id, recipient, "click")
        self.assertEqual(0, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and data ? 'delivered_at'", self.campaign_id))

    def test_real_audience_builder_and_suppression_recheck(self):
        self.eligibility.stop()
        self.db.set_cid(self.cid)
        listid = self.db.lists.add({"name": "Disposable audience", "count": 12, "approved": True})
        self.db.set_cid(None)
        contacts = []
        try:
            for i in range(12):
                contact = self.db.single('insert into contacts."contacts_'+self.cid+'"(email,added,props) values(%s,0,%s) returning contact_id', "fixture%d@example.invalid" % i, {"Name": ["Fixture %d" % i], **({"Unsubscribed": ["true"]} if i == 0 else {})})
                contacts.append(contact)
                self.db.execute('insert into contacts."contact_lists_'+self.cid+'"(contact_id,list_id) values(%s,%s)', contact, listid)
            self.db.campaigns.patch(self.campaign_id, {"lists": [listid]})
            self.user_post(self.path+"/start")
            self.assertEqual("sampling", self.doc()["status"])
            self.assertEqual(11, self.doc()["audience"])
            self.assertEqual(0, self.db.single("select count(*) from campqueue where campid=%s", self.campaign_id))
            self.assertEqual(4, self.doc()["sample"])
            removed = self.db.single("select recipient from broadcast_subject_recipients where campaign_id=%s and cohort='sample' limit 1", self.campaign_id)
            self.db.execute('update contacts."contacts_'+self.cid+'" set props=props||%s where email=%s', {"Unsubscribed": ["true"]}, removed)
            self.tick()
            self.assertEqual(3, self.db.single("select count(*) from debug_email_logs where data->'source_ids'->>'campaign_id'=%s", self.campaign_id))
            self.tick()
            self.expire()
            self.tick()
            self.tick()
            self.assertEqual("complete", self.doc()["status"])
            self.assertEqual(10, self.db.single("select count(*) from debug_email_logs where data->'source_ids'->>'campaign_id'=%s", self.campaign_id))
        finally:
            self.db.execute('delete from contacts."contact_lists_'+self.cid+'" where list_id=%s', listid)
            self.db.execute('delete from contacts."contacts_'+self.cid+'" where contact_id=any(%s)', contacts)
            self.db.execute("delete from lists where id=%s", listid)

    def test_bounded_assignment_volume(self):
        started = time.monotonic()
        self.stage(20000)
        self.assertEqual(20000, self.doc()["audience"])
        self.assertEqual(19996, self.doc()["remainder"])
        print("Broadcast assignment: 20000 recipients in %.3fs" % (time.monotonic()-started))

    def adapter(self, provider):
        settings = {"policytype": provider, "name": "Fake provider", "region": "us-east-1",
            "domain": "example.invalid",
            "access": "fake-access", "secret": "fake-secret", "apikey": "fake-key",
            "url": "http://fake.invalid", "accesskey": "fake-key", "ipdata": []}
        table = "sinks" if provider == "mta" else provider
        self.db.execute("insert into " + table + "(id,cid,data) values(%s,%s,%s)", self.backend, self.route["cid"], settings)
        self.stage(policy=provider)
        response = Mock(status_code=200)
        ses = Mock()
        ses.send_email.side_effect = lambda **kwargs: {"MessageId": shortuuid.uuid()}
        with patch("api.shared.send.setup_mg_webhooks"), patch("api.shared.send.boto3.client", return_value=ses), patch("requests.Session.post", return_value=response) as post, patch("api.campaigns.requests.post", return_value=response) as sinkpost:
            self.tick()
        self.assertEqual(4, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='accepted'", self.campaign_id))
        self.assertFalse(self.db.campaigns.get(self.campaign_id).get("finished_at"))
        if provider == "ses":
            self.assertEqual(4, ses.send_email.call_count)
            for call in ses.send_email.call_args_list:
                self.assertIn("Person ", call.kwargs["Message"]["Subject"]["Data"])
        elif provider == "mta":
            self.assertEqual(4, sinkpost.call_count) # settings + send-lists per variant
            self.assertTrue(any("subject" in call.kwargs["json"] for call in sinkpost.call_args_list))
        else:
            self.assertEqual(2, post.call_count)
            for call in post.call_args_list:
                data = call.kwargs.get("json") or call.kwargs["data"]
                metadata = data.get("metadata") or data
                self.assertEqual(self.campaign_id, metadata.get("campid") or metadata["v:campid"])
        return ses

    def test_ses_adapter_and_authenticated_delivery(self):
        self.adapter("ses")
        for mid, recipient in self.db.execute("select id,(select recipient from broadcast_subject_recipients where campaign_id=%s and cohort='sample' order by id limit 1) from sesmessages where campid=%s limit 1", self.campaign_id, self.campaign_id).fetchall():
            events.process_ses_webhook(self.db, {"eventtype": "Delivery", "email": recipient, "domain": "example.invalid", "sinkid": self.backend, "ip": "fake", "ts": ab.stamp(), "hardbounce": False, "msg": "ok", "messageid": mid})
        self.assertEqual(1, sum(v["deliveries"] for v in ab.statistics(self.db, self.cid, self.campaign_id, self.doc())))

    def test_mailgun_adapter_and_delivery(self):
        self.adapter("mailgun")
        recipient = self.db.single("select recipient from broadcast_subject_recipients where campaign_id=%s and cohort='sample' limit 1", self.campaign_id)
        obj = {"eventtype": "delivered", "email": recipient, "domain": "example.invalid", "sinkid": self.backend, "ip": "fake", "ts": 1767225600, "msg": "ok", "settingsid": self.backend, "usercid": self.cid, "campid": self.campaign_id, "is_camp": True, "trackingid": "fake", "severity": "", "reason": ""}
        events.process_mg_webhook(self.db, redis_connect(), obj)
        self.assertEqual(1, sum(v["deliveries"] for v in ab.statistics(self.db, self.cid, self.campaign_id, self.doc())))

    def test_sparkpost_adapter_and_duplicate_delivery(self):
        self.adapter("sparkpost")
        recipient = self.db.single("select recipient from broadcast_subject_recipients where campaign_id=%s and cohort='sample' limit 1", self.campaign_id)
        event_id = shortuuid.uuid()
        obj = {"eventtype": "delivery", "email": recipient, "domain": "example.invalid", "sinkid": self.backend, "ip": "fake", "ts": 1767225600, "msg": "ok", "settingsid": self.backend, "usercid": self.cid, "campid": self.campaign_id, "is_camp": True, "trackingid": "fake", "event_id": event_id, "bounceclass": ""}
        try:
            events.process_sp_webhook(self.db, redis_connect(), obj)
            events.process_sp_webhook(self.db, redis_connect(), obj)
            self.assertEqual(1, sum(v["deliveries"] for v in ab.statistics(self.db, self.cid, self.campaign_id, self.doc())))
        finally:
            self.db.execute("delete from sparkpost_events where id=%s", event_id)

    def test_mta_adapter_and_authenticated_delivery(self):
        self.adapter("mta")
        recipient = self.db.single("select recipient from broadcast_subject_recipients where campaign_id=%s and cohort='sample' limit 1", self.campaign_id)
        result = self.simulate_post("/api/events/"+self.backend, json={"accesskey": "fake-key", "events": [{"t": "send", "n": 1, "c": self.campaign_id, "e": recipient, "s": self.backend, "i": "127.0.0.1", "d": "example.invalid", "k": self.backend, "ts": 0}], "statevents": []})
        self.assertEqual(200, result.status_code, result.text)
        self.assertEqual(1, sum(v["deliveries"] for v in ab.statistics(self.db, self.cid, self.campaign_id, self.doc())))

    def test_resend_winner_and_explicit_subject(self):
        self.stage()
        doc = self.doc()
        with ab.locked(self.db, self.campaign_id), self.db.transaction():
            ab.select(self.db, self.cid, self.campaign_id, doc, doc["variants"][1]["id"])
        self.db.campaigns.patch(self.campaign_id, {"sent_at": ab.stamp(), "finished_at": ab.stamp(), "subject_test_status": "complete", "resend": True, "resendwhennum": 2, "delivered": 10, "count": 10})
        campaigns.check_resends()
        duplicate = self.db.single("select id from campaigns where data->>'is_resend'=%s", self.campaign_id)
        self.assertIsNotNone(duplicate)
        try:
            copied = self.db.campaigns.get(duplicate)
            self.assertEqual(doc["variants"][1]["subject"], copied["subject"])
            self.assertEqual({"enabled": False}, copied["subject_test"])
            self.assertIsNone(ab.experiment(self.db, self.cid, duplicate))
        finally:
            self.db.execute("delete from campaigns where id=%s", duplicate)

    def test_cross_account_api_cannot_read_or_decide(self):
        self.stage()
        foreign_cid = self.db.companies.add({"name": "Foreign fixture"})
        self.db.set_cid(foreign_cid)
        uid = self.db.users.add({"admin": False, "username": "foreign@example.invalid", "fullname": "Foreign"})
        cookie = self.db.cookies.add({"uid": uid, "admin": False, "lastused": ab.stamp()})
        self.db.set_cid(None)
        try:
            headers = {"X-Auth-UID": uid, "X-Auth-Cookie": cookie}
            self.assertEqual(403, self.simulate_get(self.path+"/subject-tests", headers=headers).status_code)
            self.assertEqual(403, self.simulate_post(self.path+"/subject-tests", headers=headers, json={"action": "winner", "version": 1, "variant_id": self.doc()["variants"][0]["id"]}).status_code)
            self.assertEqual("sampling", self.doc()["status"])
        finally:
            self.db.execute("delete from cookies where id=%s", cookie)
            self.db.execute("delete from users where id=%s", uid)
            self.db.execute("delete from companies where id=%s", foreign_cid)

    def test_ordinary_broadcast_uses_legacy_queue(self):
        self.db.campaigns.patch(self.campaign_id, {"subject_test": {"enabled": False}})
        with patch("api.campaigns.get_segment_rows", return_value=[{"Email": ["normal@example.invalid"], "Name": ["Ordinary"], "!!tags": set()}]), patch("api.campaigns.segment_eval_parts", return_value=True), patch("api.campaigns.segment_get_params", return_value=(1, [])):
            self.user_post(self.path+"/start")
        self.assertIsNone(self.doc())
        self.assertEqual(1, self.db.single("select count(*) from campqueue where campid=%s", self.campaign_id))
        self.db.execute("delete from campqueue where campid=%s", self.campaign_id)

    def test_uncertain_reconciles_only_with_confirmed_delivery(self):
        self.stage()
        with patch("api.campaigns.send_queued_camp", side_effect=TimeoutError("fake uncertain send")):
            self.tick()
        rows = self.db.execute("select recipient from broadcast_subject_recipients where campaign_id=%s and status='uncertain'", self.campaign_id).fetchall()
        for recipient, in rows:
            ab.record_event(self.db, self.cid, self.campaign_id, recipient, "open")
        self.assertEqual(4, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='uncertain'", self.campaign_id))
        for recipient, in rows:
            ab.record_event(self.db, self.cid, self.campaign_id, recipient, "send")
        self.assertEqual(0, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='uncertain'", self.campaign_id))

    def test_concurrent_worker_redelivery_commits_once(self):
        self.stage()
        with patch("api.broadcast_subject_tests.run_task"):
            self.tick()
        batch = self.db.single("select id from broadcast_subject_batches where campaign_id=%s order by id limit 1", self.campaign_id)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(ab.send_batch, [batch, batch]))
        self.assertEqual(2, self.db.single("select count(*) from debug_email_logs where data->'source_ids'->>'campaign_id'=%s", self.campaign_id))

    def test_publish_failure_outbox_survives(self):
        self.stage()
        with patch("api.broadcast_subject_tests.run_task", side_effect=RuntimeError("fake publish failure")):
            self.tick()
        self.assertEqual(2, self.db.single("select count(*) from broadcast_subject_batches where campaign_id=%s and status='queued'", self.campaign_id))
        self.tick()
        self.assertEqual(4, self.db.single("select count(*) from debug_email_logs where data->'source_ids'->>'campaign_id'=%s", self.campaign_id))

    def test_file_failure_remains_definitely_not_sent(self):
        self.stage()
        with patch("api.broadcast_subject_tests.s3_write_stream", side_effect=OSError("fake file failure")), patch("api.campaigns.send_queued_camp") as sender:
            self.tick()
        self.assertEqual(0, sender.call_count)
        self.assertEqual(4, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='not_sent'", self.campaign_id))

    def test_cancellation_serializes_with_external_handoff(self):
        self.stage()
        with patch("api.broadcast_subject_tests.run_task"):
            self.tick()
        batch = self.db.single("select id from broadcast_subject_batches where campaign_id=%s limit 1", self.campaign_id)
        entered, release = threading.Event(), threading.Event()
        def send(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(5))
        def cancel():
            db = DB()
            try:
                ab.cancel(db, self.cid, self.campaign_id)
            finally:
                db.close()
        with patch("api.campaigns.send_queued_camp", side_effect=send) as sender, ThreadPoolExecutor(max_workers=2) as pool:
            sending = pool.submit(ab.send_batch, batch)
            self.assertTrue(entered.wait(5))
            canceling = pool.submit(cancel)
            release.set()
            sending.result(timeout=5)
            canceling.result(timeout=5)
            self.tick()
            self.assertEqual(1, sender.call_count)
        self.assertEqual("canceled", self.doc()["status"])
        self.assertEqual(2, self.db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status='logged'", self.campaign_id))

    def test_preparation_timeout_no_dispatch(self):
        ab.prepare(self.db, self.camp)
        doc = self.doc()
        doc["preparation_deadline"] = ab.stamp(ab.now()-timedelta(hours=1))
        ab.save(self.db, self.cid, self.campaign_id, doc)
        self.tick()
        self.assertEqual("failed_preparation", self.doc()["status"])
        self.assertTrue(self.db.campaigns.get(self.campaign_id).get("error"))
        self.assertEqual(0, self.db.single("select count(*) from broadcast_subject_batches where campaign_id=%s", self.campaign_id))

    def test_scheduled_subject_test_starts_through_builder(self):
        with patch("api.campaigns.get_segment_rows", return_value=[{"Email": ["scheduled%d@example.invalid" % i], "Name": ["Scheduled"], "!!tags": set()} for i in range(10)]), patch("api.campaigns.segment_eval_parts", return_value=True), patch("api.campaigns.segment_get_params", return_value=(1, [])):
            self.db.campaigns.patch(self.campaign_id, {"when": "schedule", "scheduled_for": ab.stamp(ab.now()-timedelta(hours=1))})
            campaigns.run_scheduled()
        self.assertEqual("sampling", self.doc()["status"])
        self.assertEqual(10, self.db.campaigns.get(self.campaign_id)["count"])
        self.assertFalse(self.db.campaigns.get(self.campaign_id).get("finished_at"))

    def test_mta_bulk_send_log_updates_recipient_delivery(self):
        self.adapter("mta")
        recipients = [r[0] for r in self.db.execute("select recipient from broadcast_subject_recipients where campaign_id=%s and cohort='sample'", self.campaign_id).fetchall()]
        key = "sendlog-fixture-%s" % self.campaign_id
        s3_write(os.environ["s3_transferbucket"], key, ("\n".join(recipients)).encode())
        result = self.simulate_post("/api/sendlogs/"+self.backend, json={"accesskey": "fake-key", "campid": self.campaign_id, "key": key})
        self.assertEqual(200, result.status_code, result.text)
        self.assertEqual(4, sum(v["deliveries"] for v in ab.statistics(self.db, self.cid, self.campaign_id, self.doc())))

    def test_bad_decision_identifiers_fail_validation(self):
        self.stage()
        for value in (None, [], {}, True, ""):
            result = self.simulate_post(self.path+"/subject-tests", headers=self.headers(), json={"action": "winner", "version": 1, "variant_id": value})
            self.assertEqual(400, result.status_code)

    def test_mta_sample_queue_completion_cannot_finish_parent(self):
        self.adapter("mta")
        result = self.simulate_post("/api/queue/"+self.backend, json={"accesskey": "fake-key", "queue": 0, "completecampaigns": [self.campaign_id]})
        self.assertEqual(200, result.status_code)
        self.assertFalse(self.db.campaigns.get(self.campaign_id).get("finished_at"))
        self.tick()
        self.assertEqual("observing", self.doc()["status"])

    def test_lost_start_task_recovered_from_preparation_intent(self):
        with patch("api.campaigns.run_task"):
            self.user_post(self.path+"/start")
        self.assertEqual("preparing", self.doc()["status"])
        with patch("api.campaigns.get_segment_rows", return_value=[{"Email": ["start%d@example.invalid" % i], "Name": ["Start"], "!!tags": set()} for i in range(10)]), patch("api.campaigns.segment_eval_parts", return_value=True), patch("api.campaigns.segment_get_params", return_value=(1, [])):
            self.tick()
        self.assertEqual("sampling", self.doc()["status"])
        self.assertEqual(10, self.doc()["audience"])
        seed = self.doc()["seed"]
        campaigns.campaign_start(self.campaign_id)
        self.assertEqual(seed, self.doc()["seed"])
