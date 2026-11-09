"""Final visual repair assertions; local owned records, no sends or publication."""
import json,os,re,socketserver,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend
from audit_ui_visual import redact,reveal_full_page,GEOMETRY,resolve

root=Path('/results/edcom-ui-visual-repairs-final4');root.mkdir(parents=True,exist_ok=True)
f=json.loads(Path('/results/edcom-ui-visual-fixture.json').read_text());assert f['username'].endswith('@fixture.invalid')
LocalFrontend.target=('edcom-ui-local-review',8080)
s=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);s.daemon_threads=True;threading.Thread(target=s.serve_forever,daemon=True).start()
report={'screens':[],'checks':[],'javascript_errors':[]}
with sync_playwright() as p:
 b=p.chromium.launch(args=['--disable-dev-shm-usage']);contexts={}
 for role in ('administrator','customer'):
  c=b.new_context(reduced_motion='reduce');contexts[role]=c;page=c.new_page()
  page.goto('http://localhost:3000/login');page.get_by_label('Email Address',exact=True).fill(os.environ['EDCOM_UI_ADMIN_EMAIL'] if role=='administrator' else f['username']);page.get_by_label('Password',exact=True).fill(os.environ['EDCOM_UI_ADMIN_PASSWORD'] if role=='administrator' else f['password']);page.get_by_role('button',name='Login',exact=True).click();expect(page.locator('#workspace-main')).to_be_visible();page.close()
 def open_page(role,path,width,height=844):
  page=contexts[role].new_page();page.set_viewport_size({'width':width,'height':height});page.on('pageerror',lambda e:report['javascript_errors'].append(str(e)))
  page.goto('http://localhost:3000'+path);page.wait_for_load_state('networkidle');page.wait_for_timeout(300);return page
 def capture(page,role,path,state,full=True):
  if full:reveal_full_page(page)
  redact(page);name=str(len(report['screens'])+1).zfill(3)+'-'+re.sub('[^a-z0-9]+','-',state.lower())+'.png'
  page.screenshot(path=str(root/name),full_page=full);report['screens'].append({'route':path,'role':role,'width':page.viewport_size['width'],'state':state,'png':name,'geometry':page.evaluate(GEOMETRY)})
  (root/'report.json').write_text(json.dumps(report,indent=2));print(state,flush=True)
 for width in (1440,390,612):
  page=open_page('administrator','/customers',width,330 if width==612 else 844)
  page.locator('.ed-timeframe-trigger').click();popup=page.locator('.daterangepicker:visible');expect(popup).to_be_visible()
  rect=popup.bounding_box();assert rect['x']>=0 and rect['x']+rect['width']<=width+1
  apply=popup.get_by_role('button',name='Apply',exact=True);expect(apply).to_have_css('background-color','rgb(36, 87, 214)')
  capture(page,'administrator','/customers','date picker '+str(width),False)
  popup.evaluate('e=>e.scrollTop=e.scrollHeight');expect(apply).to_be_in_viewport();capture(page,'administrator','/customers','date picker lower controls '+str(width),False)
  popup.get_by_role('button',name='Cancel',exact=True).click();page.close()
 report['checks'].append('Date popup bounds, short viewport scrolling and readable Apply palette')
 for width in (1440,390):
  for path in ('/broadcasts/template?id='+f['raw_id'],'/transactional/templates/edit?id='+f['transactional_id'],'/funnels/message/edit?id='+f['message_id']+'&funnelid='+f['funnel_id']):
   page=open_page('customer',path,width)
   library=page.get_by_role('button',name='Image library…',exact=True);expect(library).to_be_enabled();library.click()
   dialog=page.get_by_role('dialog',name='Image library',exact=True);expect(dialog).to_be_visible();page.wait_for_timeout(400)
   imgs=dialog.locator('img');assert imgs.count()>0;assert imgs.evaluate_all('xs=>xs.every(x=>x.complete&&x.naturalWidth>0)')
   capture(page,'customer',path,'image library immediate '+str(width)+' '+path.split('?')[0])
   dialog.get_by_role('button',name='Cancel',exact=True).click();page.close()
 report['checks'].append('Immediate image-library availability and valid normal images in all three raw editor contexts')
 for width in (1440,390):
  page=open_page('customer','/forms/edit?id='+f['form_id'],width)
  page.locator('#TemplateEditor').get_by_role('tab',name='Settings',exact=True).click()
  headings=page.locator('#TemplateEditor .panel-heading a')
  for i in range(headings.count()):
   h=headings.nth(i)
   if h.get_attribute('aria-expanded')!='true':h.click();page.wait_for_timeout(350)
   capture(page,'customer','/forms/edit','form setting '+h.inner_text()+' '+str(width))
  page.close()
 report['checks'].append('Actual form Design settings panels expanded at desktop and phone widths')
 page=open_page('customer','/exclusion/add?id=e&name=Do%20Not%20Email&type=emails',390)
 page.locator('#supp-buttons-dropdown').click();menu=page.locator('.dropdown-menu:visible');assert menu.bounding_box()['x']>=0
 expect(page.locator('.open button.green + .dropdown-toggle')).to_have_css('background-color','rgb(27, 67, 171)')
 capture(page,'customer','/exclusion/add','exclusion Cancel menu and palette');page.close()
 report['checks'].append('Short split-button menu remains inside phone viewport with readable open colour')
 for path in ('/broadcasts/rcpt','/broadcasts/summarysettings','/funnels/message/edit'):
  page=open_page('customer',resolve({'route':path,'group':'emails'},f),390)
  if path=='/funnels/message/edit':page.locator('main .nav-tabs a').filter(has_text=re.compile('^Suppression$')).click();page.wait_for_timeout(300)
  icons=page.locator('.img_camp > span > img');assert icons.count()>0
  assert icons.evaluate_all('xs=>xs.every(x=>x.getBoundingClientRect().width>=30&&x.naturalWidth>0)')
  capture(page,'customer',path,'normal recipient icons '+path);page.close()
 report['checks'].append('Normal recipient and suppression icons retain their intended visible width')
 page=open_page('administrator','/?impersonate='+f['customer_id'],1440)
 expect(page.get_by_role('button',name='Return to administration',exact=True)).to_be_visible()
 page.goto('http://localhost:3000/broadcasts/template?id='+f['raw_id']);expect(page.get_by_role('button',name='Return to administration',exact=True)).to_be_visible()
 page.get_by_role('button',name='Return to administration',exact=True).click();expect(page.get_by_role('heading',name='Customers',exact=True)).to_be_visible();page.wait_for_timeout(1000)
 expect(page.get_by_text('You cannot access the user portal from this tab',exact=False)).to_have_count(0)
 capture(page,'administrator','/customers','clean return from impersonation');page.close()
 report['checks'].append('Return from a customer editor reaches Customers without stale access-error notification')
 assert not report['javascript_errors'];report['status']='passed';(root/'report.json').write_text(json.dumps(report,indent=2));b.close()
s.shutdown();print(json.dumps({'status':'passed','checks':len(report['checks']),'screens':len(report['screens'])}),flush=True)
