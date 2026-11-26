"""Regression coverage for import-time contact index upgrades."""
import unittest
from unittest.mock import MagicMock, patch

from api.shared import contacts


class ContactHashlimitTest(unittest.TestCase):
    def test_upgrade_builds_all_indexes_at_the_persisted_limit(self):
        for previous in (None, 2):
            with self.subTest(previous=previous):
                db = MagicMock()
                db.single.side_effect = [1000, previous]
                with patch.object(contacts, "HASHLIMIT_CAP", 128):
                    contacts.recalculate_hashlimit(db, "fixture")
                sql = "\n".join(call.args[0] for call in db.execute.call_args_list)
                self.assertEqual(7, sql.count("create index "))
                self.assertEqual(7, sql.count("mod(contact_id, 128)"))
                self.assertEqual(7, sql.count("cluster contacts."))
                writes = [call for call in db.execute.call_args_list
                          if "contacts.contacts_hashlimit" in call.args[0]]
                self.assertEqual(1, len(writes))
                self.assertIn(128, writes[0].args)

    def test_existing_limit_is_not_downgraded_or_reindexed(self):
        for previous in (128, 256):
            with self.subTest(previous=previous):
                db = MagicMock()
                db.single.side_effect = [1000, previous]
                with patch.object(contacts, "HASHLIMIT_CAP", 128):
                    contacts.recalculate_hashlimit(db, "fixture")
                self.assertEqual(1, db.execute.call_count)  # Advisory lock only.

    def test_single_bucket_needs_no_hash_indexes(self):
        db = MagicMock()
        db.single.side_effect = [1000, None]
        with patch.object(contacts, "HASHLIMIT_CAP", 1):
            contacts.recalculate_hashlimit(db, "fixture")
        sql = "\n".join(call.args[0] for call in db.execute.call_args_list)
        self.assertNotIn("create index ", sql)


if __name__ == "__main__":
    unittest.main()
