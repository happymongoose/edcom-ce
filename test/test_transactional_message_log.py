"""Message grouping preserves history, ownership and exact pagination totals."""
from datetime import datetime, timedelta
import shortuuid
import test_base
from api.transactional_log import query_messages, export_messages, status_label


class TransactionalMessageLogTests(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.cid = self.db.companies.add({'name': 'message grouping fixture'})
        self.foreign = self.db.companies.add({'name': 'foreign grouping fixture'})
        self.at = datetime(2026, 11, 17, 12)
        self.ids = []

    def tearDown(self):
        self.db.execute('delete from txnsends where id=any(%s)', self.ids)
        self.db.execute('delete from companies where id=any(%s)', [self.cid, self.foreign])
        super().tearDown()

    def event(self, msgid, event, minutes=0, recipient='owned@example.test', cid=None, **extra):
        ident = shortuuid.uuid(); self.ids.append(ident)
        self.db.execute('insert into txnsends(id,cid,ts,msgid,data) values(%s,%s,%s,%s,%s)',
            ident, cid or self.cid, self.at+timedelta(minutes=minutes), msgid,
            {'event': event, 'to': recipient, 'subject': 'Owned resource', 'fromemail': 'sender@example.test', **extra})
        return ident

    def test_one_message_combines_delivery_and_engagement_without_rewriting_events(self):
        msgid = shortuuid.uuid()
        self.event(msgid, 'Injection', status='Queued', tag='access')
        self.event(msgid, 'Delivery', minutes=1, click=True)
        result = query_messages(self.db, self.cid)
        self.assertEqual(result['total'], 1)
        row = result['records'][0]
        self.assertEqual(row['summary_status'], 'Clicked')
        self.assertTrue(row['display_open'])
        self.assertFalse(row['open'])
        self.assertEqual(row['ts'], self.at.isoformat()+'Z')
        self.assertEqual(row['event_count'], 2)
        self.assertEqual([event['event'] for event in row['history']], ['Injection', 'Delivery'])
        self.assertEqual(row['tag'], 'access')
        self.assertEqual(self.db.single('select count(*) from txnsends where cid=%s', self.cid), 2)

    def test_repeated_emails_recipient_collisions_and_foreign_owners_stay_separate(self):
        shared = shortuuid.uuid()
        self.event(shared, 'Injection')
        self.event(shared, 'Delivery', recipient='different@example.test', minutes=1)
        self.event(shared, 'Hard Bounce', cid=self.foreign, minutes=2)
        self.event(shortuuid.uuid(), 'Injection', minutes=3)
        result = query_messages(self.db, self.cid)
        self.assertEqual(result['total'], 3)
        self.assertFalse(any(row['summary_status']=='Bounced' for row in result['records']))
        self.assertEqual(len({row['id'] for row in result['records']}), 3)

    def test_formatted_addresses_merge_and_legacy_rows_without_ids_do_not(self):
        msgid = shortuuid.uuid()
        self.event(msgid, 'Injection', recipient='Person <OWNED@example.test>')
        self.event(msgid, 'Delivery', minutes=1)
        self.event(None, 'Injection', status='Sent')
        self.event(None, 'Injection', status='Sent')
        result = query_messages(self.db, self.cid)
        self.assertEqual(result['total'], 3)
        self.assertEqual(sorted(row['event_count'] for row in result['records']), [1,1,2])

    def test_filters_and_pagination_count_messages_and_use_submission_date(self):
        first, second = shortuuid.uuid(), shortuuid.uuid()
        self.event(first, 'Injection')
        self.event(first, 'Delivery', minutes=120)
        self.event(second, 'Injection', minutes=10)
        self.event(second, 'Delivery', minutes=11)
        page1 = query_messages(self.db, self.cid, page_size=1)
        page2 = query_messages(self.db, self.cid, page_size=1, page=2)
        self.assertEqual(page1['total'], 2)
        self.assertNotEqual(page1['records'][0]['id'], page2['records'][0]['id'])
        filtered = query_messages(self.db, self.cid, start=self.at+timedelta(minutes=5))
        self.assertEqual(filtered['total'], 1)
        self.assertEqual(filtered['records'][0]['message_id'], second)
        self.assertEqual(query_messages(self.db, self.cid, search='sender@example.test')['total'], 2)
        self.assertEqual(query_messages(self.db, self.cid, search='missing')['total'], 0)
        self.assertEqual(len(list(export_messages(self.db, self.cid, self.at+timedelta(days=1)))), 2)

    def test_delivery_replaces_old_error_and_internal_payload_is_never_returned(self):
        msgid = shortuuid.uuid()
        self.event(msgid, 'Error', error='old failure', variables={'password': 'private-fixture-value'})
        self.event(msgid, 'Delivery', minutes=1)
        row = query_messages(self.db, self.cid)['records'][0]
        self.assertEqual(row['summary_status'], 'Delivered')
        self.assertNotIn('error', row)
        self.assertNotIn('variables', row)
        import json
        self.assertNotIn('private-fixture-value', json.dumps(row))

    def test_history_is_bounded_without_changing_message_count(self):
        from unittest.mock import patch
        msgid = shortuuid.uuid()
        for minute in range(5): self.event(msgid, 'Injection', minutes=minute)
        with patch('api.transactional_log.HISTORY_LIMIT', 2):
            result = query_messages(self.db, self.cid)
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['records'][0]['event_count'], 5)
        self.assertEqual(len(result['records'][0]['history']), 2)
        self.assertTrue(result['records'][0]['history_truncated'])

    def test_terminal_failure_is_not_hidden_by_clicks(self):
        self.assertEqual(status_label({'event': 'Hard Bounce', 'click': True}), 'Bounced')
        self.assertEqual(status_label({'event': 'Injection', 'delivery': {'state': 'deferred'}, 'click': True}), 'Deferred')

    def test_actual_csv_export_has_one_row_and_uses_the_same_current_status(self):
        import csv, io, os, zipfile
        from unittest.mock import patch
        from api.transactional import export_transactional_log
        msgid = shortuuid.uuid()
        self.event(msgid, 'Injection', status='Queued')
        self.event(msgid, 'Delivery', minutes=1, click=True)
        self.db.set_cid(self.cid)
        exportid = self.db.exports.add({'name': 'grouped export fixture'})
        self.db.set_cid(None)
        captured = []
        try:
            with patch('api.transactional.s3_write_stream', side_effect=lambda bucket, key, stream: captured.append(stream.read())):
                export_transactional_log(self.cid, exportid, 'isolated-grouped-export.zip')
            self.assertEqual(len(captured), 1)
            with zipfile.ZipFile(io.BytesIO(captured[0])) as archive:
                rows = list(csv.DictReader(io.StringIO(archive.read('transactional-log.csv').decode())))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['Status'], 'Clicked')
            self.assertEqual(rows[0]['Opened'], 'true')
            self.assertEqual(rows[0]['Clicked'], 'true')
            self.assertEqual(self.db.exports.get(exportid)['count'], 1)
        finally:
            self.db.execute('delete from exports where id=%s', exportid)
            for path in ('/tmp/transactional-log-'+exportid+'.csv', '/tmp/'+exportid+'.zip'):
                if os.path.exists(path): os.unlink(path)
