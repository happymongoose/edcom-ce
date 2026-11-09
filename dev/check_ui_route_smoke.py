"""Route-wide rendered-state smoke coverage; never substitutes for journey tests."""
import argparse,json,os,re,socketserver,sys,threading,time
from pathlib import Path
from urllib.parse import urlencode,urlsplit
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend
from audit_ui_routes import inventory

parser=argparse.ArgumentParser();parser.add_argument('--fixture',type=Path,required=True);parser.add_argument('--results',type=Path,required=True);args=parser.parse_args()
fixture=json.loads(args.fixture.read_text());assert fixture['username'].endswith('@fixture.invalid')
admin_email=os.environ['EDCOM_UI_ADMIN_EMAIL'];admin_password=os.environ['EDCOM_UI_ADMIN_PASSWORD']
args.results.mkdir(parents=True,exist_ok=True);LocalFrontend.target=('edcom-ui-local-review',8080)
server=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);server.daemon_threads=True;threading.Thread(target=server.serve_forever,daemon=True).start()
rows=inventory(Path('/workspace'))
admin_groups={'administration','delivery settings','operational reporting'}
public={'/login','/activate','/reset','/emailreset','/welcome'}
report={'scope':'rendered route states, not complete workflow acceptance','routes':[],'errors':[]}
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True,args=['--disable-dev-shm-usage'])
 public_context=browser.new_context(viewport={'width':320,'height':900})
 public_context.route('**/*',lambda route:route.abort() if urlsplit(route.request.url).hostname not in ('localhost','127.0.0.1') and urlsplit(route.request.url).scheme in ('http','https') else route.continue_())
 contexts={};pages={};current={};errors={};responses={}
 for role,username,password in [('customer',fixture['username'],fixture['password']),('administrator',admin_email,admin_password)]:
  context=browser.new_context(viewport={'width':1440,'height':1000});contexts[role]=context
  context.route('**/*',lambda route:route.abort() if urlsplit(route.request.url).hostname not in ('localhost','127.0.0.1') and urlsplit(route.request.url).scheme in ('http','https') else route.continue_())
  page=context.new_page();pages[role]=page;errors[role]=[];responses[role]=[]
  def page_error(error,r=role):
   text=re.sub(r'https?://\S+','[url]',str(error));text=re.sub(r'[A-Za-z0-9_+/=-]{24,}','[opaque]',text)
   errors[r].append(text[:220])
  page.on('pageerror',page_error)
  page.on('response',lambda response,r=role:responses[r].append({'path':urlsplit(response.url).path,'status':response.status}) if response.status>=500 and '/api/' in response.url else None)
  page.goto('http://localhost:3000/login');page.get_by_label('Email Address',exact=True).fill(username);page.get_by_label('Password',exact=True).fill(password);page.get_by_role('button',name='Login',exact=True).click();expect(page.locator('#workspace-main')).to_be_visible(timeout=20000)
 for index,row in enumerate(rows):
  path=row['route']
  if path in public:
   page=public_context.new_page();public_errors=[]
   page.on('pageerror',lambda error:public_errors.append(re.sub(r'https?://\S+','[url]',str(error))[:220]))
   result={**row,'role':'public','fixture':'logged-out form or authentication redirect; no form submission'}
   try:
    page.goto('http://localhost:3000'+path,wait_until='networkidle',timeout=30000)
    expect(page.locator('form').first).to_be_visible()
    assert page.locator('.ed-sidebar').count()==0
    assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+2')
    assert not public_errors
    result.update(result='rendered',final_path=urlsplit(page.url).path,javascript_errors=[])
   except Exception as error:
    result.update(result='needs investigation',error=type(error).__name__,javascript_errors=public_errors)
   report['routes'].append(result);page.close();continue
  role='administrator' if row['group'] in admin_groups else 'customer'
  # Each direct-route control gets a fresh page in the same authenticated context.
  # Repeated SPA lifetime/memory behaviour has its separate twenty-circuit gate.
  pages[role].close();page=contexts[role].new_page();pages[role]=page
  page.on('pageerror',lambda error,r=role:errors[r].append(re.sub(r'https?://\S+','[url]',str(error))[:220]))
  page.on('response',lambda response,r=role:responses[r].append({'path':urlsplit(response.url).path,'status':response.status}) if response.status>=500 and '/api/' in response.url else None)
  start_errors=len(errors[role]);start_responses=len(responses[role]);query={}
  resolved=path.replace(':automation_id',fixture['automation_id']).replace(':email_id',fixture['automation_email_id']).replace(':view','help')
  if ':id' in resolved:resolved=resolved.replace(':id',fixture['automation_id'] if path.startswith('/automations') else 'new')
  if row['group']=='emails':query['id']=fixture['transactional_id'] if path=='/transactional/templates/edit' else fixture['raw_id']
  elif row['group']=='people':query['id']=fixture['emails'][0] if path=='/contacts/editcontact' else fixture['list_id'] if path in ('/contacts/find','/contacts/edit') else 'new'
  elif row['group'] not in ('overview','workspace','images','diagnostics'):query['id']='new'
  if path.endswith('/new') or path.endswith('/add'):query['id']='new'
  result={**row,'role':role,'fixture':'owned synthetic entity or empty/new/unavailable state'}
  try:
   page.goto('http://localhost:3000'+resolved+('?' + urlencode(query) if query else ''),wait_until='domcontentloaded',timeout=30000)
   try:page.wait_for_load_state('networkidle',timeout=5000)
   except Exception:pass
   page.wait_for_function("document.querySelector('#workspace-main h1,#workspace-main [role=heading],#workspace-main [role=alert]')!==null",timeout=12000)
   result['result']='rendered';result['landmark']=page.locator('#workspace-main').count()==1
  except Exception as error:
   detail=re.sub(r'https?://\S+','[url]',str(error));detail=re.sub(r'[A-Za-z0-9_+/=-]{24,}','[opaque]',detail)
   result['result']='needs investigation';result['error']=type(error).__name__;result['detail']=detail[:450]
  result['javascript_errors']=errors[role][start_errors:];result['server_errors']=responses[role][start_responses:]
  unexpected=result['server_errors']
  if path=='/backups' and unexpected and all(item['path']=='/api/admin/backups' and item['status']==503 for item in unexpected):
   expect(page.get_by_text('controls are disabled',exact=False)).to_be_visible()
   result['expected_service_state']='Local backup broker unavailable; controls disabled'
   unexpected=[]
  if result['javascript_errors'] or unexpected:result['result']='needs investigation'
  report['routes'].append(result)
  (args.results/'report.json').write_text(json.dumps(report,indent=2))
  print(str(index+1)+'/'+str(len(rows)),role,path,result['result'],flush=True)
 browser.close()
server.shutdown()
report['rendered']=sum(row['result']=='rendered' for row in report['routes']);report['investigate']=[row['route'] for row in report['routes'] if row['result']=='needs investigation']
report['status']='passed' if not report['investigate'] else 'findings'
(args.results/'report.json').write_text(json.dumps(report,indent=2));print(json.dumps({'status':report['status'],'rendered':report['rendered'],'findings':report['investigate']}),flush=True)
if report['investigate']:raise SystemExit(1)
