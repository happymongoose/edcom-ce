import inspect
import unittest
from api.shared.send import choose_backend

class TestLegacyBackendRouting(unittest.TestCase):
    def legacy_call(self, route, **overrides):
        values = dict(domaingroups={}, policies={}, sinks={}, mailgun={}, ses={},
                      sparkpost={}, easylink={}, smtprelays={})
        values.update(overrides)
        # Preserve the existing funnel caller's ten-argument API.
        return choose_backend(route, "owned@example.test",
                              *(values[k] for k in (
                                  "domaingroups", "policies", "sinks", "mailgun",
                                  "ses", "sparkpost", "easylink", "smtprelays")))

    def route(self, policy):
        return {"published": {"rules": [
            {"domaingroup": "", "splits": [{"policy": policy, "pct": 100}]}]}}

    def test_existing_funnel_call_selects_native_policy(self):
        sink = {"id": "native"}
        policy = {"published": {"domains": "*",
                                "sinks": [{"sink": "native", "pct": 100}]}}
        self.assertEqual(
            self.legacy_call(self.route("policy"),
                             policies={"policy": policy}, sinks={"native": sink}),
            (sink, "policy"))

    def test_existing_funnel_call_preserves_all_provider_types(self):
        for collection, selected in (
                ("mailgun", "mailgun"), ("ses", "ses"),
                ("sparkpost", "sparkpost"), ("easylink", "easylink"),
                ("smtprelays", "smtprelay")):
            with self.subTest(collection=collection):
                backend = {"id": "provider"}
                self.assertEqual(
                    self.legacy_call(self.route("provider"),
                                     **{collection: {"provider": backend}}),
                    (backend, selected))

    def test_missing_or_drop_policy_does_not_select_a_backend(self):
        self.assertEqual(self.legacy_call(self.route("missing")), (None, None))
        self.assertEqual(self.legacy_call(self.route("")), (None, None))

    def test_explicit_debug_backend_still_supported_by_newer_callers(self):
        backend = {"id": "debug"}
        self.assertEqual(
            choose_backend(self.route("debug"), "owned@example.test",
                           {}, {}, {}, {}, {}, {}, {}, {}, {"debug": backend}),
            (backend, "debug_log"))

    def test_legacy_positional_contract_binds_without_debug_backend(self):
        inspect.signature(choose_backend).bind(
            self.route("native"), "owned@example.test",
            {}, {}, {}, {}, {}, {}, {}, {})


class TestLegacyFunnelDispatch(unittest.TestCase):
    def dispatch(self, suppressed=False, transport_failure=False):
        import base64
        from datetime import datetime
        from unittest.mock import MagicMock, patch
        from io import BytesIO
        from api import funnels, funnel_participation
        from api.shared.utils import MPDictReader
        db = MagicMock()
        db.__enter__.return_value = db
        db.conn.autocommit = False
        cid = "owned-customer"
        recipient = "owned@example.test"
        message = {
            "id": "message", "cid": cid, "funnel": "funnel",
            "who": "all", "supplists": [], "suppsegs": [], "supptags": [],
            "subject": "Legacy sequence subject", "openaddtags": [],
            "clickaddtags": [], "sendaddtags": [],
        }
        entry = {"id": "message", "whentype": "mins", "whennum": 0,
                 "fromname": "Sender", "fromemail": "sender@example.test",
                 "returnpath": "bounce@example.test", "replyto": ""}
        db.messages.get.return_value = message
        db.funnels.get.return_value = {
            "id": "funnel", "cid": cid, "active": True, "messages": [entry],
            "route": "route", "type": "tags", "tags": ["owned-entry"], "exittags": [],
        }
        db.companies.get.return_value = {
            "id": cid, "cid": "owner", "routes": ["route"], "frontend": "front",
        }
        db.routes.get.return_value = {
            "id": "route", "cid": "owner", "published": {"rules": [
                {"domaingroup": "", "splits": [{"policy": "policy", "pct": 100}]}]},
        }
        for name in ("domaingroups", "mailgun", "ses", "sparkpost",
                     "easylink", "smtprelays"):
            getattr(db, name).find.return_value = []
        db.policies.find.return_value = [{
            "id": "policy", "published": {
                "domains": "*", "sinks": [{"sink": "native", "pct": 100}]}},
        ]
        db.sinks.find.return_value = [{
            "id": "native", "cid": "owner", "url": "http://native.invalid",
            "accesskey": "fixture-only", "failed_update": False,
        }]
        # Mirror the current membership and durable batch binding queries; keep
        # the real eligibility and dispatch helpers in this caller-contract test.
        def row_result(sql, *params):
            if 'select contact_id,props from contacts.' in sql:
                return (42, {'Unsubscribed': ['true']} if suppressed else {})
            if 'select f.id,f.data,m.data from messages' in sql:
                return ('funnel', db.funnels.get.return_value, message)
            if 'select q.id,q.run_id from funnelqueue' in sql:
                return (123, None)
            return None
        db.row.side_effect = row_result
        state = {"sent": False}
        def execute(sql, *params):
            if sql.lstrip().startswith("select id, email from funnelqueue"):
                return [] if state["sent"] else [(123, recipient)]
            if "update funnelqueue set sent=true" in sql:
                state["sent"] = True
            return []
        db.execute.side_effect = execute
        row = {"Email": (recipient,), "First Name": ("Owned",)}
        if suppressed:
            row["Unsubscribed"] = ("true",)
        response = MagicMock()
        if transport_failure:
            response.raise_for_status.side_effect = RuntimeError("fixture transport failed")
        with patch.object(funnels, "open_db", return_value=db), \
             patch.object(funnel_participation, "open_db", return_value=db), \
             patch.object(funnels, "take_lock", return_value=True), \
             patch.object(funnels, "get_segment_rows", return_value=[row]), \
             patch.object(funnels, "supp_rows", return_value=[]), \
             patch.object(funnels, "generate_html",
                          return_value=("<p>Hello {{First Name}}</p>", [])), \
             patch.object(funnels.requests, "post", return_value=response) as post:
            args = (cid, 0, "message", "example.test", 1, [],
                    datetime.utcnow().isoformat(), 100)
            funnels.send_message.run(*args)
            first_calls = post.call_count
            if not transport_failure:
                funnels.send_message.run(*args)
                self.assertEqual(post.call_count, first_calls,
                                 "An already completed queue row must not be resubmitted")
            if suppressed:
                self.assertEqual(first_calls, 0)
            else:
                self.assertEqual(first_calls, 1)
                call = post.call_args
                self.assertTrue(call.args[0].endswith("/send-lists"))
                payload = call.kwargs["json"]
                self.assertEqual(payload["id"], "message")
                self.assertEqual(payload["settingsid"], "policy")
                self.assertEqual(payload["subject"], message["subject"])
                self.assertEqual(payload["returnpath"], entry["returnpath"])
                audience = list(MPDictReader(BytesIO(base64.b64decode(payload["listdata"]))))
                self.assertEqual(audience, [{"Email": recipient, "First Name": "Owned"}])
        self.assertEqual(state["sent"], not transport_failure)

    def test_existing_funnel_uses_real_route_selection_and_audience_encoder(self):
        self.dispatch()

    def test_suppressed_recipient_is_not_submitted(self):
        self.dispatch(suppressed=True)

    def test_transport_failure_does_not_complete_the_queue_row(self):
        self.dispatch(transport_failure=True)
