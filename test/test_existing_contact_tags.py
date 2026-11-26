"""Existing-contact tag safety; isolated mocked DB, no provider access."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import falcon
from api.contact_tags import ExistingContactTags

class ExistingContactTagsTest(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.db.get_cid.return_value = "owner"
        self.db.conn.autocommit = True
        self.db.row.return_value = (123,)
        self.req = SimpleNamespace(context={"admin": False, "api": True, "db": self.db,
            "doc": {"contact_id": 123, "tags": ["completed_semh_scorecard"]}})
        self.lock = patch("api.contact_tags.contacts.lock_exit_rule_changes").start()
        self.update = patch("api.contact_tags.contacts.update_tags").start()
        self.webhooks = patch("api.contact_tags.send_webhooks").start()
        self.feed = patch("api.contact_tags.contacts.feed").start()
        self.props = patch("api.contact_tags.contacts.overwrite_props").start()
        self.addCleanup(patch.stopall)
    def call(self):
        response = falcon.Response()
        ExistingContactTags().on_post(self.req, response, " Synthetic@Example.test ")
        return response
    def tearDown(self):
        self.feed.assert_not_called()
        self.props.assert_not_called()
    def test_delta_locks_existing_identity_and_changes_only_tags(self):
        self.req.context["doc"]["removetags"] = ["old_tag"]
        response = self.call()
        self.db.transaction.assert_called_once()
        self.lock.assert_called_once_with(self.db, "owner")
        self.assertIn('for update', self.db.row.call_args.args[0])
        self.assertIn('contacts_owner', self.db.row.call_args.args[0])
        self.assertEqual(("synthetic@example.test",), self.db.row.call_args.args[1:])
        self.update.assert_called_once_with(self.db, "owner", ["synthetic@example.test"],
            ["completed_semh_scorecard", "-old_tag"], [], email_contact_ids=[("synthetic@example.test",123)])
        self.assertEqual({"contact_id":123,"updated":True}, self.req.context["result"])
        self.assertEqual("no-store",response.get_header("Cache-Control"))
        self.webhooks.assert_not_called()
    def test_missing_or_replaced_contact_never_writes(self):
        for row, error in ((None,falcon.HTTPNotFound), ((124,),falcon.HTTPConflict)):
            with self.subTest(row=row):
                self.db.row.return_value=row
                with self.assertRaises(error): self.call()
                self.update.assert_not_called()
                self.db.execute.assert_not_called()
                self.webhooks.assert_not_called()
    def test_admin_impersonation_rejected_before_db_access(self):
        self.req.context["admin"]=True
        with self.assertRaises(falcon.HTTPUnauthorized): self.call()
        self.db.row.assert_not_called()
        self.update.assert_not_called()
    def test_rejects_import_consent_profile_and_invalid_delta_fields(self):
        invalid=[None,{}, {"contact_id":0,"tags":["tag"]}, {"contact_id":True,"tags":["tag"]},
            {"contact_id":123}, {"contact_id":123,"tags":["-remove"]},
            {"contact_id":123,"tags":["a"],"removetags":["a"]},
            {"contact_id":123,"tags":["a"]*26}]
        for field in ("email","resubscribe","data","properties","lists"):
            invalid.append({"contact_id":123,"tags":["tag"],field:True})
        for doc in invalid:
            with self.subTest(doc=doc):
                self.req.context["doc"]=doc
                with self.assertRaises(falcon.HTTPBadRequest): self.call()
        self.db.row.assert_not_called()
        self.update.assert_not_called()
    def test_existing_transaction_is_not_reset(self):
        self.db.conn.autocommit=False
        self.call()
        self.db.transaction.assert_not_called()
    def test_tag_failure_rolls_back_and_does_not_report_success(self):
        self.update.side_effect=RuntimeError("fixture")
        with self.assertRaises(RuntimeError): self.call()
        self.assertNotIn("result",self.req.context)
        self.assertIs(RuntimeError,self.db.transaction.return_value.__exit__.call_args.args[0])
        self.webhooks.assert_not_called()

@unittest.skipUnless(os.environ.get("EXISTING_TAG_PG_FIXTURE") == "1", "Explicit disposable PostgreSQL fixture only")
class ExistingContactTagsPostgresTest(unittest.TestCase):
    def test_real_row_lock_blocks_deletion_and_preserves_profile_and_consent(self):
        import psycopg2
        from psycopg2.extras import Json
        from contextlib import contextmanager
        conn = psycopg2.connect(host="/var/run/postgresql", user="postgres", dbname="postgres")
        conn.autocommit = True
        other = psycopg2.connect(host="/var/run/postgresql", user="postgres", dbname="postgres")
        other.autocommit = True
        class FixtureDB:
            def __init__(self): self.conn = conn
            def get_cid(self): return "tag_safety_fixture"
            def execute(self, sql, *params):
                with conn.cursor() as cur:
                    cur.execute(sql, params)
                    return cur.fetchall() if cur.description else []
            def row(self, sql, *params):
                rows = self.execute(sql, *params)
                return rows[0] if rows else None
            @contextmanager
            def transaction(self):
                conn.autocommit = False
                try:
                    yield
                    conn.commit()
                except BaseException:
                    conn.rollback()
                    raise
                finally: conn.autocommit = True
        db = FixtureDB()
        try:
            db.execute('create schema contacts')
            db.execute('create table contacts.contacts_tag_safety_fixture (contact_id integer primary key, email text unique, tags jsonb, properties jsonb, lists jsonb)')
            db.execute('create table alltags (cid text,tag text,added timestamptz,count integer,unique(cid,tag))')
            props = {"Unsubscribed":"true","School":"Synthetic School"}
            db.execute('insert into contacts.contacts_tag_safety_fixture values (%s,%s,%s,%s,%s)',123,"synthetic@example.test",Json(["existing"]),Json(props),Json(["original"]))
            def apply_delta(db, cid, emails, tags, messages, email_contact_ids):
                # The endpoint must already hold a row lock before invoking the existing tag helper.
                with other.cursor() as cur:
                    cur.execute("set lock_timeout='100ms'")
                    with self.assertRaises(psycopg2.errors.LockNotAvailable):
                        cur.execute('delete from contacts.contacts_tag_safety_fixture where contact_id=123')
                self.assertEqual([("synthetic@example.test",123)],email_contact_ids)
                db.execute('update contacts.contacts_tag_safety_fixture set tags=%s where contact_id=%s',Json(["existing","completed_semh_scorecard"]),123)
            req=SimpleNamespace(context={"admin":False,"api":True,"db":db,"doc":{"contact_id":123,"tags":["completed_semh_scorecard"]}})
            with patch("api.contact_tags.contacts.update_tags",side_effect=apply_delta), patch("api.contact_tags.send_webhooks") as webhooks:
                ExistingContactTags().on_post(req,falcon.Response(),"synthetic@example.test")
                row=db.row('select contact_id,tags,properties,lists from contacts.contacts_tag_safety_fixture')
                self.assertEqual((123,["existing","completed_semh_scorecard"],props,["original"]),row)
                webhooks.assert_not_called()
                db.execute('delete from contacts.contacts_tag_safety_fixture')
                with self.assertRaises(falcon.HTTPNotFound): ExistingContactTags().on_post(req,falcon.Response(),"synthetic@example.test")
                self.assertEqual((0,),db.row('select count(*) from contacts.contacts_tag_safety_fixture'))
                db.execute('insert into contacts.contacts_tag_safety_fixture values (124,%s,%s,%s,%s)',"synthetic@example.test",Json([]),Json(props),Json(["original"]))
                with self.assertRaises(falcon.HTTPConflict): ExistingContactTags().on_post(req,falcon.Response(),"synthetic@example.test")
                self.assertEqual((124,[],props),db.row('select contact_id,tags,properties from contacts.contacts_tag_safety_fixture'))
        finally:
            other.close()
            conn.close()

if __name__ == "__main__": unittest.main()
