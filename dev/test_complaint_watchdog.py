import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('watchdog', Path(__file__).with_name('complaint_watchdog.py'))
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)


class WatchdogTests(unittest.TestCase):
    def test_confirm_deduplicate_remind_and_recover(self):
        state, notice = w.transition({}, ['native.complaint_held'], 100000)
        self.assertIsNone(notice)
        state, notice = w.transition(state, ['native.complaint_held'], 100300)
        self.assertEqual(notice['problems'], ['native.complaint_held'])
        state.update(active=notice['problems'], notified_at=100300)
        state, notice = w.transition(state, ['native.complaint_held'], 100600)
        self.assertIsNone(notice)
        state, notice = w.transition(state, ['native.complaint_held'], 186700)
        self.assertIsNotNone(notice)
        state, notice = w.transition(state, [], 187000)
        self.assertIsNone(notice)
        state, notice = w.transition(state, [], 187300)
        self.assertTrue(notice['recovery'])

    def test_flapping_does_not_spam_or_acknowledge_an_unsent_change(self):
        old = {'active': ['native.complaint_held'], 'notified_at': 100000}
        state, _ = w.transition(old, ['native.feedback_backlog'], 100100)
        state, notice = w.transition(state, ['native.feedback_backlog'], 100400)
        self.assertIsNone(notice)
        self.assertEqual(state['active'], old['active'])
        state, notice = w.transition(state, ['native.feedback_backlog'], 101000)
        self.assertIsNotNone(notice)

    def test_failed_email_is_not_counted_as_notified(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'state.json'
            w.write_state(path, {'candidate': ['edcom.complaint_held'], 'streak': 1})
            with patch.object(w, 'probe', return_value={'problems': ['edcom.complaint_held']}), \
                 patch.object(w, 'peer_probe', return_value=[]):
                def fail(*args):
                    raise RuntimeError('must never reach logs')
                w.check({'role': 'edcom'}, 100000, path, fail)
                state = w.read_json(path, private=True)
                self.assertTrue(state['mail_failed'])
                self.assertNotIn('notified_at', state)
                sent = []
                w.check({'role': 'edcom'}, 100300, path, lambda *args: sent.append(args))
                self.assertEqual(len(sent), 1)
                self.assertFalse(w.read_json(path)['mail_failed'])

    def test_peer_must_be_pinned_fresh_and_finishing_its_monitor(self):
        doc = {'role': 'edcom', 'peer': {'host': '192.0.2.1', 'machine_id': 'a' * 64, 'monitor_required': True,
               'identity': '/private/key', 'known_hosts': '/private/hosts'}}
        response = {'format': 1, 'role': 'native', 'machine_id': 'a' * 64,
                    'observed_at': 100000, 'finished_at': 99000, 'mail_failed': False, 'problems': []}
        with patch.object(w, 'run', return_value=json.dumps(response)) as command:
            self.assertEqual(w.peer_probe(doc, 100000), ['peer.monitor_stale'])
            self.assertIn('StrictHostKeyChecking=yes', command.call_args.args[0])
            self.assertEqual(command.call_args.args[0][-1], 'root@192.0.2.1')
        response.update(finished_at=100000, problems=['native.microsoft_s775_backoff'])
        with patch.object(w, 'run', return_value=json.dumps(response)):
            self.assertEqual(w.peer_probe(doc, 100000), ['native.microsoft_s775_backoff'])
        response['machine_id'] = 'b' * 64
        with patch.object(w, 'run', return_value=json.dumps(response)):
            with self.assertRaises(ValueError):
                w.peer_probe(doc, 100000)
        response.update(machine_id='a' * 64, observed_at=100500)
        with patch.object(w, 'run', return_value=json.dumps(response)):
            with self.assertRaises(ValueError):
                w.peer_probe(doc, 100000)

    def test_unsafe_state_files_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / 'private.json'
            w.write_state(target, {'finished_at': 10})
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            link = root / 'symlink'
            link.symlink_to(target)
            with self.assertRaises(OSError):
                w.read_json(link)
            target.chmod(0o644)
            with self.assertRaises(ValueError):
                w.read_json(target, private=True)

    def test_database_probe_is_direct_read_only_and_aggregate_only(self):
        with patch.object(w, 'run', return_value='{"held":2,"stale":1}') as command:
            self.assertEqual(w.edcom_probe(), ['edcom.complaint_held', 'edcom.complaint_backlog'])
            self.assertIn('edcom-destination-database', command.call_args.args[0])
            self.assertIn('BEGIN READ ONLY', command.call_args.args[1])
            self.assertNotIn('default_transaction_read_only', command.call_args.args[1])

    def test_native_yaml_trust_is_not_guessed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'mta.conf'
            for raw, expected in [('Port: 25\n', False),
                                  ('Feedback Trusted DKIM Domains: []\n', False),
                                  ('Feedback Trusted DKIM Domains:\n  - reports.example.invalid\nPort: 25\n', True),
                                  ('Feedback Trusted DKIM Domains: ["reports.example.invalid"]\n', True)]:
                path.write_text(raw)
                self.assertEqual(w.native_trust_configured(path), expected)
            path.write_text('Feedback Trusted DKIM Domains: *alias\n')
            with self.assertRaises(ValueError):
                w.native_trust_configured(path)

    def test_flapping_is_capped_but_the_next_day_can_report(self):
        state = {'active': [], 'sent_at': [100000, 101000, 102000, 103000], 'notified_at': 103000}
        state, _ = w.transition(state, ['peer.unreachable_or_invalid'], 105000)
        state, notice = w.transition(state, ['peer.unreachable_or_invalid'], 105300)
        self.assertIsNone(notice)
        self.assertEqual(state['active'], [])
        state, notice = w.transition(state, ['peer.unreachable_or_invalid'], 190000)
        self.assertIsNotNone(notice)

    def test_native_reports_real_backlog_and_deferral_without_reading_message_bodies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'mta.conf').write_text('Port: 25\n')
            (root / 'globalState.json').write_text(json.dumps({'mtas': {'fixture': {'iplimits': {
                'fixture': {'defermatch': 's775', 'deferuntil': '2026-11-17T20:00:00Z'}}}}}))
            for part in ('held', 'records', 'batches'):
                (root / 'feedback-v1' / part).mkdir(parents=True)
            held = root / 'feedback-v1/held/complaint-fixture.json'
            held.write_text('{}')
            # The retained .eml can contain anything; the monitor must not read it.
            (root / 'feedback-v1/held/complaint-fixture.eml').write_text('PRIVATE RAW CANARY')
            record = root / 'feedback-v1/records/fixture.json'
            record.write_text('{}')
            now = w.datetime.fromisoformat('2026-11-17T19:00:00+00:00').timestamp()
            os.utime(record, (now - 1000, now - 1000))
            replies = [json.dumps({'Running': True, 'Paused': False, 'Restarting': False}),
                       json.dumps([{'Source': str(root), 'Destination': '/conf', 'Type': 'bind'}])]
            with patch.object(w, 'run', side_effect=replies):
                self.assertEqual(w.native_probe(now), ['native.complaint_held', 'native.feedback_backlog',
                    'native.microsoft_s775_backoff', 'native.provider_trust_not_configured'])
            held.unlink()
            sentinel = root / 'owned-sentinel.json'
            sentinel.write_text('PRIVATE SENTINEL')
            held.symlink_to(sentinel)
            with patch.object(w, 'run', side_effect=replies):
                with self.assertRaises(ValueError):
                    w.native_probe(now)
            self.assertEqual(sentinel.read_text(), 'PRIVATE SENTINEL')

    def test_held_complaint_records_and_batches_cannot_escape_monitoring(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'held.json'
            for payload in ({'event': {'t': 'complaint'}}, {'events': [{'t': 'send'}, {'t': 'complaint'}]},
                            {'statevents': [{'t': 'complaint'}]}, [{'t': 'complaint'}]):
                path.write_text(json.dumps(payload))
                self.assertEqual(w.held_feedback_problem(path), 'native.complaint_held')
            path.write_text('{invalid')
            self.assertEqual(w.held_feedback_problem(path), 'native.feedback_held_unclassified')
            path.write_text(json.dumps({'event': {'t': 'click'}}))
            self.assertIsNone(w.held_feedback_problem(path))


if __name__ == '__main__':
    unittest.main()
