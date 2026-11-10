"""Real database clone ownership, graph identity and atomicity controls."""
import copy,shortuuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from test_base import TestBase
from api.shared.db import DB

class TestAutomationClone(TestBase):
 def setUp(self):
  super().setUp();self.ids=[];self.cid=self.user_cookie['cid']
  self.headers={'X-Auth-UID':self.user_cookie['uid'],'X-Auth-Cookie':self.user_cookie['id']}
 def tearDown(self):
  if self.ids:
   self.db.execute('delete from automation_emails where automation_id=any(%s)',self.ids)
   self.db.execute('delete from automations where id=any(%s)',self.ids)
  super().tearDown()
 def source(self,name=None):
  a=self.user_post('/api/automations',json={'name':name or 'Clone '+shortuuid.uuid()});self.ids.append(a['id'])
  email=self.user_post('/api/automations/'+a['id']+'/emails',json={'name':'Owned email','subject':'Original','type':'raw','rawText':'<p>Saved original</p>'})
  nodes=[{'id':'send','type':'send_email','label':'Send','automation_email_id':email['id']},
   {'id':'condition','type':'if_conditions','label':'Check','condition':{'mode':'all','items':[{'type':'opened_email','automation_email_id':email['id']}]},'yes_node_id':'end','no_node_id':'end'},
   {'id':'again','type':'enrol_automation','label':'Self','automation_id':a['id']},
   {'id':'end','type':'exit','label':'End'}]
  data={'entry':{'type':'manual'},'reentry':'multiple','exit_rules':[{'type':'has_tag','tags':['done']}],
   'draft':{'nodes':nodes,'moves':{'old':{'action':'exit','published_revision':4,'placement':{'type':'before','anchor_node_id':'send'}}}},
   'status':'published','published_at':'2026-11-09T00:00:00Z','published':{'nodes':[]},'enrolled_count':23,'completed_count':12,'revision':4,'email_drafts_enabled':True,'claim_token':'must-not-copy'}
  self.db.execute('update automations set data=data||%s where id=%s',data,a['id'])
  self.db.execute('insert into automation_email_drafts(cid,automation_id,email_id,data) values(%s,%s,%s,%s)',self.cid,a['id'],email['id'],{'name':'Owned draft email','subject':'Latest saved draft','type':'raw','rawText':'<a href="https://example.invalid/owned" data-edcom-add-tags=\'["owned"]\'>Owned</a>'})
  return a['id'],email['id'],nodes
 def clone(self,id):
  r=self.simulate_post('/api/automations/'+id+'/duplicate',headers=self.headers)
  if r.status_code==201:self.ids.append(r.json['id'])
  return r
 def test_latest_workflow_and_emails_are_independent_unpublished_copy(self):
  source,email,nodes=self.source();before=self.db.single('select data from automations where id=%s',source)
  r=self.clone(source);self.assertEqual(r.status_code,201,r.text);cloned=r.json
  self.assertNotEqual(cloned['id'],source);self.assertEqual(cloned['cid'],self.cid);self.assertEqual(cloned['status'],'draft')
  self.assertEqual(cloned['reentry'],'multiple');self.assertEqual(cloned['entry'],{'type':'manual'});self.assertEqual(cloned['exit_rules'],before['exit_rules'])
  for key in ('published','published_at','enrolled_count','completed_count','claim_token','revision','nodes'):
   self.assertNotIn(key,cloned)
  self.assertNotIn('moves',cloned['draft'])
  copied=self.db.row('select id,data from automation_emails where cid=%s and automation_id=%s',self.cid,cloned['id'])
  self.assertNotEqual(copied[0],email);self.assertEqual(copied[1]['subject'],'Latest saved draft');self.assertIn('data-edcom-add-tags',copied[1]['rawText'])
  self.assertEqual(cloned['draft']['nodes'][0]['automation_email_id'],copied[0])
  self.assertEqual(cloned['draft']['nodes'][1]['condition']['items'][0]['automation_email_id'],copied[0])
  self.assertEqual(cloned['draft']['nodes'][2]['automation_id'],cloned['id'])
  self.assertEqual(cloned['draft']['nodes'][1]['yes_node_id'],'end')
  for table in ('automation_enrolments','automation_step_runs','automation_email_events','automation_subject_tests','automation_email_publications','automation_email_drafts'):
   self.assertEqual(self.db.single('select count(*) from '+table+' where automation_id=%s',cloned['id']),0)
  self.assertEqual(self.db.single('select data from automations where id=%s',source),before)
  self.db.execute('update automation_emails set data=data||%s where id=%s',{'rawText':'Changed copy'},copied[0])
  self.assertEqual(self.db.single("select data->>'rawText' from automation_emails where id=%s",email),'<p>Saved original</p>')
 def test_empty_and_legacy_workflows_names_and_concurrent_clones(self):
  a=self.user_post('/api/automations',json={'name':'X'*1024});self.ids.append(a['id'])
  with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:self.clone(a['id']),range(2)))
  self.assertTrue(all(r.status_code==201 for r in results),[r.text for r in results]);self.assertEqual(len({r.json['name'] for r in results}),2)
  for r in results:self.assertLessEqual(len(r.json['name']),1024);self.assertEqual(r.json['draft'],{'nodes':[]})
  self.db.execute('update automations set data=data||%s where id=%s',{'nodes':[{'id':'exit','type':'exit','label':'Legacy end'}]},a['id'])
  r=self.clone(a['id']);self.assertEqual(r.json['draft']['nodes'][0]['id'],'exit')
 def test_missing_or_cross_account_source_and_unimpersonated_admin_are_denied(self):
  id=shortuuid.uuid();self.ids.append(id)
  self.db.execute('insert into automations(id,cid,data) values(%s,%s,%s)',id,self.admin_cookie['cid'],{'name':'Foreign'})
  for target in (id,shortuuid.uuid()):self.assertEqual(self.clone(target).status_code,403)
  r=self.simulate_post('/api/automations/'+id+'/duplicate',headers={'X-Auth-UID':self.admin_cookie['uid'],'X-Auth-Cookie':self.admin_cookie['id']})
  self.assertEqual(r.status_code,401)
 def test_foreign_or_missing_email_reference_rolls_back_all_copies(self):
  source,email,nodes=self.source();nodes[0]['automation_email_id']='foreign-email'
  self.db.execute('update automations set data=data||%s where id=%s',{'draft':{'nodes':nodes}},source)
  before=self.db.single('select count(*) from automations where cid=%s',self.cid)
  r=self.clone(source);self.assertEqual(r.status_code,409,r.text)
  self.assertEqual(self.db.single('select count(*) from automations where cid=%s',self.cid),before)
 def test_email_insert_failure_rolls_back_automation_and_keeps_source(self):
  source,_,_=self.source();before=self.db.single('select count(*) from automations where cid=%s',self.cid)
  original=DB.execute
  def execute(db,sql,*args,**kwargs):
   if sql.startswith('insert into automation_emails(id,cid,automation_id,data)'):raise RuntimeError('Isolated copy failure')
   return original(db,sql,*args,**kwargs)
  with patch.object(DB,'execute',execute):r=self.clone(source)
  self.assertEqual(r.status_code,500)
  self.assertEqual(self.db.single('select count(*) from automations where cid=%s',self.cid),before)
