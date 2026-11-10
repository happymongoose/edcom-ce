"""Save/readback of link actions in every classic editor; no email dispatch."""
import json,os,socketserver,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend

f=json.loads(Path('/results/edcom-ui-visual-fixture.json').read_text());assert f['username'].endswith('@fixture.invalid')
LocalFrontend.target=('edcom-ui-local-review',8080) if os.environ.get('EDCOM_UI_IMMUTABLE')=='1' else ('edcom-client',3000)
s=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);s.daemon_threads=True;threading.Thread(target=s.serve_forever,daemon=True).start()
with sync_playwright() as p:
 b=p.chromium.launch(args=['--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':1000});errors=[]
 page.on('pageerror',lambda error:errors.append(str(error)))
 page.goto('http://localhost:3000/login');page.get_by_label('Email Address',exact=True).fill(f['username']);page.get_by_label('Password',exact=True).fill(f['password']);page.get_by_role('button',name='Login',exact=True).click();expect(page.locator('#workspace-main')).to_be_visible()
 login=page.request.post('http://localhost:3000/api/login',data={'username':f['username'],'password':f['password']}).json();headers={'X-Auth-UID':login['uid'],'X-Auth-Cookie':login['cookie']}
 def create(path,data):
  r=page.request.post('http://localhost:3000'+path,headers=headers,data=data);assert r.ok,(path,r.status,r.text()[:200]);return r.json()['id']
 common={'name':'Owned classic action editor '+str(time.time_ns()),'type':'wysiwyg','initialize':False,'rawText':'<p>Owned action editor fixture</p>','preheader':'','parts':[],'bodyStyle':{},'subject':'Owned action fixture','fromname':'Owned fixture','fromemail':'sender@fixture.invalid','returnpath':'sender@fixture.invalid','replyto':'reply@fixture.invalid','tag':'owned'}
 txn=create('/api/transactional/templates',common)
 auto=create('/api/automations/'+f['automation_id']+'/emails',{k:v for k,v in common.items() if k not in ('initialize','tag')})
 funnel=create('/api/funnels',{'name':'Owned inactive classic editor fixture','type':'tags','active':False,'messages':[]})
 message=create('/api/messages',{**common,'funnel':funnel,'supplists':[],'supptags':[],'suppsegs':[],'openaddtags':[],'openremtags':[],'clickaddtags':[],'clickremtags':[],'sendaddtags':[],'sendremtags':[],'days':[True]*7,'dayoffset':0,'who':'all'})
 r=page.request.patch('http://localhost:3000/api/funnels/'+funnel,headers=headers,data={'messages':[{'id':message,'whennum':1,'whentype':'days','whentime':'','unpublished':True,'fromname':common['fromname'],'fromemail':common['fromemail'],'replyto':common['replyto'],'returnpath':common['returnpath'],'msgroute':''}]});assert r.ok
 cases=[('bulk','/broadcasts/template?id='+f['visual_id'],'/api/broadcasts/'+f['visual_id']),('funnel','/funnels/message/edit?id='+message+'&funnelid='+funnel,'/api/messages/'+message),('automation','/automations/'+f['automation_id']+'/emails/'+auto,'/api/studio/automations/'+f['automation_id']+'/emails/'+auto),('transactional','/transactional/templates/edit?id='+txn,'/api/transactional/templates/'+txn)]
 Path('/results/edcom-editor-action-cases.json').write_text(json.dumps(cases))
 for kind,route,api in cases:
  label='Owned '+kind+' action '+str(time.time_ns())
  page.goto('http://localhost:3000'+route);frame=page.frame_locator('iframe[title="Email visual editor"]');expect(frame.locator('.note-editable')).to_be_visible()
  page.locator('iframe[title="Email visual editor"]').scroll_into_view_if_needed()
  frame.locator('.note-editable').click();page.keyboard.press('Control+k');frame.locator('.note-link-text').fill(label)
  frame.locator('.note-link-url').fill('https://example.com/'+kind);frame.locator('#edcom-link-add').fill(kind+' clicked');frame.locator('#edcom-link-remove').fill(kind+' pending');frame.locator('.note-link-btn').click()
  anchor=frame.locator('.note-editable a',has_text=label);expect(anchor).to_have_attribute('data-edcom-add-tags',json.dumps([kind+' clicked'],separators=(',',':')))
  if kind=='funnel':
   page.locator('#funnel-message-edit-buttons-dropdown').click();page.get_by_role('menuitem',name='Save and Exit',exact=True).click()
  elif kind=='transactional':page.get_by_role('button',name='Save and Close',exact=True).first.click()
  elif kind=='automation':page.get_by_role('button',name='Save',exact=True).click()
  else:page.wait_for_timeout(3000)
  deadline=time.monotonic()+10
  while True:
   r=page.request.get('http://localhost:3000'+api,headers=headers);assert r.ok
   raw=r.json()['rawText']
   if kind+' clicked' in raw and kind+' pending' in raw:break
   assert time.monotonic()<deadline,'Saved link actions missing: '+kind
   page.wait_for_timeout(200)
  page.goto('http://localhost:3000'+route);expect(frame.locator('.note-editable')).to_be_visible()
  expect(anchor).to_have_attribute('data-edcom-remove-tags',json.dumps([kind+' pending'],separators=(',',':')))
  print('PASS actual classic link dialog, add/remove attributes, save, independent API readback and reload:',kind,flush=True)
 assert not errors,errors
 b.close()
s.shutdown()
