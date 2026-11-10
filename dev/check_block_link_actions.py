"""Owned unpublished LOCAL block-editor fixture; no mail or contact mutations."""
import json,os,socketserver,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend
f=json.load(open('/results/edcom-ui-visual-fixture.json'));assert f['username'].endswith('@fixture.invalid')
LocalFrontend.target=('edcom-ui-local-review',8080) if os.getenv('IMMUTABLE') else ('edcom-client',3000)
s=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);s.daemon_threads=True;threading.Thread(target=s.serve_forever,daemon=True).start()
out=Path('/results/edcom-block-tags-browser'+('-immutable' if os.getenv('IMMUTABLE') else ''));out.mkdir(exist_ok=True)
with sync_playwright() as p:
 b=p.chromium.launch(args=['--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1600,'height':1000});errors=[];failed=[]
 page.set_default_timeout(15000)
 page.on('pageerror',lambda e:errors.append(str(e)));page.on('requestfailed',lambda r:failed.append(r.url.split('?')[0]))
 page.goto('http://localhost:3000/login');page.get_by_label('Email Address',exact=True).fill(f['username']);page.get_by_label('Password',exact=True).fill(f['password']);page.get_by_role('button',name='Login',exact=True).click();expect(page.locator('#workspace-main')).to_be_visible()
 auth=page.request.post('http://localhost:3000/api/login',data={'username':f['username'],'password':f['password']}).json();headers={'X-Auth-UID':auth['uid'],'X-Auth-Cookie':auth['cookie']}
 def create(path,data):
  r=page.request.post('http://localhost:3000'+path,headers=headers,data=data);assert r.ok,(r.status,r.text()[:100]);return r.json()['id']
 auto=create('/api/automations',{'name':'Owned block link and full-width details acceptance '+str(time.time_ns())})
 content={'blocks':[{'key':'owned','text':'Owned tracked link','type':'unstyled','depth':0,'inlineStyleRanges':[],'entityRanges':[],'data':{}}],'entityMap':{}}
 email=create('/api/automations/'+auto+'/emails',{'name':'Owned block editor fixture','subject':'Owned fixture subject','type':'','parts':[{'id':'owned-text','type':'Text','content':content,'html':'<p>Owned tracked link</p>'},{'id':'owned-image','type':'Image','src':'http://localhost:3000/img/dnd/placeholder_image.png','alt':'Owned normal image','link':'https://example.com/image','html':'<img src="http://localhost:3000/img/dnd/placeholder_image.png">'},{'id':'owned-button','type':'Button','text':'Owned button','link':'https://example.com/button','html':'<a href="https://example.com/button">Owned button</a>'}],'bodyStyle':{'version':3},'fromname':'Owned fixture','returnpath':'sender@fixture.invalid','fromemail':'sender@fixture.invalid'})
 path='/automations/'+auto+'/emails/'+email
 page.goto('http://localhost:3000'+path)
 editor=page.locator('.public-DraftEditor-content').first;expect(editor).to_be_visible();editor.click();page.keyboard.press('Control+a')
 page.get_by_role('button',name='Add or edit link',exact=True).filter(visible=True).first.click()
 dialog=page.locator('.ed-block-link-modal');expect(dialog.get_by_label('Tags to add on click')).to_be_visible()
 dialog.locator('#url').fill('https://example.com/owned-block');dialog.get_by_label('Tags to add on click').fill('VIP, interested');dialog.get_by_label('Tags to remove on click').fill('pending')
 dialog.get_by_role('button',name='OK',exact=True).click()
 anchor=page.locator('.classic-text-content a[href="https://example.com/owned-block"]');expect(anchor).to_have_attribute('data-edcom-add-tags','["vip","interested"]')
 page.get_by_role('tab',name='Email details',exact=True).click();expect(editor).not_to_be_visible();expect(page.locator('#subject')).to_be_visible()
 for width in (1600,1366,768,390):
  page.set_viewport_size({'width':width,'height':844});rect=page.locator('.ed-studio-details').bounding_box();subject=page.locator('#subject').bounding_box()
  assert rect['width']>width*.60,(width,rect);assert subject['width']>width*.45,(width,subject)
  page.screenshot(path=str(out/('details-'+str(width)+'.png')),full_page=True)
  print('PASS full-width details and subject',width,round(rect['width']),round(subject['width']),flush=True)
 page.set_viewport_size({'width':1366,'height':844});page.get_by_role('tab',name='Write',exact=True).click();expect(anchor).to_have_attribute('data-edcom-remove-tags','["pending"]')
 editor.click();page.keyboard.press('Control+a');page.get_by_role('button',name='Add or edit link',exact=True).filter(visible=True).first.click();expect(dialog.get_by_label('Tags to add on click')).to_have_value('vip, interested')
 dialog.get_by_label('Tags to remove on click').fill('vip');dialog.get_by_role('button',name='OK',exact=True).click();expect(dialog.get_by_role('alert')).to_contain_text('both added and removed')
 dialog.get_by_label('Tags to remove on click').fill('pending')
 for width,height in ((1366,768),(390,612)):
  page.set_viewport_size({'width':width,'height':height});dialog.get_by_role('button',name='OK',exact=True).scroll_into_view_if_needed();expect(dialog.get_by_role('button',name='OK',exact=True)).to_be_in_viewport();page.screenshot(path=str(out/('link-'+str(width)+'.png')),full_page=True)
 dialog.get_by_role('button',name='OK',exact=True).click();page.set_viewport_size({'width':1366,'height':844})
 # Image and button links use the same dialog and must compile the same rules.
 for target in ('owned-image','owned-button'):
  page.get_by_role('tab',name='Compose',exact=True).click()
  if target=='owned-image':page.get_by_alt_text('Owned normal image',exact=True).click()
  else:
   target_button=page.get_by_text('Owned button',exact=True).filter(visible=True);target_button.evaluate('el=>el.scrollIntoView({block:"center"})');target_button.click()
  page.get_by_role('button',name='Add or edit link',exact=True).filter(visible=True).first.click()
  dialog.get_by_label('Tags to remove on click').fill('')
  # Tag names follow existing EDCOM rules, which do not accept hyphens.
  dialog.get_by_label('Tags to add on click').fill(target.replace('-',' ')+' clicked')
  dialog.get_by_role('button',name='OK',exact=True).click();expect(dialog).not_to_be_visible();print('PASS image/button rule edit',target,flush=True)
 page.get_by_role('button',name='Save',exact=True).click();expect(page.get_by_text('All changes saved',exact=True)).to_be_visible()
 r=page.request.get('http://localhost:3000/api/studio/automations/'+auto+'/emails/'+email,headers=headers);assert r.ok;stored=r.json();assert stored['parts'][0]['content']['entityMap']['0']['data']['addTags']==['vip','interested'];assert 'data-edcom-add-tags' in stored['parts'][0]['html'];assert stored['parts'][1]['addTags']==['owned image clicked'];assert stored['parts'][2]['addTags']==['owned button clicked'];assert all('data-edcom-add-tags' in part['html'] for part in stored['parts'])
 page.reload();expect(page.locator('.public-DraftEditor-content').first).to_be_visible();expect(page.locator('.classic-text-content a[href="https://example.com/owned-block"]')).to_have_attribute('data-edcom-add-tags','["vip","interested"]')
 workflow=page.request.get('http://localhost:3000/api/automations/'+auto,headers=headers).json();assert not workflow.get('published')
 assert not errors,errors
 print('PASS text/image/button link edits, validation, tab preservation, save/API readback/hard reload; unpublished fixture; errors=',errors,'failed requests=',failed,flush=True)
 (out/'report.json').write_text(json.dumps({'automation_id':auto,'email_id':email,'console_errors':errors,'failed_requests':failed,'unpublished':True},indent=2));b.close()
s.shutdown()
