"""Owned local fixtures for cross-journey If-node engagement conditions."""
import unittest
from datetime import datetime, timedelta
import shortuuid
import falcon
from api import automations
import test_segment_journey_engagement as segment_fixtures


class TestAutomationJourneyEngagement(unittest.TestCase):
    def setUp(self):
        self.fixture = segment_fixtures.TestJourneyEngagement()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.f = self.fixture.f
        self.cid = self.fixture.cid
        self.target = self.fixture.target
        self.f.db.execute('insert into automations (id,cid,data) values (%s,%s,%s)',
                          self.target, self.cid, {'name': 'Owned If-node target', 'status': 'draft'})
        self.source = self.f.user_post('/api/automations', json={'name': 'Owned If-node source'})
        self.addCleanup(self.f.cleanup, self.source['id'])

    def rule(self, scope='automation', action='clicked'):
        return {'type': 'journey_engagement', 'scope': scope, 'action': action, 'journey_id': self.target}

    def evaluate(self, rule, contact=None):
        return automations._evaluate_automation_condition_item(self.f.db, self.cid, self.source['id'],
            'different-current-enrolment', contact or self.fixture.contact, rule, 0)

    def workflow(self, items, mode='all'):
        return self.f.workflow(nodes=[
            {'id': 'condition', 'type': 'if_conditions', 'label': 'Journey activity',
             'condition': {'mode': mode, 'items': items}, 'yes_node_id': 'yes', 'no_node_id': 'no'},
            {'id': 'yes', 'type': 'exit', 'label': 'Yes'}, {'id': 'no', 'type': 'exit', 'label': 'No'},
        ])

    def test_all_eight_conditions_match_segment_history_and_isolate_contact_account_and_source(self):
        for scope in ('automation', 'funnel'):
            for action in ('opened', 'clicked'):
                self.assertFalse(self.evaluate(self.rule(scope, action))['result'])
                self.assertTrue(self.evaluate(self.rule(scope, 'not_' + action))['result'])
        for kind, action in [('open', 'opened'), ('click', 'clicked')]:
            event = self.f.insert_open_event(self.target, 'old-enrolment', self.fixture.contact,
                        self.fixture.email, 'old-email', event_type=kind)
            for negative in (False, True):
                verb = 'not_' + action if negative else action
                self.assertEqual(self.evaluate(self.rule('automation', verb))['result'], not negative)
                self.assertEqual(self.evaluate(self.rule('automation', verb))['result'], self.fixture.result('automation', verb))
                self.assertEqual(self.evaluate(self.rule('automation', verb), self.fixture.other)['result'], negative)
                self.assertEqual(self.evaluate(self.rule('funnel', verb))['result'], negative)
            self.f.db.execute('update automation_email_events set cid=%s where id=%s', 'foreign-account', event)
            self.assertFalse(self.evaluate(self.rule('automation', action))['result'])
            self.assertTrue(self.evaluate(self.rule('automation', 'not_' + action))['result'])
            extra_columns, extra_values = (',linkindex,updatedts', ',0,0') if kind == 'click' else ('', '')
            self.f.db.execute(f'insert into contacts."contact_{kind}_logs_{self.cid}" (contact_id,ts,campid{extra_columns}) values (%s,%s,%s{extra_values})',
                              self.fixture.contact, 1700000000, self.fixture.message)
            self.assertTrue(self.evaluate(self.rule('funnel', action))['result'])
            self.assertFalse(self.evaluate(self.rule('funnel', 'not_' + action))['result'])
            self.assertEqual(self.evaluate(self.rule('funnel', action))['result'], self.fixture.result('funnel', action))
            self.assertFalse(self.evaluate(self.rule('funnel', action), self.fixture.other)['result'])
            self.f.db.execute('update messages set cid=%s where id=%s', 'foreign-account', self.fixture.message)
            self.assertFalse(self.evaluate(self.rule('funnel', action))['result'])
            self.f.db.execute('update messages set cid=%s where id=%s', self.cid, self.fixture.message)

    def test_future_automation_events_and_non_engagement_events_do_not_match(self):
        event = self.f.insert_open_event(self.target, 'old-enrolment', self.fixture.contact, self.fixture.email, 'old-email', event_type='click')
        self.f.db.execute('update automation_email_events set ts=%s where id=%s', datetime.utcnow() + timedelta(days=1), event)
        self.assertFalse(self.evaluate(self.rule())['result'])
        self.f.db.execute("update automation_email_events set ts=now(), event_type='bounce' where id=%s", event)
        self.assertFalse(self.evaluate(self.rule())['result'])

    def test_draft_save_publication_and_execution_choose_the_recorded_branch(self):
        for scope in ('automation', 'funnel'):
            for action in ('opened', 'not_opened', 'clicked', 'not_clicked'):
                path = '/api/automations/' + self.source['id']
                rule = self.rule(scope, action)
                self.f.user_patch(path, json=self.workflow([rule]))
                self.assertEqual(self.f.user_get(path)['draft']['nodes'][0]['condition']['items'], [rule])
                published = self.f.simulate_post(path + '/publish', headers=self.f.headers())
                self.assertEqual(published.status_code, 200, published.text)
                self.assertEqual(published.json['published']['nodes'][0]['condition']['items'], [rule])
        # Both branch results must run through the real If-node executor.
        rule = self.rule('automation', 'clicked')
        path = '/api/automations/' + self.source['id']
        self.f.user_patch(path, json=self.workflow([rule]))
        self.f.user_post(path + '/publish')
        for matched, email, contact in [(False, self.fixture.email, self.fixture.contact), (True, self.fixture.other_email, self.fixture.other)]:
            if matched:
                self.f.insert_open_event(self.target, 'earlier-enrolment', contact, email, 'old-email', event_type='click')
            enrolment = self.f.enrol(self.source['id'], email)
            response = self.f.run_next(self.source['id'], enrolment['id'])
            self.assertEqual(response.status_code, 200, response.text)
            stored = self.f.db.automation_enrolments.get(enrolment['id'])
            self.assertEqual(stored['current_node_id'], 'yes' if matched else 'no')

    def test_all_and_any_groups_and_runtime_metadata(self):
        first, second = self.rule('automation', 'clicked'), self.rule('funnel', 'not_clicked')
        for mode, expected in [('all', False), ('any', True)]:
            result = automations._evaluate_automation_condition_group(self.f.db, self.cid, self.source['id'], 'current',
                         self.fixture.contact, {'mode': mode, 'items': [first, second]})
            self.assertEqual(result['result'], expected)
        metadata = self.evaluate(second)
        self.assertEqual(metadata['journey_name'], 'Owned journey segment fixture')
        self.assertEqual(metadata['history'], 'all_enrolments')
        self.assertFalse(metadata['matched'])

    def test_current_automation_history_includes_prior_enrolments_without_changing_existing_predicate(self):
        self.f.insert_open_event(self.source['id'], 'earlier-enrolment', self.fixture.contact,
                                 self.fixture.email, 'old-email', event_type='click')
        rule = dict(self.rule(), journey_id=self.source['id'])
        self.assertTrue(self.evaluate(rule)['result'])
        self.assertFalse(self.evaluate({'type': 'clicked_any_automation_email'})['result'])

    def test_target_removed_after_publication_cannot_take_the_negative_yes_branch(self):
        path = '/api/automations/' + self.source['id']
        self.f.user_patch(path, json=self.workflow([self.rule(action='not_clicked')]))
        self.f.user_post(path + '/publish')
        enrolment = self.f.enrol(self.source['id'], self.fixture.email)
        self.f.db.execute('update automations set cid=%s where id=%s', 'foreign-account', self.target)
        try:
            response = self.f.run_next(self.source['id'], enrolment['id'])
            self.assertEqual(response.status_code, 400, response.text)
            stored = self.f.db.automation_enrolments.get(enrolment['id'])
            self.assertEqual(stored['current_node_id'], 'condition')
        finally:
            self.f.db.execute('update automations set cid=%s where id=%s', self.cid, self.target)

    def test_legacy_send_tag_triggers_engagement_check_and_marks_only_contacts_with_neither_event(self):
        from unittest.mock import patch
        from api.shared import contacts
        entry_tag = self.f.test_id + '_check_engagement'
        unengaged_tag = self.f.test_id + '_unengaged'
        self.addCleanup(self.f.db.execute,
            "delete from automation_trigger_events where cid=%s and data->>'tag'=%s", self.cid, entry_tag)
        doc = self.f.workflow(nodes=[
            {'id': 'condition', 'type': 'if_conditions', 'label': 'No funnel engagement',
             'condition': {'mode': 'all', 'items': [self.rule('funnel', 'not_opened'), self.rule('funnel', 'not_clicked')]},
             'yes_node_id': 'mark', 'no_node_id': 'exit'},
            {'id': 'mark', 'type': 'add_tag', 'label': 'Mark unengaged', 'draft_tag': unengaged_tag},
            {'id': 'exit', 'type': 'exit', 'label': 'Exit'},
        ])
        doc['entry'] = {'type': 'tag_added', 'tag': entry_tag}
        path = '/api/automations/' + self.source['id']
        self.f.user_patch(path, json=doc)
        self.f.user_post(path + '/publish')
        self.f.db.execute('update funnels set data=data||%s where id=%s',
                          {'active': False, 'messages': [{'id': self.fixture.message}]}, self.target)
        self.f.db.execute('update messages set data=data||%s where id=%s',
                          {'sendaddtags': [entry_tag]}, self.fixture.message)
        self.f.db.execute('insert into alltags (cid,tag,added,count) values (%s,%s,now(),0) on conflict (cid,tag) do nothing', self.cid, entry_tag)
        for case in ('neither', 'opened_only', 'clicked_only', 'both', 'other_funnel_only'):
            email, contact = self.f.create_contact()
            message = shortuuid.uuid() if case == 'other_funnel_only' else self.fixture.message
            if case in ('opened_only', 'both', 'other_funnel_only'):
                self.f.db.execute(f'insert into contacts."contact_open_logs_{self.cid}" (contact_id,ts,campid) values (%s,%s,%s)', contact, 1700000000, message)
            if case in ('clicked_only', 'both', 'other_funnel_only'):
                self.f.db.execute(f'insert into contacts."contact_click_logs_{self.cid}" (contact_id,ts,campid,linkindex,updatedts) values (%s,%s,%s,0,0)', contact, 1700000000, message)
            with patch.dict('os.environ', {'automation_trigger_emission_enabled': 'true', 'automation_triggers_enabled': 'true'}):
                # Exercise the real legacy send-receipt/tagging path; no message is sent.
                contacts.add_send(self.f.db, self.fixture.message, [email])
                event_rows = list(self.f.db.execute(
                    "select id,cid,contact_id,contact_email,event_type,ts,data from automation_trigger_events where cid=%s and contact_id=%s and data->>'tag'=%s",
                    self.cid, contact, entry_tag))
                self.assertEqual(len(event_rows), 1, case)
                event = automations._trigger_event_obj(event_rows[0])
                result = automations._process_automation_trigger_event(self.f.db, self.cid, event)
                self.assertEqual(result['enrolled'], 1, result)
                # Adding an already-present tag must not emit another tag_added event.
                contacts.add_send(self.f.db, self.fixture.message, [email])
                self.assertEqual(self.f.db.single("select count(*) from automation_trigger_events where cid=%s and contact_id=%s and data->>'tag'=%s", self.cid, contact, entry_tag), 1)
            enrolment = self.f.db.single('select id from automation_enrolments where automation_id=%s and contact_id=%s', self.source['id'], contact)
            response = self.f.run_next(self.source['id'], enrolment)
            self.assertEqual(response.status_code, 200, response.text)
            should_mark = case in ('neither', 'other_funnel_only')
            state = self.f.db.automation_enrolments.get(enrolment)
            self.assertEqual(state['current_node_id'], 'mark' if should_mark else 'exit', case)
            response = self.f.run_next(self.source['id'], enrolment)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(self.f.has_tag(contact, unengaged_tag), should_mark, case)

    def test_invalid_and_unavailable_targets_fail_closed_at_publication_and_runtime(self):
        path = '/api/automations/' + self.source['id']
        for values in [{'journey_id': ''}, {'journey_id': ' '}, {'journey_id': 'x' * 65}, {'scope': 'campaign'}, {'action': 'sent'}, {'journey_id': shortuuid.uuid()}]:
            rule = dict(self.rule(action='not_clicked'), **values)
            saved = self.f.simulate_patch(path, headers=self.f.headers(), json=self.workflow([rule]))
            schema_invalid = values.get('journey_id') == '' or len(values.get('journey_id', '')) > 64 or 'scope' in values or 'action' in values
            self.assertEqual(saved.status_code, 400 if schema_invalid else 200, saved.text)
            if not schema_invalid:
                response = self.f.simulate_post(path + '/publish', headers=self.f.headers())
                self.assertEqual(response.status_code, 400, response.text)
            with self.assertRaises(falcon.HTTPBadRequest):
                self.evaluate(rule)
        for scope, table in [('automation', 'automations'), ('funnel', 'funnels')]:
            self.f.db.execute(f'update {table} set cid=%s where id=%s', 'foreign-account', self.target)
            rule = self.rule(scope, 'not_clicked')
            with self.assertRaises(falcon.HTTPBadRequest): self.evaluate(rule)
            self.f.user_patch(path, json=self.workflow([rule]))
            self.assertEqual(self.f.simulate_post(path + '/publish', headers=self.f.headers()).status_code, 400)
            self.f.db.execute(f'update {table} set cid=%s where id=%s', self.cid, self.target)
        with self.assertRaises(falcon.HTTPBadRequest): self.evaluate(self.rule(action='not_clicked'), 2147483647)
