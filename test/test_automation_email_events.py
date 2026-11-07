from datetime import datetime

import shortuuid

import test_base
from api.migrations import add_automation_email_events_table, add_automation_step_runs_table
from api.shared.send import encrypt
from api.shared.utils import clickletters, openletters, unsubletters, randomwords


class TestAutomationEmailEvents(test_base.TestBase):

    def setUp(self):
        super(TestAutomationEmailEvents, self).setUp()
        add_automation_step_runs_table.run(self.db)
        add_automation_email_events_table.run(self.db)
        self.test_id = "automation_email_events_%s" % shortuuid.uuid().lower()
        self.created_emails = []
        self.created_list_ids = []
        self.created_mailgun_ids = []
        self.created_tracking_ids = []
        self.created_sink_ids = []
        self.created_link_ids = []
        self.created_automation_ids = []
        self.created_campaign_ids = []
        self.created_enrolment_ids = []
        self.created_step_run_ids = []

    def tearDown(self):
        cid = self.user_cookie["cid"]
        if self.created_step_run_ids:
            self.db.execute('delete from hourstats where campid = any(%s)', self.created_step_run_ids)
            self.db.execute('delete from statmsgs where campid = any(%s)', self.created_step_run_ids)
            self.db.execute(
                "delete from automation_email_events where send_step_run_id = any(%s)",
                self.created_step_run_ids,
            )
            self.db.execute(
                "delete from automation_step_runs where id = any(%s)",
                self.created_step_run_ids,
            )
        if self.created_enrolment_ids:
            self.db.execute(
                "delete from automation_enrolments where id = any(%s)",
                self.created_enrolment_ids,
            )
        if self.created_automation_ids:
            self.db.execute(
                "delete from automations where id = any(%s)",
                self.created_automation_ids,
            )
        if self.created_campaign_ids:
            self.db.execute(
                "delete from campaigns where id = any(%s)",
                self.created_campaign_ids,
            )
        if self.created_link_ids:
            self.db.execute("delete from links where id = any(%s)", self.created_link_ids)
        if self.created_tracking_ids:
            self.db.execute(
                "delete from mgtracking where id = any(%s)",
                self.created_tracking_ids,
            )
        if self.created_mailgun_ids:
            self.db.execute(
                "delete from mailgun where id = any(%s)",
                self.created_mailgun_ids,
            )
        if self.created_sink_ids:
            self.db.execute('delete from native_feedback_events where sink_id = any(%s)', self.created_sink_ids)
            self.db.execute('delete from native_feedback_batches where sink_id = any(%s)', self.created_sink_ids)
            self.db.execute("delete from sinks where id = any(%s)", self.created_sink_ids)
        if self.created_emails:
            self.db.execute("delete from unsublogs where cid = %s and email = any(%s)", cid, self.created_emails)
            contact_ids = [
                row[0]
                for row in self.db.execute(
                    f"""select contact_id from contacts."contacts_{cid}" where email = any(%s)""",
                    self.created_emails,
                )
            ]
            if contact_ids:
                self.db.execute(
                    f"""delete from contacts."contact_values_{cid}" where contact_id = any(%s)""",
                    contact_ids,
                )
                self.db.execute(
                    f"""delete from contacts."contact_lists_{cid}" where contact_id = any(%s)""",
                    contact_ids,
                )
                self.db.execute(
                    f"""delete from contacts."contact_open_logs_{cid}" where contact_id = any(%s)""",
                    contact_ids,
                )
                self.db.execute(
                    f"""delete from contacts."contact_click_logs_{cid}" where contact_id = any(%s)""",
                    contact_ids,
                )
                self.db.execute(
                    f"""delete from contacts."contact_send_logs_{cid}" where contact_id = any(%s)""",
                    contact_ids,
                )
            self.db.execute(
                f"""delete from contacts."contacts_{cid}" where email = any(%s)""",
                self.created_emails,
            )
        if self.created_list_ids:
            self.db.execute(
                f"""delete from contacts."contact_lists_{cid}" where list_id = any(%s)""",
                self.created_list_ids,
            )
            self.db.execute(
                "delete from lists where id = any(%s) and cid = %s",
                self.created_list_ids,
                cid,
            )
        super(TestAutomationEmailEvents, self).tearDown()

    def create_contact(self):
        suffix = shortuuid.uuid().lower()
        email = "automation-email-events-%s@example.com" % suffix
        lst = self.user_post(
            "/api/lists",
            json={"name": "automation_email_events_%s" % suffix},
        )
        self.created_list_ids.append(lst["id"])
        self.created_emails.append(email)
        self.user_post(
            "/api/lists/%s/feed" % lst["id"],
            json={"email": email, "data": {"First Name": "Automation"}},
        )
        contact_id = self.db.single(
            f"""select contact_id from contacts."contacts_{self.user_cookie['cid']}" where email = %s""",
            email,
        )
        return email, contact_id

    def create_mailgun_tracking(self):
        mailgun_id = shortuuid.uuid()
        tracking_id = shortuuid.uuid()
        self.db.execute(
            "insert into mailgun (id, cid, data) values (%s, %s, %s)",
            mailgun_id,
            self.user_cookie["cid"],
            {"name": "Automation email event backend %s" % self.test_id},
        )
        self.db.execute(
            "insert into mgtracking (id, ip, settingsid, ts) values (%s, %s, %s, %s)",
            tracking_id,
            "127.0.0.1",
            mailgun_id,
            datetime.utcnow(),
        )
        self.created_mailgun_ids.append(mailgun_id)
        self.created_tracking_ids.append(tracking_id)
        return tracking_id

    def create_sink(self):
        sink_id = shortuuid.uuid()
        access_key = "access-%s" % shortuuid.uuid()
        self.db.execute(
            "insert into sinks (id, cid, data) values (%s, %s, %s)",
            sink_id,
            self.user_cookie["cid"],
            {
                "name": "Automation event sink %s" % self.test_id,
                "accesskey": access_key,
            },
        )
        self.created_sink_ids.append(sink_id)
        return sink_id, access_key

    def create_automation_send_step_run(self, contact_id, contact_email):
        automation_id = "automation-%s" % shortuuid.uuid()
        enrolment_id = "enrolment-%s" % shortuuid.uuid()
        step_run_id = shortuuid.uuid()
        automation_email_id = "automation-email-%s" % shortuuid.uuid()
        node_id = "node_send_email_1"
        self.db.execute(
            "insert into automations (id, cid, data) values (%s, %s, %s)",
            automation_id,
            self.user_cookie["cid"],
            {"name": "Automation email events %s" % self.test_id},
        )
        self.db.execute(
            "insert into automation_enrolments (id, cid, automation_id, contact_id, contact_email, data) values (%s, %s, %s, %s, %s, %s)",
            enrolment_id,
            self.user_cookie["cid"],
            automation_id,
            contact_id,
            contact_email,
            {"status": "ready"},
        )
        self.db.execute(
            """
            insert into automation_step_runs
                (id, cid, automation_id, enrolment_id, contact_id, node_id, node_type, data)
            values (%s, %s, %s, %s, %s, %s, 'send_email', %s)
            """,
            step_run_id,
            self.user_cookie["cid"],
            automation_id,
            enrolment_id,
            contact_id,
            node_id,
            {
                "id": step_run_id,
                "created": datetime.utcnow().isoformat() + "Z",
                "automation_email_id": automation_email_id,
                "subject": "Automation tracked subject",
                "sent": True,
            },
        )
        self.created_automation_ids.append(automation_id)
        self.created_enrolment_ids.append(enrolment_id)
        self.created_step_run_ids.append(step_run_id)
        return {
            "automation_id": automation_id,
            "automation_email_id": automation_email_id,
            "enrolment_id": enrolment_id,
            "node_id": node_id,
            "step_run_id": step_run_id,
        }

    def track(self, event_type, step_run_id, email, tracking_id, link_id=None):
        letters = openletters if event_type == "open" else clickletters
        path = "/api/track?t=%s&c=%s&u=%s&r=%s" % (
            randomwords.random_word(self.user_cookie["cid"], letters),
            step_run_id,
            encrypt(email),
            tracking_id,
        )
        if link_id:
            path += "&l=%s" % link_id
        return self.simulate_get(
            path,
            headers={"User-Agent": "AutomationEventTest/1.0"},
        )

    def event_rows(self, step_run_id):
        return self.db.execute(
            """
            select event_type, cid, contact_id, contact_email, automation_id,
                   automation_email_id, enrolment_id, send_node_id, send_step_run_id, data
            from automation_email_events
            where send_step_run_id = %s
            order by ts, id
            """,
            step_run_id,
        ).fetchall()

    def event_row(self, step_run_id, event_type):
        rows = [row for row in self.event_rows(step_run_id) if row[0] == event_type]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def test_automation_open_tracking_writes_event(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        tracking_id = self.create_mailgun_tracking()

        result = self.track("open", send["step_run_id"], email, tracking_id)

        self.assertEqual(result.status_code, 200)
        rows = self.event_rows(send["step_run_id"])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row[0], "open")
        self.assertEqual(row[1], self.user_cookie["cid"])
        self.assertEqual(row[2], contact_id)
        self.assertEqual(row[3], email)
        self.assertEqual(row[4], send["automation_id"])
        self.assertEqual(row[5], send["automation_email_id"])
        self.assertEqual(row[6], send["enrolment_id"])
        self.assertEqual(row[7], send["node_id"])
        self.assertEqual(row[8], send["step_run_id"])
        self.assertEqual(row[9]["provider"], "mailgun")
        self.assertEqual(row[9]["tracking_id"], tracking_id)
        self.assertEqual(row[9]["user_agent"], "AutomationEventTest/1.0")
        self.assertIsNone(
            self.db.single(
                f"""select ts from contacts."contact_open_logs_{self.user_cookie['cid']}" where contact_id = %s and campid = %s""",
                contact_id,
                send["step_run_id"],
            )
        )

    def test_automation_click_tracking_writes_event_with_link_metadata(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        tracking_id = self.create_mailgun_tracking()
        link_id = shortuuid.uuid()
        self.db.execute(
            "insert into links (id, url, campaign, index, track) values (%s, %s, %s, %s, %s)",
            link_id,
            "https://example.com/offer",
            send["step_run_id"],
            2,
            True,
        )
        self.created_link_ids.append(link_id)

        result = self.track("click", send["step_run_id"], email, tracking_id, link_id)

        self.assertEqual(result.status_code, 301)
        self.assertEqual(result.headers["location"], "https://example.com/offer")
        rows = self.event_rows(send["step_run_id"])
        self.assertEqual(len(rows), 2)
        row = self.event_row(send["step_run_id"], "click")
        self.assertEqual(row[0], "click")
        self.assertEqual(row[2], contact_id)
        self.assertEqual(row[5], send["automation_email_id"])
        self.assertEqual(row[9]["link_id"], link_id)
        self.assertEqual(row[9]["link_index"], 2)
        self.assertEqual(row[9]["link_url"], "https://example.com/offer")
        open_row = self.event_row(send["step_run_id"], "open")
        self.assertEqual(open_row[2], contact_id)
        self.assertEqual(open_row[5], send["automation_email_id"])
        self.assertEqual(open_row[9]["inferred"], True)
        self.assertEqual(open_row[9]["inferred_from_event_type"], "click")
        self.assertEqual(open_row[9]["inferred_from_link_id"], link_id)
        self.assertEqual(open_row[9]["inferred_from_link_index"], 2)
        self.assertIsNone(
            self.db.single(
                f"""select ts from contacts."contact_click_logs_{self.user_cookie['cid']}" where contact_id = %s and campid = %s""",
                contact_id,
                send["step_run_id"],
            )
        )

    def test_duplicate_automation_opens_are_idempotent(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        tracking_id = self.create_mailgun_tracking()

        self.assertEqual(self.track("open", send["step_run_id"], email, tracking_id).status_code, 200)
        self.assertEqual(self.track("open", send["step_run_id"], email, tracking_id).status_code, 200)

        self.assertEqual(len(self.event_rows(send["step_run_id"])), 1)

    def test_duplicate_automation_clicks_are_idempotent_by_link(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        tracking_id = self.create_mailgun_tracking()
        link_id = shortuuid.uuid()
        self.db.execute(
            "insert into links (id, url, campaign, index, track) values (%s, %s, %s, %s, %s)",
            link_id,
            "https://example.com/offer",
            send["step_run_id"],
            2,
            True,
        )
        self.created_link_ids.append(link_id)

        self.assertEqual(self.track("click", send["step_run_id"], email, tracking_id, link_id).status_code, 301)
        self.assertEqual(self.track("click", send["step_run_id"], email, tracking_id, link_id).status_code, 301)

        rows = self.event_rows(send["step_run_id"])
        self.assertEqual(len([row for row in rows if row[0] == "click"]), 1)
        self.assertEqual(len([row for row in rows if row[0] == "open"]), 1)

    def test_explicit_automation_open_before_click_is_not_duplicated(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        tracking_id = self.create_mailgun_tracking()
        link_id = shortuuid.uuid()
        self.db.execute(
            "insert into links (id, url, campaign, index, track) values (%s, %s, %s, %s, %s)",
            link_id,
            "https://example.com/offer",
            send["step_run_id"],
            2,
            True,
        )
        self.created_link_ids.append(link_id)

        self.assertEqual(self.track("open", send["step_run_id"], email, tracking_id).status_code, 200)
        self.assertEqual(self.track("click", send["step_run_id"], email, tracking_id, link_id).status_code, 301)

        rows = self.event_rows(send["step_run_id"])
        self.assertEqual(len([row for row in rows if row[0] == "click"]), 1)
        self.assertEqual(len([row for row in rows if row[0] == "open"]), 1)
        open_row = self.event_row(send["step_run_id"], "open")
        self.assertNotEqual(open_row[9].get("inferred"), True)

    def test_provider_event_endpoint_captures_automation_open(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        sink_id, access_key = self.create_sink()

        result = self.simulate_post(
            "/api/events/%s" % sink_id,
            json={
                "accesskey": access_key,
                "events": [
                    {
                        "t": "open",
                        "c": send["step_run_id"],
                        "e": email,
                        "s": "provider-settings-id",
                        "i": "127.0.0.1",
                        "d": "example.com",
                        "k": sink_id,
                        "ts": 0,
                        "p": "203.0.113.10",
                        "a": "ProviderEventTest/1.0",
                    }
                ],
                "statevents": [],
            },
        )

        self.assertEqual(result.status_code, 200)
        rows = self.event_rows(send["step_run_id"])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row[0], "open")
        self.assertEqual(row[2], contact_id)
        self.assertEqual(row[4], send["automation_id"])
        self.assertEqual(row[5], send["automation_email_id"])
        self.assertEqual(row[6], send["enrolment_id"])
        self.assertEqual(row[9]["provider"], sink_id)
        self.assertEqual(row[9]["settings_id"], "provider-settings-id")
        self.assertEqual(row[9]["ip"], "203.0.113.10")
        self.assertEqual(row[9]["user_agent"], "ProviderEventTest/1.0")

    def test_non_automation_tracking_still_uses_existing_contact_logs(self):
        email, contact_id = self.create_contact()
        campid = "campaign-%s" % shortuuid.uuid()
        tracking_id = self.create_mailgun_tracking()
        self.db.execute(
            "insert into campaigns (id, cid, data) values (%s, %s, %s)",
            campid,
            self.user_cookie["cid"],
            {
                "name": "Automation event regression %s" % self.test_id,
                "updated_at": datetime.utcnow().isoformat() + "Z",
            },
        )
        self.created_campaign_ids.append(campid)

        result = self.track("open", campid, email, tracking_id)

        self.assertEqual(result.status_code, 200)
        self.assertEqual(
            self.db.single(
                f"""select count(*) from contacts."contact_open_logs_{self.user_cookie['cid']}" where contact_id = %s and campid = %s""",
                contact_id,
                campid,
            ),
            1,
        )
        self.assertEqual(
            self.db.single(
                "select count(*) from automation_email_events where send_step_run_id = %s",
                campid,
            ),
            0,
        )

    def unsubscribe(self, send, email, tracking_id="expired-tracking-id", method="get"):
        path = "/api/track?t=%s&c=%s&u=%s&r=%s" % (
            randomwords.random_word(self.user_cookie["cid"], unsubletters),
            send["step_run_id"], encrypt(email), tracking_id,
        )
        if method == "get":
            landing=self.simulate_get(path)
            self.assertEqual(landing.status_code,200)
            self.assertIn('method="post"',landing.text)
        return self.simulate_post(path,body="List-Unsubscribe=One-Click",
            headers={"Content-Type":"application/x-www-form-urlencoded"})

    def assert_unsubscribed(self, email, expected=True):
        cid = self.user_cookie["cid"]
        self.assertEqual(bool(self.db.single(
            "select unsubscribed from unsublogs where cid = %s and email = %s", cid, email,
        )), expected)
        value = self.db.single(
            f"""select props->'Unsubscribed'->>0 from contacts."contacts_{cid}" where email = %s""",
            email,
        )
        self.assertEqual(value == "true", expected)

    def test_automation_unsubscribe_without_transport_tracking(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        result = self.unsubscribe(send, email)
        self.assertEqual(result.status_code, 200)
        self.assertIn("You have been unsubscribed", result.text)
        self.assert_unsubscribed(email)
        from api.automations import _automation_send_suppression_reason
        self.assertEqual(_automation_send_suppression_reason(self.db, self.user_cookie["cid"], contact_id, email), "unsubscribed")

    def test_automation_unsubscribe_repeat_get_and_one_click_post(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        for method in ["get", "get", "post"]:
            self.assertEqual(self.unsubscribe(send, email, method=method).status_code, 200)
            self.assert_unsubscribed(email)
        self.assertEqual(self.db.single("select count(*) from unsublogs where cid = %s and email = %s", self.user_cookie["cid"], email), 1)

    def test_automation_unsubscribe_mismatched_recipient_rejected(self):
        email, contact_id = self.create_contact()
        other_email, other_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        result = self.unsubscribe(send, other_email)
        self.assertEqual(result.status_code, 400)
        self.assertNotIn("You have been unsubscribed", result.text)
        self.assert_unsubscribed(email, False)
        self.assert_unsubscribed(other_email, False)

    def test_automation_unsubscribe_unsent_step_rejected(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        self.db.execute("update automation_step_runs set data = data || %s where id = %s", {"sent": False}, send["step_run_id"])
        self.assertEqual(self.unsubscribe(send, email).status_code, 400)
        self.assert_unsubscribed(email, False)

    def test_automation_unsubscribe_missing_contact_rejected(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        self.db.execute(f"""delete from contacts."contact_lists_{self.user_cookie['cid']}" where contact_id = %s""", contact_id)
        self.db.execute(f"""delete from contacts."contacts_{self.user_cookie['cid']}" where contact_id = %s""", contact_id)
        result = self.unsubscribe(send, email)
        self.assertEqual(result.status_code, 400)
        self.assertFalse(self.db.single("select unsubscribed from unsublogs where cid = %s and email = %s", self.user_cookie["cid"], email))

    def test_unknown_unsubscribe_never_reports_success(self):
        email, contact_id = self.create_contact()
        tracking_id = self.create_mailgun_tracking()
        result = self.unsubscribe({"step_run_id": shortuuid.uuid()}, email, tracking_id)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("You have been unsubscribed", result.text)
        self.assert_unsubscribed(email, False)

    def test_automation_unsubscribe_rolls_back_if_suppression_log_fails(self):
        from unittest.mock import patch
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        with patch("api.events.get_contact_id", side_effect=RuntimeError("fixture failure")):
            result = self.unsubscribe(send, email)
        self.assertEqual(result.status_code, 500)
        self.assertNotIn("You have been unsubscribed", result.text)
        self.assert_unsubscribed(email, False)

    def test_automation_unsubscribe_renamed_contact_rejected(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        renamed = "renamed-" + email
        self.created_emails.append(renamed)
        self.db.execute(f"""update contacts."contacts_{self.user_cookie['cid']}" set email = %s where contact_id = %s""", renamed, contact_id)
        self.assertEqual(self.unsubscribe(send, email).status_code, 400)
        self.assert_unsubscribed(renamed, False)

    def test_automation_unsubscribe_mismatched_enrolment_identity_rejected(self):
        email, contact_id = self.create_contact()
        other_email, other_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        self.db.execute("update automation_enrolments set contact_id = %s where id = %s", other_id, send["enrolment_id"])
        self.assertNotEqual(self.unsubscribe(send, email).status_code, 200)
        self.assert_unsubscribed(email, False)
        self.assert_unsubscribed(other_email, False)

    def test_missing_tracking_unknown_send_never_confirms_unsubscribe(self):
        email, contact_id = self.create_contact()
        result = self.unsubscribe({"step_run_id": shortuuid.uuid()}, email)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("You have been unsubscribed", result.text)
        self.assert_unsubscribed(email, False)

    def test_legacy_campaign_unsubscribe_still_confirms_persisted_suppression(self):
        email, contact_id = self.create_contact()
        campid = shortuuid.uuid()
        self.created_campaign_ids.append(campid)
        self.db.execute("insert into campaigns (id,cid,data) values (%s,%s,%s)",
                        campid, self.user_cookie["cid"], {"name": "Unsubscribe regression"})
        result = self.unsubscribe({"step_run_id": campid}, email, self.create_mailgun_tracking())
        self.assertEqual(result.status_code, 200)
        self.assertIn("You have been unsubscribed", result.text)
        self.assert_unsubscribed(email)

    def test_transactional_unsubscribe_readback_uses_message_owner(self):
        from api.events import process_track_event
        email, contact_id = self.create_contact()
        tracking = self.create_mailgun_tracking()
        settings = self.db.single("select settingsid from mgtracking where id = %s", tracking)
        confirmed = process_track_event(
            self.db, "unsub", "tx-" + self.user_cookie["cid"], encrypt(email),
            "mailgun", settings, "unsubscribe-regression", shortuuid.uuid(), "127.0.0.1",
            datetime.utcnow(), -1, True, "127.0.0.1", "Fixture/1.0",
        )
        self.assertTrue(confirmed)
        self.assert_unsubscribed(email)
        self.assertTrue(self.db.single(
            "select unsubscribed from unsublogs where cid = %s and email = %s",
            self.user_cookie["cid"], email,
        ))
        from api.automations import _automation_send_suppression_reason
        self.assertEqual(_automation_send_suppression_reason(
            self.db, self.user_cookie["cid"], contact_id, email,
        ), "unsubscribed")

    def velocity_unsubscribe(self, send, email, sink_id, access_key, **updates):
        event = {"t": "unsub", "c": send["step_run_id"], "u": encrypt(email)}
        event.update(updates)
        return self.simulate_post(
            "/api/events/" + sink_id,
            json={"accesskey": access_key, "events": [event], "statevents": []},
        )

    def test_velocity_automation_unsubscribe_callback_persists_suppression(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        sink, key = self.create_sink()
        for _ in range(2):
            self.assertEqual(self.velocity_unsubscribe(send, email, sink, key).status_code, 200)
            self.assert_unsubscribed(email)
        self.assertEqual(self.db.single("select count(*) from unsublogs where cid=%s and email=%s", self.user_cookie["cid"], email), 1)

    def test_velocity_automation_unsubscribe_plain_recipient_callback(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        sink, key = self.create_sink()
        self.assertEqual(self.velocity_unsubscribe(send, email, sink, key, u="", e=email).status_code, 200)
        self.assert_unsubscribed(email)

    def test_velocity_automation_unsubscribe_mismatched_recipient_is_ignored(self):
        email, contact_id = self.create_contact()
        other, other_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        sink, key = self.create_sink()
        self.assertEqual(self.velocity_unsubscribe(send, other, sink, key).status_code, 202)
        self.assert_unsubscribed(email, False)
        self.assert_unsubscribed(other, False)

    def test_velocity_automation_unsubscribe_wrong_account_is_ignored(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        sink, key = self.create_sink()
        self.db.execute("update sinks set cid=%s where id=%s", "unrelated-fixture-account", sink)
        self.assertEqual(self.velocity_unsubscribe(send, email, sink, key).status_code, 403)
        self.assert_unsubscribed(email, False)

    def test_velocity_automation_unsubscribe_wrong_access_key_rejected(self):
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        sink, key = self.create_sink()
        self.assertEqual(self.velocity_unsubscribe(send, email, sink, "invalid-key").status_code, 401)
        self.assert_unsubscribed(email, False)

    def test_velocity_automation_unsubscribe_conflicting_recipient_fields_ignored(self):
        email, contact_id = self.create_contact()
        other, other_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        sink, key = self.create_sink()
        self.assertEqual(self.velocity_unsubscribe(send, email, sink, key, e=other).status_code, 202)
        self.assert_unsubscribed(email, False)
        self.assert_unsubscribed(other, False)

    def test_velocity_automation_unsubscribe_through_public_callback_boundary(self):
        import sys
        from pathlib import Path
        sys.path.insert(0, "/repo/dev")  # Release runner mounts source separately from /test.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dev"))
        from migration_callback_wsgi import callback_only_application
        email, contact_id = self.create_contact()
        send = self.create_automation_send_step_run(contact_id, email)
        sink, key = self.create_sink()
        normal = self.app
        self.app = callback_only_application(normal)
        try:
            result = self.velocity_unsubscribe(send, email, sink, key)
        finally:
            self.app = normal
        self.assertEqual(result.status_code, 200)
        self.assert_unsubscribed(email)

    def transactional_unsubscribe(self, email, msgid, linktrack=True):
        from api.events import write_txn
        tracking = self.create_mailgun_tracking()
        settings = self.db.single("select settingsid from mgtracking where id=%s", tracking)
        write_txn(
            self.db, email, "unsub", "tx-" + self.user_cookie["cid"],
            "contact-sync-regression", msgid, settings, "127.0.0.1",
            "example.com", self.user_cookie["cid"], "mailgun", datetime.utcnow(),
            "", -1, linktrack, "127.0.0.1", "Fixture/1.0",
        )

    def test_transactional_unsubscribe_repeated_event_keeps_contact_and_log_consistent(self):
        email, contact_id = self.create_contact()
        msgid = shortuuid.uuid()
        for _ in range(2):
            self.transactional_unsubscribe(email, msgid)
            self.assert_unsubscribed(email)
        lst = self.db.lists.get(self.created_list_ids[-1])
        self.assertEqual(lst["unsubscribed"], 1)

    def test_transactional_unsubscribe_repairs_historical_log_only_state(self):
        from api.shared.utils import get_contact_id
        email, contact_id = self.create_contact()
        cid = self.user_cookie["cid"]
        msgid = shortuuid.uuid()
        self.db.execute("insert into unsublogs (cid,email,rawhash,unsubscribed,complained,bounced) values (%s,%s,%s,true,false,false)", cid, email, get_contact_id(self.db, cid, email))
        self.db.execute("insert into txnlogs (tag,msgid,email,cmd,ts) values (%s,%s,%s,'unsub',%s)", "contact-sync-regression", msgid, email, datetime.utcnow())
        self.transactional_unsubscribe(email, msgid)
        self.assert_unsubscribed(email)
        self.assertEqual(self.db.lists.get(self.created_list_ids[-1])["unsubscribed"], 1)
        self.assertEqual(self.db.single("select count(*) from txnlogs where tag=%s and msgid=%s and email=%s and cmd='unsub'", "contact-sync-regression", msgid, email), 1)

    def test_transactional_unsubscribe_rollback_preserves_both_original_records(self):
        from unittest.mock import patch
        email, contact_id = self.create_contact()
        msgid = shortuuid.uuid()
        with patch("api.events.get_contact_id", side_effect=RuntimeError("fixture persistence failure")):
            with self.assertRaises(RuntimeError):
                self.transactional_unsubscribe(email, msgid)
        self.assert_unsubscribed(email, False)
        self.assertEqual(self.db.single("select count(*) from txnlogs where msgid=%s", msgid), 0)

    def test_transactional_unsubscribe_is_honoured_without_click_tracking(self):
        email, contact_id = self.create_contact()
        self.transactional_unsubscribe(email, shortuuid.uuid(), linktrack=False)
        self.assert_unsubscribed(email)

    def test_transactional_unsubscribe_matches_active_and_unsubscribed_contact_search(self):
        email, contact_id = self.create_contact()
        listid = self.created_list_ids[-1]
        other, _ = self.create_contact()
        self.user_post("/api/lists/" + listid + "/feed", json={"email": other, "data": {}})
        self.transactional_unsubscribe(email, shortuuid.uuid())

        def part(prop, operator):
            now = datetime.utcnow().isoformat() + "Z"
            return {"id": shortuuid.uuid(), "type": "Info", "tag": "", "test": "",
                    "prop": prop, "operator": operator, "value": "true",
                    "addedtype": "inpast", "addednum": 30, "addedstart": now, "addedend": now}

        active = part("Bounced", "notequals")
        active["addl"] = [part("Unsubscribed", "notequals"), part("Complained", "notequals")]
        for condition, expected in [(active, [other]), (part("Unsubscribed", "equals"), [email])]:
            payload = {"parts": [condition], "operator": "and", "subset": False,
                       "subsettype": "percent", "subsetpct": 10, "subsetnum": 2000,
                       "sort": {"id": "Email", "desc": False}, "before": None, "after": None}
            result = self.user_post("/api/lists/" + listid + "/find", json=payload)
            if "result" not in result:
                result = self.user_get("/api/listfind/" + result["id"])
            self.assertEqual([row["Email"] for row in result["result"]["rows"]], expected)
            self.assertEqual(result["result"]["count"], len(expected))

    def test_automation_unsubscribe_exits_enrolment_and_keeps_send_history(self):
        email,contact_id=self.create_contact()
        send=self.create_automation_send_step_run(contact_id,email)
        self.db.execute("update automation_enrolments set data=data || %s where id=%s",
            {"status":"waiting","wake_at":"2099-01-01T00:00:00Z","current_node_id":"wait"},send["enrolment_id"])
        result=self.unsubscribe(send,email)
        self.assertEqual(result.status_code,200)
        self.assert_unsubscribed(email)
        data=self.db.single("select data from automation_enrolments where id=%s",send["enrolment_id"])
        self.assertEqual(data["status"],"exited")
        self.assertEqual(data["exit_metadata"]["source"],"unsubscribe")
        self.assertIsNone(data["wake_at"])
        self.assertTrue(self.db.single("select (data->>'sent')::bool from automation_step_runs where id=%s",send["step_run_id"]))

    def test_transactional_unsubscribe_exits_owned_automation(self):
        email,contact_id=self.create_contact()
        send=self.create_automation_send_step_run(contact_id,email)
        self.transactional_unsubscribe(email,"exit-fixture-message")
        self.assert_unsubscribed(email)
        data=self.db.single("select data from automation_enrolments where id=%s",send["enrolment_id"])
        self.assertEqual(data["status"],"exited")
        self.assertEqual(data["exit_metadata"]["source"],"unsubscribe")

    def aggregate_doc(self, step, event_type='send', count=1, identity=100):
        return {'format':1,'batch_id':format(identity,'032x'),'accesskey':self.aggregate_key,
            'events':[],'statevents':[{'j':format(identity+1000,'032x'),'t':event_type,
            'c':step['step_run_id'],'s':'fixture-policy','i':'8.8.8.8',
            'd':'example.invalid','n':count}]}

    def test_velocity_automation_transport_aggregates_keep_owner_count_once_and_never_guess_recipient(self):
        email,contact_id=self.create_contact()
        step=self.create_automation_send_step_run(contact_id,email)
        self.aggregate_sink,self.aggregate_key=self.create_sink()
        before=self.db.single(f'select props from contacts."contacts_{self.user_cookie["cid"]}" where contact_id=%s',contact_id)
        for index,(kind,column) in enumerate([('send','send'),('defer','defercnt'),('err','err'),('soft','soft'),('hard','hard')],1):
            with self.subTest(kind=kind):
                doc=self.aggregate_doc(step,kind,index,index+100)
                for _ in range(2):
                    result=self.simulate_post('/api/events/'+self.aggregate_sink,json=doc)
                    self.assertEqual(result.status_code,200)
                    self.assertEqual(result.json['status'],'applied')
                self.assertEqual(self.db.single('select sum('+column+') from hourstats where campid=%s',step['step_run_id']),index)
        self.assertEqual(before,self.db.single(f'select props from contacts."contacts_{self.user_cookie["cid"]}" where contact_id=%s',contact_id))
        self.assertIsNone(self.db.single('select true from unsublogs where cid=%s and email=%s',self.user_cookie['cid'],email))
        self.assertEqual(self.db.single("select data->>'status' from automation_enrolments where id=%s",step['enrolment_id']),'ready')

    def test_velocity_automation_aggregate_owner_has_priority_over_colliding_campaign(self):
        email,contact_id=self.create_contact()
        step=self.create_automation_send_step_run(contact_id,email)
        self.aggregate_sink,self.aggregate_key=self.create_sink()
        self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',
            step['step_run_id'],'unrelated-owner',{'name':'Unrelated ID collision','send':0,'delivered':0,'hard':0,'soft':0})
        self.created_campaign_ids.append(step['step_run_id'])
        result=self.simulate_post('/api/events/'+self.aggregate_sink,json=self.aggregate_doc(step,count=2))
        self.assertEqual(result.status_code,200)
        self.assertEqual(self.db.single('select distinct campcid from hourstats where campid=%s',step['step_run_id']),self.user_cookie['cid'])
        self.assertEqual(self.db.single("select data->>'send' from campaigns where id=%s",step['step_run_id']),'0')

    def test_velocity_automation_aggregate_non_send_node_is_held(self):
        email,contact_id=self.create_contact()
        step=self.create_automation_send_step_run(contact_id,email)
        self.aggregate_sink,self.aggregate_key=self.create_sink()
        self.db.execute("update automation_step_runs set node_type='wait' where id=%s",step['step_run_id'])
        self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',step['step_run_id'],self.user_cookie['cid'],{'name':'Non-send collision','send':0,'delivered':0,'hard':0,'soft':0})
        self.created_campaign_ids.append(step['step_run_id'])
        result=self.simulate_post('/api/events/'+self.aggregate_sink,json=self.aggregate_doc(step))
        self.assertEqual(result.status_code,202)
        self.assertEqual(result.json['status'],'held')
        self.assertEqual(self.db.single('select count(*) from hourstats where campid=%s',step['step_run_id']),0)

    def test_velocity_automation_aggregate_foreign_owner_is_rejected_without_receipt(self):
        email,contact_id=self.create_contact()
        step=self.create_automation_send_step_run(contact_id,email)
        self.aggregate_sink,self.aggregate_key=self.create_sink()
        self.db.execute('update automation_step_runs set cid=%s where id=%s','unrelated-owner',step['step_run_id'])
        result=self.simulate_post('/api/events/'+self.aggregate_sink,json=self.aggregate_doc(step))
        self.assertEqual(result.status_code,403)
        self.assertEqual(self.db.single('select count(*) from native_feedback_batches where sink_id=%s',self.aggregate_sink),0)
        self.assertEqual(self.db.single('select count(*) from hourstats where campid=%s',step['step_run_id']),0)

    def test_velocity_identified_automation_hard_bounce_still_suppresses_exact_contact(self):
        email,contact_id=self.create_contact()
        step=self.create_automation_send_step_run(contact_id,email)
        self.aggregate_sink,self.aggregate_key=self.create_sink()
        doc=self.aggregate_doc(step,event_type='hard')
        doc['events']=doc.pop('statevents');doc['statevents']=[]
        doc['events'][0]['e']=email
        result=self.simulate_post('/api/events/'+self.aggregate_sink,json=doc)
        self.assertEqual(result.status_code,200)
        props=self.db.single(f'select props from contacts."contacts_{self.user_cookie["cid"]}" where contact_id=%s',contact_id)
        self.assertEqual(props['Bounced'],['true'])
        self.assertTrue(self.db.single('select bounced from unsublogs where cid=%s and email=%s',self.user_cookie['cid'],email))


    def test_velocity_parent_sink_counts_child_automation_without_changing_ownership(self):
        email,contact_id=self.create_contact()
        step=self.create_automation_send_step_run(contact_id,email)
        self.aggregate_sink,self.aggregate_key=self.create_sink()
        parent=self.db.single('select cid from companies where id=%s',self.user_cookie['cid'])
        self.assertTrue(parent)
        self.db.execute('update sinks set cid=%s where id=%s',parent,self.aggregate_sink)
        result=self.simulate_post('/api/events/'+self.aggregate_sink,json=self.aggregate_doc(step,count=2))
        self.assertEqual(result.status_code,200)
        self.assertEqual(self.db.row('select cid,campcid,send from hourstats where campid=%s',step['step_run_id']),(parent,self.user_cookie['cid'],2))
