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
        legacy_rows = [row for row in result['records'] if not row['message_id']]
        self.assertEqual(len(legacy_rows), 2)
        for row in legacy_rows:
            self.assertEqual(row['summary_status'], 'Submitted')
            self.assertEqual(row['history'][0]['status'], 'Submitted')

    def test_native_test_callback_correlates_repeated_recipients_and_is_idempotent(self):
        first, second = ('test-' + shortuuid.uuid() for _ in range(2))
        sink, other_sink = shortuuid.uuid(), shortuuid.uuid()
        key = 'fixture-' + shortuuid.uuid()
        recipient = 'owned@example.test'
        for ident in (sink, other_sink):
            self.db.execute('insert into sinks(id,cid,data) values(%s,%s,%s)',
                            ident, self.cid, {'accesskey': key})
            self.addCleanup(self.db.execute, 'delete from sinks where id=%s', ident)
        self.addCleanup(self.db.execute, 'delete from testlogs where cid=%s', self.cid)
        self.addCleanup(self.db.execute, 'delete from txnsends where cid=%s and msgid=any(%s)', self.cid, [first, second])
        self.event(first, 'Injection', status='Submitting', test_sink_id=sink, test_recipient=recipient)
        self.event(second, 'Injection', status='Submitted', test_sink_id=sink, test_recipient=recipient)
        before = query_messages(self.db, self.cid)['records']
        self.assertEqual({row['summary_status'] for row in before}, {'Submitting', 'Submitted'})

        receipt = {'accesskey': key, 'cid': self.cid, 'test_id': first,
                   'to': 'Fixture <OWNED@example.test>', 'outcome': 'deferred',
                   'msg': '451 4.7.650 Temporarily rate limited (S775)'}
        def post(doc, target=sink):
            return self.simulate_post('/api/testlogs/' + target, json=doc).status_code

        self.assertEqual(post(receipt, other_sink), 403)
        self.assertEqual(post(dict(receipt, cid=self.foreign)), 403)
        self.assertEqual(post(dict(receipt, to='other@example.test')), 403)
        self.assertEqual(post(dict(receipt, outcome='unknown-status')), 400)
        self.assertEqual(post(receipt), 200)
        # A fast callback can finish before the test endpoint confirms handoff.
        self.db.execute("""update txnsends set data=data || '{"status":"Submitted"}'::jsonb
                           where cid=%s and msgid=%s and data->>'status'='Submitting'""", self.cid, first)
        self.assertEqual(post(receipt), 200)
        self.assertEqual(post(dict(receipt, test_id=second, outcome='delivered', msg='Delivery successful')), 200)
        # Older Velocity callbacks still populate the separate test log.
        self.assertEqual(post({k: receipt[k] for k in ('accesskey', 'cid', 'to', 'msg')}), 200)

        result = query_messages(self.db, self.cid)
        self.assertEqual(result['total'], 2)
        by_id = {row['message_id']: row for row in result['records']}
        self.assertEqual(by_id[first]['summary_status'], 'Deferred')
        self.assertEqual(by_id[first]['history'][-1]['error'], receipt['msg'])
        self.assertEqual(by_id[second]['summary_status'], 'Delivered')
        self.assertEqual(by_id[second]['status'], 'Accepted by recipient server')
        self.assertEqual([row['event_count'] for row in result['records']], [2, 2])
        self.assertEqual(self.db.single('select count(*) from testlogs where cid=%s', self.cid), 3)

    def test_template_test_binds_the_selected_native_sink_before_dispatch(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from api import transactional

        route, policy, sink, template = (shortuuid.uuid() for _ in range(4))
        recipient = 'owned@example.test'
        fixtures = {
            'routes': (route, {'published': {'rules': [
                {'domaingroup': '', 'splits': [{'policy': policy, 'pct': 100}]},
            ]}}),
            'policies': (policy, {'published': {'domains': '*', 'sinks': [{'sink': sink, 'pct': 100}]}}),
            'sinks': (sink, {'url': 'http://native.example.invalid', 'accesskey': 'isolated-fixture-key'}),
            'txntemplates': (template, {'subject': 'Test correlation', 'fromname': 'Fixture',
                                       'fromemail': 'sender@example.test'}),
        }
        for table, (ident, data) in fixtures.items():
            self.db.execute(f'insert into {table} (id,cid,data) values(%s,%s,%s)', ident, self.cid, data)
            self.addCleanup(self.db.execute, f'delete from {table} where id=%s', ident)
        self.addCleanup(self.db.execute, 'delete from txnsends where cid=%s', self.cid)
        self.db.execute("update companies set data=data || %s where id=%s", {'routes': [route]}, self.cid)

        calls = []
        def native_handoff(url, *, json, timeout):
            self.assertTrue(url.endswith('/send-addr'))
            self.assertEqual(json['id'], 'test')
            self.assertEqual(json['email'], recipient)
            calls.append(json.get('test_id'))
            if json.get('test_id'):
                state = self.db.single('select data from txnsends where cid=%s and msgid=%s',
                                       self.cid, json['test_id'])
                self.assertEqual(state['status'], 'Submitting')
                self.assertEqual(state['test_sink_id'], sink)
                self.assertEqual(state['test_recipient'], recipient)
            return Mock(status_code=200)

        with patch.multiple(transactional, check_test_limit=Mock(), generate_html=Mock(return_value=('<p>Test</p>', None)),
                            validate_sender_domains=Mock()), \
             patch('api.shared.send.get_frontend_params', return_value=(False, '', '', '', '', '', False)), \
             patch('api.shared.send.requests.post', side_effect=native_handoff), \
             patch.object(self.db, 'users', SimpleNamespace(patch=Mock()), create=True):
            for log_test in (True, True, False):
                request = SimpleNamespace(context={'admin': False, 'api': False, 'uid': 'fixture-user', 'db': self.db,
                    'doc': {'to': recipient, 'route': route, 'json': '', 'include_in_log': log_test}})
                transactional.TxnTemplateTest().on_post(request, Mock(), template)

        self.assertNotEqual(calls[0], calls[1])
        self.assertIsNone(calls[2])
        records = query_messages(self.db, self.cid)['records']
        self.assertEqual({row['message_id'] for row in records}, set(calls[:2]))
        self.assertTrue(all(row['summary_status'] == 'Submitted' for row in records))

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
