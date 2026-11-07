"""Native receiver acceptance, replay and failure-ownership integration tests."""
import hashlib
import json
import shortuuid
from unittest.mock import patch

import test_base


class NativeFeedbackReceipts(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.sink=shortuuid.uuid()
        self.campaign=shortuuid.uuid()
        self.key='fixture-'+shortuuid.uuid()
        cid=self.user_cookie['cid']
        self.db.execute('insert into sinks(id,cid,data) values(%s,%s,%s)',
            self.sink,cid,{'name':'feedback fixture','accesskey':self.key})
        self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',
            self.campaign,cid,{'name':'feedback fixture','lists':[],'supplists':[]})

    def tearDown(self):
        self.db.execute('delete from native_feedback_events where sink_id=%s',self.sink)
        self.db.execute('delete from native_feedback_batches where sink_id=%s',self.sink)
        self.db.execute('delete from sinks where id=%s',self.sink)
        self.db.execute('delete from campaigns where id=%s',self.campaign)
        super().tearDown()

    def doc(self):
        return {'format':1,'batch_id':'a'*32,'accesskey':self.key,
            'events':[{'t':'complaint','c':self.campaign,'e':'fixture@example.invalid','n':1}],
            'statevents':[]}

    def post(self,doc=None):
        return self.simulate_post('/api/events/'+self.sink,json=doc or self.doc())

    def status(self):
        return self.db.single('select status from native_feedback_batches where sink_id=%s',self.sink)

    def test_success_has_durable_applied_receipt_without_storing_key(self):
        with patch('api.events.Events.apply_legacy') as apply:
            response=self.post()
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json,{'format':1,'batch_id':'a'*32,'owned':True,'status':'applied'})
            apply.assert_called_once()
        row=self.db.row('select status,payload from native_feedback_batches where sink_id=%s',self.sink)
        self.assertEqual(row[0],'applied')
        self.assertNotIn(self.key,json.dumps(row[1]))

    def test_same_id_does_not_repeat_effects(self):
        with patch('api.events.Events.apply_legacy') as apply:
            self.assertEqual(self.post().status_code,200)
            self.assertEqual(self.post().status_code,200)
            apply.assert_called_once()
        self.assertEqual(self.db.single('select count(*) from native_feedback_batches where sink_id=%s',self.sink),1)

    def test_key_rotation_does_not_change_batch_identity(self):
        with patch('api.events.Events.apply_legacy') as apply:
            self.post()
            key='new-fixture-key'
            self.db.execute("update sinks set data=jsonb_set(data,'{accesskey}',%s) where id=%s",json.dumps(key),self.sink)
            doc=self.doc();doc['accesskey']=key
            self.assertEqual(self.post(doc).status_code,200)
            apply.assert_called_once()

    def test_same_id_changed_payload_is_conflict(self):
        with patch('api.events.Events.apply_legacy') as apply:
            self.post()
            doc=self.doc();doc['events'][0]['e']='other@example.invalid'
            self.assertEqual(self.post(doc).status_code,409)
            apply.assert_called_once()
        self.assertEqual(self.status(),'applied')

    def test_application_failure_is_durably_held_and_not_replayed(self):
        with patch('api.events.Events.apply_legacy',side_effect=RuntimeError('private fixture exception')) as apply:
            response=self.post()
            self.assertEqual(response.status_code,202)
            self.assertEqual(response.json['status'],'held')
            self.assertTrue(response.json['owned'])
            self.assertNotIn('private',response.text)
            self.assertEqual(self.post().json['status'],'held')
            apply.assert_called_once()
        self.assertEqual(self.status(),'held')

    def test_interrupted_processing_is_held_not_replayed(self):
        with patch('api.events.Events.apply_legacy'):
            self.post()
        self.db.execute("update native_feedback_batches set status='processing' where sink_id=%s",self.sink)
        with patch('api.events.Events.apply_legacy') as apply:
            self.assertEqual(self.post().json['status'],'held')
            apply.assert_not_called()
        code=self.db.single('select error_code from native_feedback_batches where sink_id=%s',self.sink)
        self.assertEqual(code,'interrupted_outcome_unknown')

    def test_wrong_key_cannot_create_receipt(self):
        doc=self.doc();doc['accesskey']='wrong'
        with patch('api.events.Events.apply_legacy') as apply:
            self.assertEqual(self.post(doc).status_code,401)
            apply.assert_not_called()
        self.assertIsNone(self.status())

    def test_cross_owner_send_cannot_create_receipt(self):
        self.db.execute('update campaigns set cid=%s where id=%s','unrelated-owner',self.campaign)
        with patch('api.events.Events.apply_legacy') as apply:
            self.assertEqual(self.post().status_code,403)
            apply.assert_not_called()
        self.assertIsNone(self.status())

    def test_legacy_input_is_durably_owned(self):
        doc=self.doc();doc.pop('batch_id');doc.pop('format')
        with patch('api.events.Events.apply_legacy') as apply:
            response=self.post(doc)
            self.assertEqual(response.status_code,200)
            self.assertEqual(len(response.json['batch_id']),32)
            self.assertTrue(response.json['owned'])
            apply.assert_called_once()

    def test_empty_or_invalid_envelope_has_no_receipt(self):
        for doc in ({'accesskey':self.key,'events':[],'statevents':[]},
                    {'accesskey':self.key,'events':{},'statevents':[]},
                    dict(self.doc(),batch_id='invalid'),
                    dict(self.doc(),format=2),
                    dict(self.doc(),unknown='field')):
            with self.subTest(keys=list(doc)):
                self.assertEqual(self.post(doc).status_code,400)
        self.assertIsNone(self.status())

    def test_invalid_counter_and_oversized_batch(self):
        doc=self.doc();doc['events'][0]['n']=True
        self.assertEqual(self.post(doc).status_code,400)
        doc=self.doc();doc['events']*=1025
        self.assertEqual(self.post(doc).status_code,400)
        self.assertIsNone(self.status())

    def test_other_batch_can_progress_after_held_batch(self):
        with patch('api.events.Events.apply_legacy',side_effect=RuntimeError):
            self.post()
        doc=self.doc();doc['batch_id']='b'*32
        with patch('api.events.Events.apply_legacy') as apply:
            self.assertEqual(self.post(doc).json['status'],'applied')
            apply.assert_called_once()
        self.assertEqual(self.db.single("select count(*) from native_feedback_batches where sink_id=%s and status='held'",self.sink),1)

    def test_scheduled_recovery_holds_abandoned_processing_without_retry(self):
        from api.native_feedback import recover_pending
        with patch('api.events.Events.apply_legacy'):
            self.post()
        self.db.execute("update native_feedback_batches set status='processing',updated_at=now()-interval '10 minutes' where sink_id=%s",self.sink)
        with patch('api.events.Events.apply_legacy') as apply:
            result=recover_pending()
            apply.assert_not_called()
        self.assertGreaterEqual(result['held'],1)
        self.assertEqual(self.status(),'held')

    def test_scheduled_recovery_applies_pending_once_without_sender_retry(self):
        from api.native_feedback import recover_pending
        with patch('api.events.Events.apply_legacy'):
            self.post()
        self.db.execute("update native_feedback_batches set status='pending',updated_at=now()-interval '10 minutes' where sink_id=%s",self.sink)
        with patch('api.events.Events.apply_legacy') as apply:
            recover_pending();recover_pending()
            apply.assert_called_once()
        self.assertEqual(self.status(),'applied')

    def test_scheduled_recovery_does_not_steal_live_processing_owner(self):
        from api.native_feedback import recover_pending
        from api.shared.db import open_db
        with patch('api.events.Events.apply_legacy'):
            self.post()
        self.db.execute("update native_feedback_batches set status='processing',updated_at=now()-interval '10 minutes' where sink_id=%s",self.sink)
        lock=int.from_bytes(hashlib.sha256((self.sink+':'+self.doc()['batch_id']).encode()).digest()[:8],'big',signed=True)
        self.db.single('select pg_advisory_lock(%s)',lock)
        try:
            with patch('api.events.Events.apply_legacy') as apply:
                recover_pending();apply.assert_not_called()
            self.assertEqual(self.status(),'processing')
        finally:self.db.single('select pg_advisory_unlock(%s)',lock)

    def identified_doc(self):
        doc=self.doc();doc['events'][0]['j']='c'*32
        return doc

    def test_item_identity_deduplicates_across_different_batches(self):
        doc=self.identified_doc()
        with patch('api.events.Events.apply_legacy') as apply:
            self.assertEqual(self.post(doc).status_code,200)
            doc['batch_id']='d'*32
            self.assertEqual(self.post(doc).status_code,200)
            apply.assert_called_once()
        self.assertEqual(self.db.single('select count(*) from native_feedback_events where sink_id=%s',self.sink),1)

    def test_item_identity_conflict_is_held_without_replacing_prior_truth(self):
        doc=self.identified_doc()
        with patch('api.events.Events.apply_legacy') as apply:
            self.post(doc);doc['batch_id']='d'*32;doc['events'][0]['e']='other@example.invalid'
            self.assertEqual(self.post(doc).json['status'],'held')
            apply.assert_called_once()
        self.assertEqual(self.db.single('select status from native_feedback_events where sink_id=%s',self.sink),'applied')

    def test_item_partial_failure_cannot_replay_through_another_batch(self):
        doc=self.identified_doc()
        with patch('api.events.Events.apply_legacy',side_effect=RuntimeError('fixture')) as apply:
            self.assertEqual(self.post(doc).json['status'],'held')
            doc['batch_id']='d'*32
            self.assertEqual(self.post(doc).json['status'],'held')
            apply.assert_called_once()
        self.assertEqual(self.db.single('select status from native_feedback_events where sink_id=%s',self.sink),'held')

    def test_invalid_item_identity_is_rejected_before_durable_ownership(self):
        doc=self.identified_doc();doc['events'][0]['j']='../unsafe'
        self.assertEqual(self.post(doc).status_code,400)
        self.assertIsNone(self.status())

    def test_native_campaign_unsubscribe_persists_without_provider_tracking_row(self):
        from api.shared.send import encrypt
        email='native-'+shortuuid.uuid().lower()+'@example.invalid'
        cid=self.user_cookie['cid']
        lid=self.user_post('/api/lists',json={'name':'native unsubscribe fixture'})['id']
        self.user_post('/api/lists/'+lid+'/feed',json={'email':email})
        doc=self.identified_doc();doc['events']=[{'t':'unsub','c':self.campaign,'u':encrypt(email),'j':'e'*32,'n':1}]
        response=self.post(doc)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json['status'],'applied')
        self.assertTrue(self.db.single('select unsubscribed from unsublogs where cid=%s and email=%s',cid,email))
        self.assertEqual(self.db.single(f'select props->"Unsubscribed" from contacts."contacts_{cid}" where email=%s'.replace('props->"Unsubscribed"',"props->'Unsubscribed'"),email),['true'])
        self.assertEqual(self.post(doc).status_code,200)
        self.assertEqual(self.db.lists.get(lid)['unsubscribed'],1)

    def test_invalid_native_unsubscribe_token_is_held_not_applied(self):
        doc=self.identified_doc();doc['events']=[{'t':'unsub','c':self.campaign,'u':'invalid-token','j':'e'*32,'n':1}]
        response=self.post(doc)
        self.assertEqual(response.status_code,202)
        self.assertEqual(response.json['status'],'held')

    def test_actual_cron_entrypoint_recovers_abandoned_receipt(self):
        import subprocess,sys
        with patch('api.events.Events.apply_legacy'):
            self.post()
        self.db.execute("update native_feedback_batches set status='processing',updated_at=now()-interval '10 minutes' where sink_id=%s",self.sink)
        completed=subprocess.run([sys.executable,'/scripts/cron.py','api.native_feedback','recover_pending','0'],capture_output=True,text=True,timeout=20)
        self.assertEqual(completed.returncode,0,completed.stderr)
        self.assertEqual(self.status(),'held')

    def test_concurrent_item_owner_is_pending_then_confirms_without_repeating_effects(self):
        doc=self.identified_doc()
        with patch('api.events.Events.apply_legacy') as initial:
            self.assertEqual(self.post(doc).status_code,200);initial.assert_called_once()
        identity=doc['events'][0]['j']
        lock=int.from_bytes(hashlib.sha256(('native-event:'+self.sink+':'+identity).encode()).digest()[:8],'big',signed=True)
        self.db.single('select pg_advisory_lock(%s)',lock)
        doc['batch_id']='f'*32
        try:
            with patch('api.events.Events.apply_legacy') as apply:
                response=self.post(doc)
                self.assertEqual(response.status_code,202)
                self.assertEqual(response.json['status'],'pending')
                apply.assert_not_called()
        finally:self.db.single('select pg_advisory_unlock(%s)',lock)
        with patch('api.events.Events.apply_legacy') as apply:
            response=self.post(doc)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json['status'],'applied')
            apply.assert_not_called()

    def test_archived_campaign_late_aggregate_keeps_owner_and_counts_once(self):
        self.db.execute("update campaigns set data=data || %s where id=%s",
            {'archived':True,'delivered':0,'send':0,'hard':0,'soft':0},self.campaign)
        doc={'format':1,'batch_id':'c'*32,'accesskey':self.key,'events':[],
             'statevents':[{'t':'send','c':self.campaign,'s':'fixture-policy',
                 'i':'8.8.8.8','d':'example.invalid','n':1,'j':'d'*32}]}
        response=self.post(doc)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json['status'],'applied')
        counts=lambda:self.db.row("select data->>'delivered',data->>'send' from campaigns where id=%s",self.campaign)
        self.assertEqual(counts(),('1','1'))
        self.assertEqual(self.post(doc).json['status'],'applied')
        self.assertEqual(counts(),('1','1'))
        self.assertEqual(self.db.single("select status from native_feedback_events where sink_id=%s and event_id=%s",self.sink,'d'*32),'applied')
