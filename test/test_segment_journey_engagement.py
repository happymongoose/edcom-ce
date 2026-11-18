"""Local, disposable fixtures for automation and legacy-funnel segment history."""
import unittest
from datetime import datetime
import shortuuid
import test_automation_execution as execution
from api import marketing_engagement
from api.shared import segments


class TestJourneyEngagement(unittest.TestCase):
    def setUp(self):
        self.f = execution.TestAutomationExecution()
        self.f.setUp()
        self.cid = self.f.user_cookie['cid']
        self.target = shortuuid.uuid()
        self.message = shortuuid.uuid()
        self.segment_ids = []
        self.email, self.contact = self.f.create_contact()
        self.other_email, self.other = self.f.create_contact()
        self.f.db.execute('insert into funnels (id,cid,data) values (%s,%s,%s)', self.target, self.cid, {'name': 'Owned journey segment fixture'})
        self.f.db.execute('insert into messages (id,cid,data) values (%s,%s,%s)', self.message, self.cid, {'funnel': self.target, 'subject': 'Owned fixture', 'modified': datetime.utcnow().isoformat() + 'Z'})

    def tearDown(self):
        self.f.db.execute('delete from segments where id=any(%s)', self.segment_ids)
        self.f.db.execute('delete from messages where id=%s', self.message)
        self.f.db.execute('delete from funnels where id=%s', self.target)
        self.f.cleanup(self.target)
        self.f.tearDown()

    def rule(self, scope, action):
        return {'type': 'JourneyEngagement', 'scope': scope, 'action': action, 'journey_id': self.target}

    def result(self, scope, action, email=None):
        rows = segments.get_segment_rows(self.f.db, self.cid, 0, self.f.created_list_ids, 1, {email or self.email})
        self.assertEqual(len(rows), 1)
        return segments.segment_eval_parts([self.rule(scope, action)], 'and', rows[0], {}, 1, {}, {}, None, 1, segments.Cache())

    def test_all_eight_conditions_and_account_contact_source_isolation(self):
        for scope in ('automation', 'funnel'):
            for verb in ('opened', 'clicked'):
                self.assertFalse(self.result(scope, verb))
                self.assertTrue(self.result(scope, 'not_' + verb))
        # Same target ID in both systems must not mix automation events and legacy logs.
        for kind, verb in [('open', 'opened'), ('click', 'clicked')]:
            event = self.f.insert_open_event(self.target, 'old-enrolment', self.contact, self.email, 'old-email', event_type=kind)
            self.assertTrue(self.result('automation', verb))
            self.assertFalse(self.result('automation', 'not_' + verb))
            self.assertFalse(self.result('funnel', verb))
            self.assertFalse(self.result('automation', verb, self.other_email))
            self.f.db.execute('update automation_email_events set cid=%s where id=%s', 'foreign-account', event)
            self.assertFalse(self.result('automation', verb))
            self.assertTrue(self.result('automation', 'not_' + verb))
            extra_columns = ',linkindex,updatedts' if kind == 'click' else ''
            extra_values = ',0,0' if kind == 'click' else ''
            self.f.db.execute(f'insert into contacts."contact_{kind}_logs_{self.cid}" (contact_id,ts,campid{extra_columns}) values (%s,%s,%s{extra_values})', self.contact, 1700000000, self.message)
            self.assertTrue(self.result('funnel', verb))
            self.assertFalse(self.result('funnel', 'not_' + verb))
            self.assertFalse(self.result('funnel', verb, self.other_email))
            self.f.db.execute('update messages set cid=%s where id=%s', 'foreign-account', self.message)
            self.assertFalse(self.result('funnel', verb))
            self.f.db.execute('update messages set cid=%s where id=%s', self.cid, self.message)

    def test_existing_message_response_contract_and_bucket_plan(self):
        from unittest.mock import patch
        self.f.db.execute(f'insert into contacts."contact_open_logs_{self.cid}" (contact_id,ts,campid) values (%s,%s,%s)', self.contact, 1700000000, self.message)
        self.f.db.execute(f'insert into contacts."contact_click_logs_{self.cid}" (contact_id,ts,campid,linkindex,updatedts) values (%s,%s,%s,2,0)', self.contact, 1700000000, self.message)
        for alternate in ('', 'true'):
            with patch.dict('os.environ', {'alternate_contact_plan': alternate}):
                rows = segments.get_segment_rows(self.f.db, self.cid, self.contact % 2, self.f.created_list_ids, 2, {self.email})
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row['!!open-logs'], [[1700000000, self.message]])
            self.assertEqual(row['!!click-logs'], [[1700000000, [self.message, 2, None]]])
            for action in ('opened', 'clicked', 'notopened', 'notclicked'):
                part = {'type': 'Responses', 'action': action, 'timetype': 'anytime', 'timenum': 30,
                        'timestart': '', 'timeend': '', 'broadcast': self.message, 'linkindex': -1}
                self.assertEqual(segments.segment_eval_parts([part], 'and', row, {}, 1, {}, {}, None, 2, segments.Cache()), not action.startswith('not'))

    def test_save_reload_nested_rules_and_membership(self):
        self.f.insert_open_event(self.target, 'historic-enrolment', self.contact, self.email, 'historic-email')
        rule = {'type': 'Group', 'operator': 'and', 'level': 1, 'parts': [self.rule('automation', 'opened'), self.rule('funnel', 'not_clicked')]}
        segment = self.f.user_post('/api/segments', json={'name': 'Owned journey engagement fixture', 'operator': 'and', 'parts': [rule]})
        self.segment_ids.append(segment['id'])
        loaded = self.f.user_get('/api/segments/' + segment['id'])
        self.assertEqual(loaded['parts'], [rule])
        contacts = self.f.user_get('/api/segments/' + segment['id'] + '/contacts')
        self.assertEqual([item['email'] for item in contacts['contacts']], [self.email])
        self.f.user_patch('/api/segments/' + segment['id'], json={'parts': [self.rule('automation', 'not_opened')]})
        contacts = self.f.user_get('/api/segments/' + segment['id'] + '/contacts')
        self.assertIn(self.other_email, [item['email'] for item in contacts['contacts']])
        self.assertNotIn(self.email, [item['email'] for item in contacts['contacts']])

    def test_invalid_rules_rejected_through_http_and_recursive_validation(self):
        for changes in ({'journey_id': ''}, {'journey_id': None}, {'scope': 'campaign'}, {'action': 'sent'}):
            rule = dict(self.rule('automation', 'opened'), **changes)
            with self.assertRaises(ValueError):
                marketing_engagement.validate_segment_rules([{'type': 'Group', 'parts': [rule]}])
            result = self.f.simulate_post('/api/segments', headers=self.f.headers(), json={'name': 'Invalid fixture', 'parts': [rule]})
            self.assertEqual(result.status_code, 400)
