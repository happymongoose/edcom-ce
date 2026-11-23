"""Real PostgreSQL fixtures; no deliveries, contacts or customer state are changed."""
from datetime import datetime
import shortuuid
import test_base
from api.email_engagement import rates, automation_rates, template_rates


class TestEmailEngagement(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.cid = self.user_cookie['cid']
        self.db.set_cid(self.cid)
        self.a = shortuuid.uuid()
        self.email = shortuuid.uuid()
        self.template = shortuuid.uuid()
        self.ids = []
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for table in ('automation_step_runs', 'automation_email_events', 'automation_subject_sends', 'automation_subject_tests'):
            self.db.execute('delete from '+table+' where automation_id=%s', self.a)
        self.db.execute('delete from delivery_admissions where sink_id=%s', self.a)
        self.db.execute('delete from txnsends where msgid=any(%s)', self.ids)

    def admission(self, run, cid=None, status='sent', email='person@fixture.invalid'):
        self.db.execute('''insert into delivery_admissions(sink_id,attempt_id,cid,send_id,delivery_id,email,status)
            values(%s,%s,%s,%s,%s,%s,%s)''', self.a, shortuuid.uuid(), cid or self.cid, run, shortuuid.uuid(), email, status)

    def send(self, node='send', provider='edcom', delivered=True, cid=None):
        run = shortuuid.uuid()
        self.db.execute('''insert into automation_step_runs(id,cid,automation_id,enrolment_id,contact_id,node_id,node_type,data)
            values(%s,%s,%s,%s,42,%s,'send_email',%s)''', run, cid or self.cid, self.a, self.a, node,
            {'automation_email_id': self.email, 'recipient_email':'person@fixture.invalid', 'delivery_provider':provider})
        if delivered: self.admission(run, cid)
        return run

    def event(self, run, event='open', cid=None):
        self.db.execute('''insert into automation_email_events(id,cid,automation_id,automation_email_id,enrolment_id,
            contact_id,contact_email,send_node_id,send_step_run_id,event_type,ts,data)
            values(%s,%s,%s,%s,%s,42,'person@fixture.invalid','send',%s,%s,%s,%s)''',
            shortuuid.uuid(), cid or self.cid, self.a, self.email, self.a, run, event, datetime.utcnow(),
            {'link_id':shortuuid.uuid()})

    def test_automation_confirmed_velocity_deduplication_and_isolation(self):
        one = self.send(); self.event(one); self.event(one, 'click'); self.event(one, 'click')
        self.send(); self.send(node='other')
        pending = self.send(delivered=False); self.event(pending)
        self.admission(pending, status='admitted')
        postmark = self.send(provider='postmark'); self.event(postmark)
        foreign = self.send(cid='other-account'); self.event(foreign, cid='other-account')
        self.admission(one)  # retry receipts must not double-count a message
        result = automation_rates(self.db, self.cid, self.a)[self.email]
        self.assertEqual((result['deliveries'], result['opens'], result['clicks']), (3, 1, 1))
        self.assertEqual(result['or_rate'], 1/3)
        self.assertEqual(result['ctr'], 1/3)
        self.assertEqual(result['cotr'], 1)

    def txn(self, template=None, delivered=True, opened=False, clicked=False, cid=None):
        msgid = shortuuid.uuid(); self.ids.append(msgid)
        doc = {'template':template, 'send_id':msgid, 'to':'person@fixture.invalid', 'open':opened, 'click':clicked}
        for _ in range(2):  # injection and subsequent log history are one message
            self.db.execute('insert into txnsends(id,cid,ts,msgid,data) values(%s,%s,%s,%s,%s)',
                shortuuid.uuid(), cid or self.cid, datetime.utcnow(), msgid, doc)
        if delivered: self.admission(msgid, cid)
        return msgid

    def test_templates_do_not_guess_historical_identity_or_count_unconfirmed_sends(self):
        self.txn(self.template, clicked=True)
        self.txn(self.template)
        self.txn(self.template, delivered=False, opened=True)
        self.txn(None, opened=True)
        self.txn(self.template, opened=True, cid='other-account')
        result = template_rates(self.db, self.cid)[self.template]
        self.assertEqual(result, rates(2, 1, 1))
        self.assertEqual(rates()['or_rate'], None)
        self.assertEqual(rates(2)['ctr'], 0)

    def test_subject_variant_results_include_post_selection_winner_sends_only_for_velocity(self):
        self.db.execute('insert into automations(id,cid,data) values(%s,%s,%s)', self.a, self.cid, {'name':'Disposable rates'})
        self.db.execute('insert into automation_emails(id,cid,automation_id,data) values(%s,%s,%s,%s)', self.email, self.cid, self.a, {'name':'Disposable email'})
        self.addCleanup(lambda: self.db.execute('delete from automations where id=%s', self.a))
        self.addCleanup(lambda: self.db.execute('delete from automation_emails where id=%s', self.email))
        experiment = shortuuid.uuid()
        doc = {'status':'collecting', 'variants':[{'id':'a','subject':'Subject A'}, {'id':'b','subject':'Subject B'}]}
        self.db.execute('insert into automation_subject_tests(id,cid,automation_id,email_id,data) values(%s,%s,%s,%s,%s)', experiment, self.cid, self.a, self.email, doc)
        for variant, provider, sample, clicked in [('a','edcom',True,True), ('a','edcom',False,False), ('b','edcom',True,False), ('b','postmark',True,True)]:
            run = self.send(provider=provider)
            assignment = shortuuid.uuid()
            self.db.execute('insert into automation_subject_sends(id,cid,automation_id,email_id,experiment_id,enrolment_id,node_id,contact_id,data) values(%s,%s,%s,%s,%s,%s,%s,42,%s)',
                assignment, self.cid, self.a, self.email, experiment, self.a, 'send', {'variant_id':variant, 'sample':sample})
            self.db.execute('update automation_step_runs set data=data||%s where id=%s', {'subject_assignment':{'assignment_id':assignment}}, run)
            if clicked: self.event(run, 'click')
        report = automation_rates(self.db, self.cid, self.a)[self.email]['subject_test']
        self.assertEqual(report['status'], 'collecting')
        self.assertEqual(report['variants'][0]['deliveries'], 2)
        self.assertEqual(report['variants'][0]['ctr'], .5)
        self.assertEqual(report['variants'][1]['deliveries'], 1)
        doc.update(status='selected', winner_id='a')
        self.db.execute('update automation_subject_tests set data=%s where id=%s', doc, experiment)
        report = automation_rates(self.db, self.cid, self.a)[self.email]['subject_test']
        self.assertEqual(report['winner_id'], 'a')
        self.assertEqual(report['variants'][0]['ctr'], .5)
        self.assertEqual(self.db.single("select data->>'status' from automation_subject_tests where id=%s", experiment), 'selected')

    def test_real_transactional_submission_retains_template_and_envelope_identity(self):
        from unittest.mock import patch
        from api.shared.utils import parse_txnid
        sender = {'fromemail':'sender@fixture.invalid','returnpath':'sender@fixture.invalid'}
        self.db.execute('insert into txntemplates(id,cid,data) values(%s,%s,%s)', self.template, self.cid,
            dict(sender, name='Disposable identity', subject='Identity', type='raw', rawText='<p>Fixture</p>'))
        self.addCleanup(lambda: self.db.execute('delete from txntemplates where id=%s', self.template))
        self.addCleanup(lambda: self.db.execute("delete from txnqueue where cid=%s and data->>'template'=%s", self.cid, self.template))
        with patch('api.transactional.validate_sender_domains'):
            self.user_post('/api/transactional/send', json={'template':self.template, 'to':'Local Person <person@fixture.invalid>'})
        queued = self.db.single("select data from txnqueue where cid=%s and data->>'template'=%s", self.cid, self.template)
        msgid, _ = parse_txnid(queued['campid']); self.ids.append(msgid)
        stored = self.db.single('select data from txnsends where cid=%s and msgid=%s', self.cid, msgid)
        self.assertEqual(stored['template'], self.template)
        self.assertEqual(stored['recipient'], 'person@fixture.invalid')
        self.assertEqual(stored['send_id'], queued['campid'])
        self.admission(queued['campid'])
        self.assertEqual(template_rates(self.db, self.cid)[self.template], rates(1))
        listed = self.user_get('/api/transactional/templates')
        self.assertEqual(next(t for t in listed if t['id']==self.template)['engagement'], rates(1))
