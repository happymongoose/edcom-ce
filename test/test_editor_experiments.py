"""Disposable real-database execution and tracked-link controls for editor additions."""
import json,re,unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import falcon
import test_automation_execution as execution_fixtures
import test_automation_email_events as event_fixtures
from api import automation_traffic,automations,link_tag_actions
from api.shared.utils import raw_to_html
from api.shared.db import DB

class TestRandomTraffic(unittest.TestCase):
    def setUp(self):
        self.f=execution_fixtures.TestAutomationExecution();self.f.setUp();self.owned=[]
    def tearDown(self):
        if self.owned:self.f.cleanup(*self.owned)
        self.f.tearDown()
    def split(self,count=2):
        node={'id':'split','type':'split_traffic','label':'Random traffic','path_count':count,
            'path_a_node_id':'end_a','path_b_node_id':'end_b'}
        if count==3:node['path_c_node_id']='end_c'
        nodes=[node]+[{'id':'end_'+letter,'type':'exit','label':'Exit '+letter} for letter in 'abc'[:count]]
        a=self.f.create_automation(nodes=nodes,reentry='multiple');self.owned.append(a['id']);return a,node
    def test_fresh_random_choice_on_each_reentry_including_same_path_again(self):
        a,_=self.split();email,_=self.f.create_contact();choices=[]
        with patch('api.automation_traffic.secrets.randbelow',side_effect=[1,1,0]) as rng:
            for _ in range(3):
                e=self.f.enrol(a['id'],email);response=self.f.run_next(a['id'],e['id'])
                self.assertEqual(response.status_code,200,response.text)
                choices.append(response.json['step_run']['path_index'])
                self.assertIsNone(response.json['enrolment']['traffic_split_choice'])
                self.assertEqual(self.f.run_next(a['id'],e['id']).status_code,200)
        self.assertEqual(choices,[1,1,0]);self.assertEqual([call.args for call in rng.call_args_list],[(2,)]*3)
    def test_three_paths_use_three_equally_available_random_outcomes(self):
        a,_=self.split(3);email,_=self.f.create_contact()
        with patch('api.automation_traffic.secrets.randbelow',side_effect=[2,0,1]) as rng:
            for index in (2,0,1):
                e=self.f.enrol(a['id'],email);r=self.f.run_next(a['id'],e['id']);self.assertEqual(r.status_code,200,r.text)
                self.assertEqual(r.json['enrolment']['current_node_id'],'end_'+'abc'[index])
                self.f.run_next(a['id'],e['id'])
        self.assertTrue(all(call.args==(3,) for call in rng.call_args_list))
    def claimed(self):
        a,node=self.split();email,_=self.f.create_contact();e=self.f.enrol(a['id'],email)
        self.f.db.execute('update automation_enrolments set data=data||%s where id=%s',{'claim_token':'owned-claim'},e['id'])
        return a,node,e
    def choose(self,a,node,e,db=None,token='owned-claim'):
        return automation_traffic.assign(db or self.f.db,self.f.user_cookie['cid'],a['id'],a['published_revision'],node,e['id'],token)
    def test_retry_reuses_choice_and_stale_claim_cannot_reroll(self):
        a,node,e=self.claimed()
        with patch('api.automation_traffic.secrets.randbelow',return_value=1) as rng:
            self.assertEqual(self.choose(a,node,e),(1,'end_b'))
            self.assertEqual(self.choose(a,node,e),(1,'end_b'));self.assertEqual(rng.call_count,1)
            with self.assertRaises(falcon.HTTPConflict):self.choose(a,node,e,token='wrong-claim')
            self.assertEqual(rng.call_count,1)
    def test_concurrent_attempts_observe_one_saved_choice(self):
        a,node,e=self.claimed()
        def choose():
            db=DB()
            try:return self.choose(a,node,e,db=db)
            finally:db.close()
        with patch('api.automation_traffic.secrets.randbelow',return_value=1) as rng:
            with ThreadPoolExecutor(max_workers=2) as workers:
                results=list(workers.map(lambda _:choose(),range(2)))
            self.assertEqual(results,[(1,'end_b')]*2);self.assertEqual(rng.call_count,1)
    def test_assignment_participates_in_callers_rollback(self):
        a,node,e=self.claimed()
        with patch('api.automation_traffic.secrets.randbelow',side_effect=[1,0]):
            with self.assertRaises(RuntimeError):
                with self.f.db.transaction():
                    self.choose(a,node,e);raise RuntimeError('isolated rollback')
            self.assertEqual(self.choose(a,node,e),(0,'end_a'))
    def test_corrupt_saved_choice_is_rejected_without_reroll(self):
        a,node,e=self.claimed()
        for pending in (['invalid'],{'node_id':'split','revision':a['published_revision'],'paths':['end_a','end_b'],'path_index':True}):
            self.f.db.execute('update automation_enrolments set data=data||%s where id=%s',{'traffic_split_choice':pending},e['id'])
            with patch('api.automation_traffic.secrets.randbelow') as rng:
                with self.assertRaises(falcon.HTTPBadRequest):self.choose(a,node,e)
                rng.assert_not_called()
    def test_split_rejects_invalid_counts_duplicate_missing_and_self_targets(self):
        for patch_node in ({'path_count':True},{'path_count':4},{'path_count':1},
            {'path_b_node_id':'end_a'},{'path_a_node_id':'split'},{'path_b_node_id':''},
            {'path_c_node_id':'unexpected'}):
            node={'id':'split','path_count':2,'path_a_node_id':'end_a','path_b_node_id':'end_b',**patch_node}
            with self.subTest(node=node),self.assertRaises(falcon.HTTPBadRequest):automation_traffic.paths(node)
    def test_any_click_conditions_publish_and_are_current_enrolment_scoped(self):
        for kind in ('clicked_any_automation_email','not_clicked_any_automation_email'):
            a=self.f.create_compound_condition_automation(items=[{'type':kind}],reentry='multiple');self.owned.append(a['id'])
            email,contact=self.f.create_contact();e=self.f.enrol(a['id'],email);cid=self.f.user_cookie['cid']
            def evaluate():return automations._evaluate_automation_condition_item(self.f.db,cid,a['id'],e['id'],contact,{'type':kind},0)['result']
            self.assertEqual(evaluate(),kind.startswith('not_'))
            self.f.insert_open_event(a['id'],e['id'],contact,email,'opened-only',event_type='open')
            self.assertEqual(evaluate(),kind.startswith('not_'))
            self.f.insert_open_event(a['id'],e['id'],contact,email,'any-email',event_type='click')
            self.assertEqual(evaluate(),not kind.startswith('not_'))
            self.assertEqual(automations._evaluate_automation_condition_item(self.f.db,cid,a['id'],'different-enrolment',contact,{'type':kind},0)['result'],kind.startswith('not_'))
            self.assertEqual(automations._evaluate_automation_condition_item(self.f.db,cid,'different-automation',e['id'],contact,{'type':kind},0)['result'],kind.startswith('not_'))
            self.assertEqual(automations._evaluate_automation_condition_item(self.f.db,cid,a['id'],e['id'],contact+10000,{'type':kind},0)['result'],kind.startswith('not_'))

class TestLinkTagActions(unittest.TestCase):
    def setUp(self):
        self.f=event_fixtures.TestAutomationEmailEvents();self.f.setUp()
        self.email,self.contact=self.f.create_contact();self.send=self.f.create_automation_send_step_run(self.contact,self.email)
        self.tracking=self.f.create_mailgun_tracking();self.cid=self.f.user_cookie['cid']
    def tearDown(self):self.f.tearDown()
    def compile(self,add=None,remove=None,send_id=None,url='https://example.com/offer'):
        attrs=''
        if add is not None:attrs+=" data-edcom-add-tags='"+json.dumps(add)+"'"
        if remove is not None:attrs+=" data-edcom-remove-tags='"+json.dumps(remove)+"'"
        html,links=raw_to_html(self.f.db,self.cid,'<a href="'+url+'"'+attrs+'>Offer</a>','',send_id or self.send['step_run_id'],True,False)
        link=re.search(r'&l=([^&"<>]+)',html).group(1);self.f.created_link_ids.append(link)
        return link,html,links
    def values(self):return [row[0] for row in self.f.db.execute(f'select value from contacts."contact_values_{self.cid}" where contact_id=%s and type=\'tag\' order by value',self.contact)]
    def test_compiled_click_adds_removes_and_records_automation_event(self):
        from api.shared.contacts import update_tags
        update_tags(self.f.db,self.cid,[self.email],['old tag'],[])
        link,html,links=self.compile(['new tag'],['old tag'])
        self.assertNotIn('data-edcom-',html);self.assertEqual(links,['https://example.com/offer'])
        response=self.f.track('click',self.send['step_run_id'],self.email,self.tracking,link)
        self.assertEqual(response.status_code,301,response.text);self.assertEqual(response.headers['location'],'https://example.com/offer')
        self.assertIn('new tag',self.values());self.assertNotIn('old tag',self.values())
        self.assertEqual(len(self.f.event_rows(self.send['step_run_id'])),2)
        again=self.f.track('click',self.send['step_run_id'],self.email,self.tracking,link)
        self.assertEqual(again.status_code,301);self.assertEqual(self.values().count('new tag'),1)
    def test_changed_rules_get_new_ids_and_sent_rules_are_immutable(self):
        first,_,_=self.compile(['first']);second,_,_=self.compile(['second']);same,_,_=self.compile(['first']);plain,_,_=self.compile()
        self.assertNotEqual(first,second);self.assertEqual(first,same);self.assertNotEqual(first,plain)
        self.assertEqual(self.f.db.single('select actions from link_tag_actions where link_id=%s',first),{'add':['first'],'remove':[]})
        self.assertEqual(self.f.db.single('select index from links where id=%s',first),0)
    def test_wrong_message_provider_contact_and_untracked_links_cannot_apply(self):
        link,_,_=self.compile(['guarded'])
        for message,recipient,sender in [('another-message',self.email,self.cid),(self.send['step_run_id'],self.email,'foreign-provider'),(self.send['step_run_id'],'missing@fixture.invalid',self.cid)]:
            self.assertFalse(link_tag_actions.apply(self.f.db,message,link,recipient,sender))
        self.f.db.execute('update links set track=false where id=%s',link)
        self.assertFalse(link_tag_actions.apply(self.f.db,self.send['step_run_id'],link,self.email,self.cid));self.assertNotIn('guarded',self.values())
    def test_automation_link_cannot_mutate_another_contact_or_unsent_step(self):
        other,other_id=self.f.create_contact();link,_,_=self.compile(['guarded'])
        self.assertFalse(link_tag_actions.apply(self.f.db,self.send['step_run_id'],link,other,self.cid))
        self.f.db.execute('update automation_step_runs set data=data||%s where id=%s',{'sent':False},self.send['step_run_id'])
        self.assertFalse(link_tag_actions.apply(self.f.db,self.send['step_run_id'],link,self.email,self.cid))
        self.assertNotIn('guarded',self.values())
    def test_native_click_feedback_applies_once_and_preserves_consent(self):
        link,_,_=self.compile(['native clicked'])
        sink,key=self.f.create_sink()
        event={'t':'click','c':self.send['step_run_id'],'e':self.email,'l':link,'s':'fixture-settings','i':'127.0.0.1','k':sink,'ts':0}
        for _ in range(2):
            r=self.f.simulate_post('/api/events/'+sink,json={'accesskey':key,'events':[event],'statevents':[]})
            self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.values().count('native clicked'),1)
        self.assertEqual(len(self.f.event_rows(self.send['step_run_id'])),2)
        self.assertFalse(self.f.db.single('select unsubscribed from unsublogs where cid=%s and email=%s',self.cid,self.email))
    def test_open_preview_and_plain_links_have_no_actions(self):
        link,_,_=self.compile(['only clicked'])
        self.assertEqual(self.f.track('open',self.send['step_run_id'],self.email,self.tracking,link).status_code,200)
        self.assertNotIn('only clicked',self.values())
        before=self.f.db.single('select count(*) from link_tag_actions')
        html,links=raw_to_html(self.f.db,self.cid,'<a href="https://example.com" data-edcom-add-tags=\'["preview"]\'>Preview</a>','',self.send['step_run_id'],True,True)
        self.assertEqual(self.f.db.single('select count(*) from link_tag_actions'),before)
        self.assertNotIn('data-edcom-',html)
        self.assertFalse(link_tag_actions.apply(self.f.db,'test',link,self.email,self.cid))
    def test_transactional_compiled_identity_survives_statistical_canonicalization(self):
        import shortuuid
        from api.shared.utils import create_txnid
        tag=shortuuid.uuid();self.f.db.execute('insert into txntags(id,cid,tag) values(%s,%s,%s)',tag,self.cid,'owned link actions')
        try:
            from api.shared.contacts import update_tags
            update_tags(self.f.db,self.cid,[self.email],['old'],[])
            send_id=create_txnid(tag);link,_,_=self.compile(['transactional clicked'],['old'],send_id=send_id)
            self.assertEqual(self.f.track('click',send_id,self.email,self.tracking,link).status_code,301)
            self.assertIn('transactional clicked',self.values())
            self.assertNotIn('old',self.values())
        finally:self.f.db.execute('delete from txntags where id=%s',tag)
    def test_funnel_and_bulk_provider_clicks_add_and_remove_tags(self):
        import shortuuid
        from api.shared.contacts import update_tags
        for table,label in (('campaigns','bulk'),('messages','funnel')):
            identity=shortuuid.uuid()
            self.f.db.execute('insert into '+table+'(id,cid,data) values(%s,%s,%s)',identity,self.cid,{'name':'Owned '+label+' link actions','archived':False})
            try:
                update_tags(self.f.db,self.cid,[self.email],['old'],[])
                link,_,_=self.compile([label+' clicked'],['old'],send_id=identity)
                for _ in range(2):self.assertEqual(self.f.track('click',identity,self.email,self.tracking,link).status_code,301)
                self.assertEqual(self.values().count(label+' clicked'),1);self.assertNotIn('old',self.values())
            finally:self.f.db.execute('delete from '+table+' where id=%s',identity)
    def test_malformed_duplicate_and_encoded_metadata_are_bounded(self):
        for anchor in ('<a href="https://example.com" data-edcom-add-tags="bad">',
            '<a href="https://example.com" data-edcom-add-tags=\'["a"]\' data-edcom-add-tags=\'["b"]\'>'):
            with self.subTest(anchor=anchor),self.assertRaises(falcon.HTTPBadRequest):link_tag_actions.actions_from_anchor(anchor)
        self.assertEqual(link_tag_actions.actions_from_anchor('<a href="https://example.com" data-edcom-add-tags="[&quot;VIP&quot;]">'),{'add':['vip'],'remove':[]})
    def test_invalid_or_untracked_action_configuration_fails_before_send(self):
        for add,remove in [(['both'],['both']),(['bad<script>'],[]),(['x'*129],[]),(['x']*21,[]),({'not':'a list'},[])]:
            with self.subTest(add=add),self.assertRaises(falcon.HTTPBadRequest):self.compile(add,remove)
        with self.assertRaises(falcon.HTTPBadRequest):self.compile(['x'],url='{{!!notrack|https://example.com}}')
        with self.assertRaises(falcon.HTTPBadRequest):self.compile(['x'],url='{{!!unsublink}}')
