"""Recipient-specific status must come from owned durable transport evidence."""
import unittest
from datetime import datetime, timezone
from api.transactional_delivery import delivery_evidence
import test_base
import shortuuid


class EvidenceDB:
    def __init__(self, attempts=(), payload=None):
        self.attempts = attempts
        self.payload = payload
        self.calls = []

    def execute(self, query, *args):
        self.calls.append((query, args))
        return iter(self.attempts)

    def row(self, query, *args):
        self.calls.append((query, args))
        return (self.payload,) if self.payload else None


class TransactionalDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.at = datetime(2026, 11, 17, tzinfo=timezone.utc)
        self.send = 'AB' * 22
        self.msgid = 'A' * 22
        self.record = {'event': 'Injection', 'to': 'Name <OWNED@example.test>'}

    def attempt(self, sent=False, unknown=False, send=None):
        return ('sink', send or self.send, self.at, self.at, 7, sent, unknown)

    def evidence(self, db):
        return delivery_evidence(db, 'owner', self.msgid, self.record, self.at)

    def test_deferral_is_derived_from_owned_applied_feedback(self):
        db = EvidenceDB([self.attempt()], {'events': [
            {'c': self.send, 't': 'defer', 'm': '451 4.7.650 reputation restriction'},
            {'c': 'foreign', 't': 'defer', 'm': 'foreign secret'}]})
        result = self.evidence(db)
        self.assertEqual(result['state'], 'deferred')
        self.assertEqual(result['attempt_count'], 7)
        self.assertEqual(result['reason'], '451 4.7.650 reputation restriction')
        self.assertIsNone(result['next_retry_at'])
        self.assertEqual(db.calls[0][1][:2], ('owner', 'owned@example.test'))
        self.assertIn("status='applied'", db.calls[1][0])
        self.assertEqual(db.calls[1][1][0], ['sink'])

    def test_sent_outcome_supersedes_old_deferral(self):
        db = EvidenceDB([self.attempt(sent=True)])
        self.assertEqual(self.evidence(db)['state'], 'delivered')
        self.assertEqual(len(db.calls), 1)

    def test_uncertain_outcome_is_not_claimed_as_deferral_or_retry(self):
        db = EvidenceDB([self.attempt(unknown=True)])
        result = self.evidence(db)
        self.assertEqual(result['state'], 'awaiting_result')
        self.assertNotIn('reason', result)
        self.assertEqual(len(db.calls), 1)

    def test_other_send_for_same_recipient_does_not_supply_evidence(self):
        self.assertIsNone(self.evidence(EvidenceDB([self.attempt(send='CD' * 22)])))

    def test_rejected_attempt_alone_does_not_prove_a_deferral(self):
        self.assertEqual(self.evidence(EvidenceDB([self.attempt()]))['state'], 'awaiting_result')

    def test_no_admissions_or_terminal_event_preserves_existing_log(self):
        self.assertIsNone(self.evidence(EvidenceDB()))
        self.record['event'] = 'Delivery'
        db = EvidenceDB([self.attempt()])
        self.assertIsNone(self.evidence(db))
        self.assertFalse(db.calls)

    def test_statevents_and_missing_metadata(self):
        db = EvidenceDB([self.attempt()], {'statevents': [
            {'c': self.send, 't': 'defer', 'm': '<untrusted SMTP reply>'}]})
        self.assertEqual(self.evidence(db)['reason'], '<untrusted SMTP reply>')
        self.record['to'] = ''
        self.assertIsNone(self.evidence(db))


class TransactionalDeliveryDatabaseTests(test_base.TestBase):
    def test_log_reads_owned_applied_evidence_without_mutating_delivery(self):
        from api.transactional import Log
        from api.shared.utils import create_txnid, parse_txnid
        from types import SimpleNamespace
        cid = self.db.companies.add({'name': 'isolated transaction evidence'})
        send = create_txnid(shortuuid.uuid())
        msgid = parse_txnid(send)[0]
        ident, sink, batch, attempt = [shortuuid.uuid() for _ in range(4)]
        at = datetime(2026, 11, 17, tzinfo=timezone.utc)
        try:
            self.db.execute('insert into txnsends(id,cid,ts,msgid,data) values(%s,%s,%s,%s,%s)',
                ident, cid, at, msgid, {'event': 'Injection', 'status': 'Queued', 'to': 'owned@example.test'})
            self.db.execute("""insert into delivery_admissions(sink_id,attempt_id,cid,send_id,delivery_id,email,status,created_at)
                values(%s,%s,%s,%s,%s,%s,'rejected',%s)""", sink, attempt, cid, send, ident, 'owned@example.test', at)
            self.db.execute("""insert into native_feedback_batches(sink_id,batch_id,payload_hash,payload,status,created_at)
                values(%s,%s,'fixture',%s,'held',%s)""", sink, batch,
                {'events': [{'t': 'defer', 'c': send, 'm': '451 4.7.650 fixture restriction'}]}, at)
            self.db.set_cid(cid)
            req = SimpleNamespace(context={'db': self.db, 'admin': False, 'api': False},
                                  get_param=lambda key, default=None: default)
            Log().on_get(req, SimpleNamespace())
            record = req.context['result']['records'][0]
            self.assertEqual(record['delivery']['state'], 'awaiting_result')
            self.db.execute("update native_feedback_batches set status='applied' where sink_id=%s", sink)
            Log().on_get(req, SimpleNamespace())
            record = req.context['result']['records'][0]
            self.assertEqual(record['delivery']['state'], 'deferred')
            self.assertIn('4.7.650', record['delivery']['reason'])
            self.assertEqual(self.db.single('select count(*) from txnsends where cid=%s', cid), 1)
            self.assertEqual(self.db.single('select status from delivery_admissions where attempt_id=%s', attempt), 'rejected')
            self.db.execute('update delivery_admissions set cid=%s where attempt_id=%s', 'foreign-owner', attempt)
            Log().on_get(req, SimpleNamespace())
            self.assertNotIn('delivery', req.context['result']['records'][0])
        finally:
            self.db.set_cid(None)
            self.db.execute('delete from delivery_admissions where attempt_id=%s', attempt)
            self.db.execute('delete from native_feedback_batches where sink_id=%s', sink)
            self.db.execute('delete from txnsends where id=%s', ident)
            self.db.execute('delete from companies where id=%s', cid)
