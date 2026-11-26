import copy
import unittest
import shortuuid
from test_base import TestBase
from api.automation_graph import prune_draft


def end(ident):
    return {'id':ident,'type':'exit','label':ident}


def wait(ident):
    return {'id':ident,'type':'wait_duration','label':ident,'duration':{'days':1,'hours':0,'minutes':0}}


class TestGraphReachability(unittest.TestCase):
    def ids(self, nodes, **settings):
        original={'draft':{'nodes':nodes},**settings}
        frozen=copy.deepcopy(original)
        result=prune_draft(original)
        self.assertEqual(original,frozen)
        return [node['id'] for node in result['nodes']]

    def test_active_reply_root_is_retained_and_disabled_reply_tail_is_removed(self):
        nodes=[end('main'),wait('reply'),end('reply-end'),end('orphan')]
        self.assertEqual(self.ids(nodes,stop_on_reply=True,reply_node_id='reply'),['main','reply','reply-end'])
        self.assertEqual(self.ids(nodes,stop_on_reply=False,reply_node_id='reply'),['main'])

    def test_branch_go_to_shared_continuation_and_cycles_are_retained(self):
        nodes=[{'id':'branch','type':'if_has_tag','yes_node_id':'yes','no_node_id':'no'},
               {'id':'yes','type':'go_to','target_node_id':'shared'},
               {'id':'no','type':'go_to','target_node_id':'shared'},
               wait('shared'),{'id':'loop','type':'go_to','target_node_id':'branch'},end('orphan')]
        self.assertEqual(self.ids(nodes),['branch','yes','no','shared','loop'])

    def test_traffic_paths_and_unsubscribe_terminal_follow_execution_rules(self):
        nodes=[{'id':'split','type':'split_traffic','path_count':3,'path_a_node_id':'a','path_b_node_id':'b','path_c_node_id':'c'},
               end('a'),end('b'),{'id':'c','type':'unsubscribe_contact'},wait('unused'),end('unused-end')]
        self.assertEqual(self.ids(nodes),['split','a','b','c'])

    def test_shared_reply_nodes_stay_when_normal_route_reaches_them(self):
        nodes=[{'id':'start','type':'go_to','target_node_id':'shared'},wait('reply'),wait('shared'),end('end')]
        self.assertEqual(self.ids(nodes,stop_on_reply=False),['start','shared','end'])

    def test_duplicate_ids_remain_available_for_validation_and_removed_moves_are_discarded(self):
        duplicate={'draft':{'nodes':[end('same'),end('same')]}}
        self.assertEqual(prune_draft(duplicate),duplicate['draft'])
        result=prune_draft({'draft':{'nodes':[end('main'),end('orphan')],'moves':{'main':{'action':'exit'},'orphan':{'action':'exit'}}}})
        self.assertEqual(set(result['moves']),{'main'})


class TestGraphCleanupAPI(TestBase):
    def setUp(self):
        super().setUp()
        self.cid=self.user_cookie['cid'];self.db.set_cid(self.cid);self.owned=[]
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for ident in self.owned:
            for table,key in [('automation_enrolments','automation_id'),('automations','id')]:
                self.db.execute('delete from '+table+' where cid=%s and '+key+'=%s',self.cid,ident)
        self.db.close()

    def create(self):
        doc=self.user_post('/api/automations',json={'name':'Owned graph cleanup '+shortuuid.uuid()})
        self.owned.append(doc['id'])
        return self.user_patch('/api/automations/'+doc['id'],json={
            'entry':{'type':'manual'},'reentry':'once','stop_on_reply':True,'reply_node_id':'reply',
            'draft':{'nodes':[end('main'),wait('reply'),end('reply-end'),end('orphan')]}})

    def test_create_and_save_prune_orphans_without_changing_published_workflow(self):
        doc=self.create();path='/api/automations/'+doc['id']
        self.assertEqual([n['id'] for n in doc['draft']['nodes']],['main','reply','reply-end'])
        self.user_post(path+'/publish')
        published=self.user_get(path)['published']
        self.user_patch(path,json={'stop_on_reply':False})
        saved=self.user_get(path)
        self.assertEqual([n['id'] for n in saved['draft']['nodes']],['main'])
        self.assertIsNone(saved['reply_node_id'])
        self.assertEqual(saved['published'],published)

    def test_deleting_reply_root_clears_routing_and_removes_its_remaining_tail(self):
        doc=self.create();path='/api/automations/'+doc['id']
        self.user_patch(path,json={'draft':{'nodes':[end('main'),end('reply-end')]}})
        saved=self.user_get(path)
        self.assertEqual([n['id'] for n in saved['draft']['nodes']],['main'])
        self.assertIsNone(saved['reply_node_id'])
        self.assertTrue(saved['stop_on_reply'])

    def test_legacy_saved_orphans_are_pruned_at_publication_and_impact_matches(self):
        doc=self.create();path='/api/automations/'+doc['id']
        draft=doc['draft'];draft['nodes'].append(end('legacy-orphan'))
        self.db.automations.patch(doc['id'],{'draft':draft})
        impact=self.user_get(path+'/publish-impact')
        self.assertNotIn('legacy-orphan',[n['node_id'] for n in impact['destinations']])
        self.user_post(path+'/publish');saved=self.user_get(path)
        self.assertEqual([n['id'] for n in saved['draft']['nodes']],['main','reply','reply-end'])
        self.assertEqual([n['id'] for n in saved['published']['nodes']],['main','reply','reply-end'])

    def test_occupied_removed_reply_step_still_requires_publication_resolution(self):
        doc=self.create();path='/api/automations/'+doc['id'];self.user_post(path+'/publish')
        self.db.execute('insert into automation_enrolments(id,cid,automation_id,contact_id,contact_email,data) values(%s,%s,%s,1,%s,%s)',
            shortuuid.uuid(),self.cid,doc['id'],'owned-graph@example.invalid',{'status':'ready','current_node_id':'reply'})
        self.user_patch(path,json={'stop_on_reply':False})
        response=self.simulate_post(path+'/publish',headers={'X-Auth-UID':self.user_cookie['uid'],'X-Auth-Cookie':self.user_cookie['id']})
        self.assertEqual(response.status_code,409,response.text)
        self.assertEqual(response.json['title'],'Automation publication would strand enrolments')
        saved=self.user_get(path)
        self.assertEqual(saved['published_revision'],1)
        self.assertIn('reply',[n['id'] for n in saved['published']['nodes']])
