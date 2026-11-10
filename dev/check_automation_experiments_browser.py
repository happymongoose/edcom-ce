"""Responsive real-browser acceptance on owned local automation fixtures."""
import json,os,socketserver,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend

f=json.loads(Path('/results/edcom-ui-visual-fixture.json').read_text());assert f['username'].endswith('@fixture.invalid')
LocalFrontend.target=('edcom-ui-local-review',8080) if os.environ.get('EDCOM_UI_IMMUTABLE')=='1' else ('edcom-client',3000)
s=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);s.daemon_threads=True
threading.Thread(target=s.serve_forever,daemon=True).start()
out=Path('/results/edcom-experiments-browser');out.mkdir(exist_ok=True)
with sync_playwright() as p:
 b=p.chromium.launch(args=['--disable-dev-shm-usage'])
 for width in (1440,768,390):
  page=b.new_page(viewport={'width':width,'height':1000});errors=[]
  page.on('pageerror',lambda error:errors.append(str(error)))
  page.goto('http://localhost:3000/login');page.get_by_label('Email Address',exact=True).fill(f['username']);page.get_by_label('Password',exact=True).fill(f['password']);page.get_by_role('button',name='Login',exact=True).click();expect(page.locator('#workspace-main')).to_be_visible()
  login=page.request.post('http://localhost:3000/api/login',data={'username':f['username'],'password':f['password']}).json();headers={'X-Auth-UID':login['uid'],'X-Auth-Cookie':login['cookie']}
  a=page.request.post('http://localhost:3000/api/automations',headers=headers,data={'name':'Owned responsive traffic acceptance '+str(width)}).json()
  nodes=[{'id':'random','type':'split_traffic','label':'Random traffic','path_count':3,'path_a_node_id':'a','path_b_node_id':'b','path_c_node_id':'c'}]+[{'id':letter,'type':'exit','label':'Path '+letter.upper()+' exit'} for letter in 'abc']
  r=page.request.patch('http://localhost:3000/api/automations/'+a['id'],headers=headers,data={'entry':{'type':'manual'},'draft':{'nodes':nodes},'reentry':'multiple'});assert r.ok
  page.goto('http://localhost:3000/automations/'+a['id']);expect(page.get_by_role('heading',name=a['name'],exact=True)).to_be_visible();page.get_by_role('button',name='Visual preview',exact=True).click()
  if width<768:
   expect(page.get_by_text('Visual preview is available on wider screens.',exact=False)).to_be_visible()
   page.get_by_role('button',name='Edit list',exact=True).click()
   page.screenshot(path=str(out/('random-three-path-'+str(width)+'.png')),full_page=True)
   page.get_by_role('button',name='Edit details',exact=True).first.click()
   expect(page.get_by_label('Number of paths')).to_have_value('3');page.get_by_label('Number of paths').select_option('2')
  else:
   expect(page.get_by_role('region',name='Automation graph')).to_be_visible()
   page.get_by_role('button',name='Fit to view',exact=True).click()
   expect(page.get_by_text('Path C',exact=True)).to_be_visible()
   page.screenshot(path=str(out/('random-three-path-'+str(width)+'.png')),full_page=True)
   expect(page.get_by_role('region',name='Automation graph')).to_be_visible()
   page.get_by_role('button',name='Configure Split traffic',exact=True).click();expect(page.get_by_label('Number of paths')).to_have_value('3')
   page.get_by_label('Number of paths').select_option('2');page.get_by_role('button',name='Save step',exact=True).click()
  page.get_by_role('button',name='Save',exact=True).first.click();page.get_by_role('button',name='Stay in draft',exact=True).click()
  stored=page.request.get('http://localhost:3000/api/automations/'+a['id'],headers=headers).json();assert stored['draft']['nodes'][0]['path_count']==2
  page.reload();expect(page.get_by_role('heading',name=a['name'],exact=True)).to_be_visible()
  if width<768:expect(page.get_by_text('Random split across 2 paths',exact=False)).to_be_visible()
  else:
   page.get_by_role('button',name='Visual preview',exact=True).click();expect(page.get_by_text('2 random paths, equal probability',exact=True)).to_be_visible()
  condition={'id':'condition','type':'if_conditions','label':'Any automation email clicks','condition':{'mode':'all','items':[{'type':'clicked_any_automation_email'}]},'yes_node_id':'a','no_node_id':'b'}
  r=page.request.patch('http://localhost:3000/api/automations/'+a['id'],headers=headers,data={'draft':{'nodes':[condition]+nodes[1:]}});assert r.ok
  page.reload();expect(page.get_by_role('heading',name=a['name'],exact=True)).to_be_visible()
  if width<768:page.get_by_role('button',name='Edit details',exact=True).first.click()
  else:
   page.get_by_role('button',name='Visual preview',exact=True).click();page.locator('button.automation-condition-preview-node').click()
  expect(page.get_by_label('Condition',exact=True)).to_have_value('clicked_any_automation_email')
  page.get_by_label('Condition',exact=True).select_option('not_clicked_any_automation_email')
  assert page.get_by_role('button',name='Remove',exact=True).evaluate('(button)=>button.scrollWidth<=button.clientWidth+1'),'Condition removal text overflows its button'
  expect(page.get_by_text('Checks recorded link clicks in any email',exact=False)).to_be_visible()
  page.wait_for_timeout(500)
  page.screenshot(path=str(out/('any-email-condition-'+str(width)+'.png')),full_page=width<768,animations='disabled')
  if width>=768:page.get_by_role('button',name='Save step',exact=True).click()
  page.get_by_role('button',name='Save',exact=True).first.click();page.get_by_role('button',name='Stay in draft',exact=True).click()
  stored=page.request.get('http://localhost:3000/api/automations/'+a['id'],headers=headers).json();assert stored['draft']['nodes'][0]['condition']['items']==[{'type':'not_clicked_any_automation_email'}]
  assert not errors,errors
  print('PASS three paths, responsive capture, configure two paths, save, independent readback and hard reload:',width,flush=True)
  page.close()
 b.close()
s.shutdown()
