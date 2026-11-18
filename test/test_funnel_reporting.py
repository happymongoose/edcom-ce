"""Aggregate reporting contract and PostgreSQL temporary-table acceptance."""
import os, unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
import falcon
from api.automation_reporting import AutomationReplies, Automations, identifiers, period, REPLY_SQL

class ReplyReportingTest(unittest.TestCase):
    def request(self, db, params=None, admin=False):
        return SimpleNamespace(context={"admin":admin,"api":True,"db":db},get_param=lambda k:(params or {}).get(k))
    def test_ids_preserve_case_deduplicate_and_reject_urls(self):
        self.assertEqual(["SeqOne","SeqTwo"],identifiers("SeqOne,\nSeqTwo SeqOne"))
        for v in ("", "https://edcom.test/id", ",".join("s"+str(n) for n in range(26))):
            with self.assertRaises(falcon.HTTPBadRequest):identifiers(v)
    def test_dates_require_timezone_and_bounded_ordered_range(self):
        start,end=period("2026-11-12T00:00:00+00:00","2026-11-19T00:00:00+00:00")
        self.assertEqual(7,(end-start).days)
        for v in (("2026-11-12","2026-11-19"),("2026-11-19T00:00:00Z","2026-11-12T00:00:00Z"),("2026-02-30T00:00:00Z","2026-11-19T00:00:00Z")):
            with self.assertRaises(falcon.HTTPBadRequest):period(*v)
    def test_admin_impersonation_is_rejected_before_database_read(self):
        db=MagicMock()
        with self.assertRaises(falcon.HTTPUnauthorized):
            Automations().on_get(self.request(db,admin=True),falcon.Response())
        db.execute.assert_not_called()
    def test_missing_or_cross_customer_id_fails_closed(self):
        db=MagicMock();db.get_cid.return_value="owner";db.execute.return_value=[("SeqOne","Scorecard follow-up")]
        params={"automation_ids":"SeqOne,Foreign","start":"2026-11-12T00:00:00Z","end":"2026-11-19T00:00:00Z"}
        with self.assertRaises(falcon.HTTPNotFound):
            AutomationReplies().on_get(self.request(db,params),falcon.Response())
        db.row.assert_not_called()
        self.assertEqual(("owner",["SeqOne","Foreign"]),db.execute.call_args.args[1:])
    def test_api_key_get_returns_only_names_and_counts(self):
        db=MagicMock();db.get_cid.return_value="owner";db.execute.return_value=[("SeqOne","Scorecard follow-up")];db.row.return_value=(2,5)
        params={"automation_ids":"SeqOne","start":"2026-11-12T00:00:00Z","end":"2026-11-19T00:00:00Z"}
        req=self.request(db,params);response=falcon.Response()
        AutomationReplies().on_get(req,response)
        result=req.context["result"]
        self.assertEqual(2,result["replying_contacts"]);self.assertEqual(5,result["reply_messages"])
        self.assertEqual({"complete","start","end","automations","replying_contacts","reply_messages"},set(result))
        self.assertEqual("no-store",response.get_header("Cache-Control"))
        self.assertEqual(REPLY_SQL,db.row.call_args.args[0])
        self.assertEqual("owner",db.row.call_args.args[1])
    @unittest.skipUnless(os.environ.get("FUNNEL_REPORTING_PG_FIXTURE")=="1","Explicit local PostgreSQL temporary-table fixture only")
    def test_postgres_deduplication_receipt_boundaries_tenant_and_automation_scope(self):
        import psycopg2.extensions
        from api.shared.db import DB
        conn=psycopg2.extensions.parse_dsn(os.environ["postgres_conn"])
        self.assertEqual("database",conn.get("host"))
        db=DB()
        try:
            db.execute("create temp table automation_replies (id text,cid text,route_id text,received_at timestamptz,data jsonb)")
            db.execute("create temp table automation_reply_routes (id text,cid text,automation_id text,contact_id integer,data jsonb)")
            routes=[("r1","A","SeqOne",1,{}),("r2","A","SeqTwo",1,{}),("r3","A","SeqTwo",2,{}),("r4","A","Other",3,{}),("r1","B","SeqOne",9,{}),("broadcast","A","SeqOne",10,{"message_kind":"broadcast"})]
            for row in routes:db.execute("insert into pg_temp.automation_reply_routes values (%s,%s,%s,%s,%s)",*row)
            rows=[("1","A","r1","2026-11-12T00:00:00Z",{"qualifying":True}),("2","A","r1","2026-11-13T00:00:00Z",{"qualifying":True}),
                ("3","A","r2","2026-11-14T00:00:00Z",{"qualifying":True}),("4","A","r3","2026-11-15T00:00:00Z",{"qualifying":True}),
                ("5","A","r3","2026-11-19T00:00:00Z",{"qualifying":True}),("6","A","r3","2026-11-11T23:59:59Z",{"qualifying":True}),
                ("7","A","r4","2026-11-15T00:00:00Z",{"qualifying":True}),("8","B","r1","2026-11-15T00:00:00Z",{"qualifying":True}),
                ("9","A","r3","2026-11-15T00:00:00Z",{"qualifying":False}),("10","A","broadcast","2026-11-15T00:00:00Z",{"qualifying":True})]
            for row in rows:db.execute("insert into pg_temp.automation_replies values (%s,%s,%s,%s,%s)",*row)
            start,end=period("2026-11-12T00:00:00Z","2026-11-19T00:00:00Z")
            self.assertEqual((2,4),db.row(REPLY_SQL,"A",["SeqOne","SeqTwo"],start,end))
            self.assertEqual((0,0),db.row(REPLY_SQL,"A",["Missing"],start,end))
        finally:
            db.execute("drop table if exists pg_temp.automation_replies")
            db.execute("drop table if exists pg_temp.automation_reply_routes")
            db.close()

if __name__=="__main__":unittest.main()
