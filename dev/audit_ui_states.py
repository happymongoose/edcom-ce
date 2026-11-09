"""Read-only visual component states on owned local records; never confirms actions."""
import argparse,json,os,re,socketserver,threading
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend
from audit_ui_routes import inventory
from audit_ui_visual import resolve,redact,GEOMETRY,server_visual_fixture,safe_error,reveal_full_page

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--fixture',type=Path,required=True);ap.add_argument('--results',type=Path,required=True);ap.add_argument('--service',default='edcom-client');ap.add_argument('--port',type=int,default=3000);ap.add_argument('--only',default='');ap.add_argument('--widths',default='1440,390');args=ap.parse_args()
 f=json.loads(args.fixture.read_text());assert f['username'].endswith('@fixture.invalid');args.results.mkdir(parents=True,exist_ok=True)
 LocalFrontend.target=(args.service,args.port);server=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);server.daemon_threads=True;threading.Thread(target=server.serve_forever,daemon=True).start()
 report={'source':args.service,'screens':[],'errors':[],'backup_fixture':'Read-only synthetic available dashboard; all actions disabled. Actual unavailable service is covered by route captures.'};rows=inventory(Path('/workspace'))
 wanted={'/frontends/edit','/backups','/forms/edit','/funnels/message/edit','/broadcasts/template','/transactional/templates/edit','/automations/:id','/automations/:automation_id/emails/:email_id','/images','/customers','/broadcasts/review','/contacts/find','/emaildelivery','/servers/stats','/policies/servers/edit','/contacts/add','/exclusion/add','/segments/edit','/smtprelays/edit','/formtemplates/edit','/gallerytemplates/edit'}
 with sync_playwright() as p:
  browser=p.chromium.launch(args=['--disable-dev-shm-usage']);contexts={}
  for role in ('administrator','customer'):
   ctx=browser.new_context(reduced_motion='reduce');contexts[role]=ctx
   ctx.route('**/*',lambda r:r.abort() if urlsplit(r.request.url).hostname not in ('localhost','127.0.0.1') and urlsplit(r.request.url).scheme in ('http','https') else r.continue_())
   page=ctx.new_page();page.goto('http://localhost:3000/login');page.get_by_label('Email Address',exact=True).fill(os.environ['EDCOM_UI_ADMIN_EMAIL'] if role=='administrator' else f['username']);page.get_by_label('Password',exact=True).fill(os.environ['EDCOM_UI_ADMIN_PASSWORD'] if role=='administrator' else f['password']);page.get_by_role('button',name='Login',exact=True).click();expect(page.locator('#workspace-main')).to_be_visible(timeout=60000);page.close()
  def capture(page,row,width,state):
   reveal_full_page(page);redact(page);ident=str(len(report['screens'])+1).zfill(3)+'-'+re.sub('[^a-z0-9]+','-',row['route'].lower()).strip('-')+'-'+str(width)+'-'+re.sub('[^a-z0-9]+','-',state.lower())[:60]
   item={**row,'role':role,'width':width,'state':state,'png':ident+'.png','geometry':page.evaluate(GEOMETRY)};page.screenshot(path=str(args.results/item['png']),full_page=True);report['screens'].append(item);(args.results/'report.json').write_text(json.dumps(report,indent=2));print(row['route'],width,state,flush=True)
  for row in rows:
   if row['route'] not in wanted:continue
   if args.only and row['route'] not in args.only.split(','):continue
   role='administrator' if row['group'] in {'administration','delivery settings','operational reporting'} else 'customer'
   for width in map(int,args.widths.split(',')):
    page=contexts[role].new_page();page.set_viewport_size({'width':width,'height':1000 if width==1440 else 844});server_visual_fixture(page,row)
    if row['route']=='/backups':
     backup={'eligible':False,'environment':'Visual fixture only','installation_id':'visual-fixture','health':{},'local_free_bytes':100000000000,'settings':{'revision':1,'budgets':{'nightly':10000000000,'pre-update':10000000000},'retention':{'daily':7,'weekly':4,'monthly':3,'pre_update':2},'calendar':'02:00 Europe/London','schedule_enabled':False,'deletion_enabled':False},'connection':{'connected':False,'app_configured':False},'inventory':{'refreshed_at':'2026-11-09T12:00:00Z','usage':{},'items':[{'kind':'nightly','snapshot':'visual-fixture-recovery-point','name':'Owned illustrative recovery point','time':'2026-11-09T12:00:00Z','verified':False,'logical_bytes':1234000000}]},'readiness':{'repositories':False},'jobs':[],'notices':[],'audit':[]}
     page.route('**/api/admin/backups?*',lambda route:route.fulfill(status=200,content_type='application/json',body=json.dumps(backup)))
    try:
     page.goto('http://localhost:3000'+resolve(row,f));page.wait_for_selector('#workspace-main h1,#workspace-main [role=heading]',timeout=30000)
     try:page.wait_for_load_state('networkidle',timeout=8000)
     except Exception:pass
     page.wait_for_timeout(600)
     if row['route']=='/smtprelays/edit':
      page.locator('#useauth').check();capture(page,row,width,'authentication fields enabled unsaved')
     if row['route']=='/contacts/add':
      name=page.locator('input#name')
      if name.count():name.fill('Owned visual mapping preview')
      page.get_by_label('Upload contacts CSV',exact=True).set_input_files({'name':'owned-visual-preview.csv','mimeType':'text/csv','buffer':b'email,name\nvisual-preview@fixture.invalid,Owned visual preview\n'})
      page.get_by_role('button',name='Next',exact=True).click();expect(page.get_by_role('button',name='Upload',exact=True)).to_be_visible();capture(page,row,width,'CSV mapping preview only; no import')
     if row['route']=='/broadcasts/review':
      page.get_by_role('radio',name='Schedule For:').check();page.locator('#resend').check();capture(page,row,width,'schedule and resend fields unsaved')
     if row['route']=='/exclusion/add':
      page.locator('textarea').fill('visual-preview@fixture.invalid');page.get_by_role('button',name='Add',exact=True).first.click();expect(page.get_by_text('Exclusion Confirmation',exact=True)).to_be_visible();capture(page,row,width,'confirmation only; no exclusion applied');page.get_by_role('button',name='No',exact=True).click()
     if row['route'] in ('/emaildelivery','/servers/stats'):
      tables=page.get_by_role('button',name='View data table',exact=True)
      while tables.count():tables.first.click()
      for region in page.get_by_role('region',name='Sending chart; scroll for more intervals',exact=True).all():
       region.evaluate('(e)=>e.scrollLeft=e.scrollWidth')
      capture(page,row,width,'chart right edge and expanded data tables')
     if row['route']=='/policies/servers/edit':
      page.get_by_role('region',name='IP delivery limits; scroll for all columns',exact=True).evaluate('(e)=>e.scrollLeft=e.scrollWidth')
      capture(page,row,width,'IP controls right edge')
     if row['route']=='/forms/edit':
      expect(page.locator('img.part[alt="Headline"]')).to_be_visible()
      page.evaluate('scrollTo(0,document.querySelector("#PartDrawer").getBoundingClientRect().top+scrollY-80)')
      page.locator('img.part[alt="Headline"]').drag_to(page.locator('#Viewer'));page.wait_for_timeout(300)
      expect(page.locator('#Viewer')).not_to_contain_text('Your template is empty!');capture(page,row,width,'dragged headline unsaved fixture')
     if row['route'] in ('/broadcasts/template','/transactional/templates/edit','/automations/:automation_id/emails/:email_id'):
      for name in ('Write','Preview','Email details'):
       b=page.get_by_role('button',name=name,exact=True)
       if b.count() and b.first.is_visible():b.first.click();page.wait_for_timeout(600);capture(page,row,width,'studio '+name)
     # Only actual local tab panels, never route links or wizard/save steps.
     tabs=page.locator('[role=tab]');names=[]
     for i in range(tabs.count()):
      t=tabs.nth(i)
      if t.is_visible() and t.get_attribute('aria-controls'):names.append((t.inner_text(),t.get_attribute('aria-controls')))
     for name,target in names:
      t=page.locator('[role=tab][aria-controls="'+target+'"]')
      if t.count() and t.first.is_visible():
       t.first.click();page.wait_for_timeout(400);capture(page,row,width,'tab '+name)
     # Legacy tabs select local React state, identified explicitly.
     if row['route'] in ('/backups','/frontends/edit','/funnels/message/edit','/forms/edit'):
      nav=page.locator('main .nav-tabs a');count=nav.count()
      for i in range(count):
       link=page.locator('main .nav-tabs a').nth(i)
       if link.is_visible() and not link.evaluate("e=>e.closest('li').classList.contains('disabled')") and (link.get_attribute('href') or '#') in ('#','javascript:;',''):
        name=link.inner_text();link.click();page.wait_for_timeout(400);capture(page,row,width,'view '+name)
     if row['route'] in ('/forms/edit','/formtemplates/edit','/gallerytemplates/edit'):
      if row['route']=='/forms/edit':page.locator('main .nav-tabs a').filter(has_text=re.compile('^Design$')).first.click();page.wait_for_timeout(300)
      settings=page.locator('#TemplateEditor').get_by_role('tab',name='Settings',exact=True)
      if settings.count():settings.click();page.wait_for_timeout(300)
      headings=page.locator('#TemplateEditor .panel-heading a')
      for i in range(headings.count()):
       h=headings.nth(i);name=h.inner_text()
       if h.get_attribute('aria-expanded')!='true':h.click();page.wait_for_timeout(350)
       capture(page,row,width,'expanded setting '+name)
     # Dropdown trigger only: never choose an action from the menu.
     buttons=page.locator('main button[aria-haspopup=true]')
     for i in range(min(buttons.count(),8)):
      b=buttons.nth(i)
      if b.is_visible() and b.is_enabled():
       name=b.inner_text() or b.get_attribute('id') or str(i);b.click();page.wait_for_timeout(150);capture(page,row,width,'menu '+name);page.keyboard.press('Escape');page.locator('main h1,main [role=heading]').first.click(force=True)
     if row['route']=='/customers':
      trigger=page.locator('.ed-timeframe-trigger');trigger.click();expect(page.locator('.daterangepicker:visible')).to_be_visible();capture(page,row,width,'date picker open');page.keyboard.press('Escape');expect(page.locator('.daterangepicker:visible')).to_have_count(0)
     if row['route']=='/images':
      card=page.locator('button').filter(has=page.locator('img')).first
      if card.count():card.click();capture(page,row,width,'image metadata')
     if row['route'] in ('/broadcasts/template','/transactional/templates/edit','/funnels/message/edit'):
      write=page.get_by_role('button',name='Write',exact=True)
      if write.count() and write.first.is_visible():write.first.click();page.wait_for_timeout(600)
      for name in ('Image library…','Image library...','Send Test Email'):
       b=page.get_by_role('button',name=name,exact=True)
       if b.count() and b.first.is_visible() and b.first.is_enabled():
        b.first.click();page.wait_for_timeout(300);capture(page,row,width,'dialog '+name);page.keyboard.press('Escape')
      # Classic editor tools live inside its same-origin editor frame.
      for frame in page.frames:
       if frame==page.main_frame:continue
       b=frame.get_by_role('button',name=re.compile('(?:Insert image from library|Image library)',re.I))
       if b.count() and b.first.is_visible():
        b.first.click();expect(page.get_by_role('dialog')).to_be_visible();page.wait_for_timeout(500);capture(page,row,width,'dialog classic image library');page.keyboard.press('Escape');break
    except Exception as e:report['errors'].append({'route':row['route'],'width':width,'error':safe_error(e)});print('ERROR',row['route'],width,safe_error(e),flush=True)
    page.close()
  browser.close()
 (args.results/'report.json').write_text(json.dumps(report,indent=2));server.shutdown()
 print(json.dumps({'screens':len(report['screens']),'errors':len(report['errors'])}),flush=True)

if __name__=='__main__':main()
