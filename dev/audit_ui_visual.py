"""Local route screenshots and geometry leads. Screenshots require human review.

No destructive actions, sends or authentication mutations. Credentials are input
only. Secret-like fields are visually redacted before any screenshot.
"""
import argparse,json,os,re,socketserver,threading
from pathlib import Path
from urllib.parse import urlencode,urlsplit
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend
from audit_ui_routes import inventory

GEOMETRY=r'''() => {
 const visible=e=>{const closed=e.closest('details:not([open])');const summary=closed&&closed.querySelector(':scope > summary');if(closed&&e!==closed&&(!summary||!summary.contains(e)))return false;const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none';};
 const inScroll=e=>{for(let p=e.parentElement;p&&p!==document.body;p=p.parentElement){const s=getComputedStyle(p);if(/auto|scroll/.test(s.overflowX)&&p.scrollWidth>p.clientWidth+2)return true;}return false;};
 const name=e=>(e.getAttribute('aria-label')||e.innerText||e.getAttribute('placeholder')||e.id||e.tagName).replace(/https?:\/\/\S+/g,'[url]').slice(0,100);
 const box=e=>{const r=e.getBoundingClientRect();return {x:Math.round(r.x),y:Math.round(r.y+scrollY),w:Math.round(r.width),h:Math.round(r.height)};};
 const result={viewport:innerWidth,document:document.documentElement.scrollWidth,overflow:[],clipped:[],overlaps:[],broken_images:[],controls:0,alerts:[]};
 const controls=[...document.querySelectorAll('main button,main input:not([type=hidden]),main select,main textarea,main .btn,main label,.ed-public button,.ed-public input')].filter(visible);
 result.controls=controls.length;
 for(const e of [...document.querySelectorAll('main *, .ed-public form *')].filter(visible)){
  const r=e.getBoundingClientRect(),s=getComputedStyle(e);
  if(r.right>innerWidth+3&&!inScroll(e)&&!e.closest('.automation-canvas,.automation-visual-canvas,.ReactTable .rt-table,.CodeMirror-scroll'))result.overflow.push({name:name(e),tag:e.tagName,...box(e)});
  if((e.matches('button,label,a,select')||e.children.length===0)&&e.textContent.trim()&&((e.scrollWidth>e.clientWidth+3&&/hidden|clip/.test(s.overflowX))||(e.scrollHeight>e.clientHeight+3&&/hidden|clip/.test(s.overflowY))))result.clipped.push({name:name(e),tag:e.tagName,...box(e),ellipsis:s.textOverflow==='ellipsis'});
 }
 for(let i=0;i<controls.length;i++)for(let j=i+1;j<controls.length;j++){
  const a=controls[i],b=controls[j];if(a.contains(b)||b.contains(a)||inScroll(a)||inScroll(b))continue;
  if(a.closest('.CodeMirror,.daterangepicker,.modal,.dropdown-menu')||b.closest('.CodeMirror,.daterangepicker,.modal,.dropdown-menu'))continue;
  const x=a.getBoundingClientRect(),y=b.getBoundingClientRect(),w=Math.min(x.right,y.right)-Math.max(x.left,y.left),h=Math.min(x.bottom,y.bottom)-Math.max(x.top,y.top);
  if(w>4&&h>4)result.overlaps.push({a:name(a),b:name(b),area:Math.round(w*h),box_a:box(a),box_b:box(b)});
 }
 for(const e of [...document.images].filter(visible))if(e.complete&&!e.naturalWidth)result.broken_images.push({alt:e.alt,...box(e)});
 result.alerts=[...document.querySelectorAll('main [role=alert],main .alert-danger')].filter(visible).map(name);
 for(const k of ['overflow','clipped','overlaps'])result[k]=result[k].slice(0,150);
 return result;
}'''

def safe_error(error):
 return re.sub(r'[A-Za-z0-9_+/=-]{24,}','[opaque]',re.sub(r'https?://\S+','[url]',str(error)))[:450]

def reveal_full_page(page):
 # Full-page screenshots alone do not activate lazy images/iframes below the fold.
 height=page.evaluate('document.documentElement.scrollHeight')
 for top in range(0,min(height,100000),700):
  page.evaluate('(y)=>scrollTo(0,y)',top);page.wait_for_timeout(60)
 page.evaluate('scrollTo(0,0)');page.wait_for_timeout(150)

def redact(page):
 page.add_style_tag(content='input[type="password"],input[id*="secret" i],input[id*="token" i],input[id*="apikey" i],input[name*="secret" i],textarea[id*="key" i]{-webkit-text-security:disc!important} [data-private]{visibility:hidden!important}')
 page.evaluate('''() => {for(const label of document.querySelectorAll('label'))if(/password|secret|api.?key|access.?token|license.?key/i.test(label.textContent)){const id=label.htmlFor;const e=(id&&document.getElementById(id))||label.parentElement.querySelector('input,textarea');if(e&&('value' in e)&&e.value)e.style.webkitTextSecurity='disc';}for(const e of document.querySelectorAll('pre,code'))if(/X-Auth-APIKey/i.test(e.textContent))e.textContent=e.textContent.replace(/(X-Auth-APIKey:\\s*)[^'"\\s]+/ig,'$1[redacted]');}''')

def resolve(row,f):
 path=row['route'];query={}
 resolved=path.replace(':automation_id',f['automation_id']).replace(':email_id',f['automation_email_id']).replace(':view','help')
 if ':id' in resolved:resolved=resolved.replace(':id',f['automation_id'] if path.startswith('/automations') else 'new')
 if row['group']=='emails':query['id']=f['transactional_id'] if path=='/transactional/templates/edit' else f['raw_id']
 elif path=='/contacts/editcontact':query['id']=f['emails'][0]
 elif path in ('/contacts/find','/contacts/edit','/contacts/domains','/contacts/addunsubs'):query['id']=f['list_id']
 elif path.endswith('/edit') or path in ('/user','/policies/domains','/policies/settings','/policies/deferrals','/policies/servers','/funnels/settings','/funnels/message'):query['id']='new'
 if path.endswith('/new') or path.endswith('/add'):query['id']='new'
 if path in ('/customers/edit','/customers/edit-users','/customers/list-approval'):query['id']=f['customer_id']
 if path in ('/funnels/settings','/funnels/message') and f.get('funnel_id'):query['id']=f['funnel_id']
 if path in ('/funnels/message/edit','/funnels/message/stats') and f.get('message_id'):query.update(id=f['message_id'],funnelid=f['funnel_id'])
 if path in ('/forms/edit','/forms/name') and f.get('form_id'):query['id']=f['form_id']
 if path=='/segments/:id/contacts' and f.get('segment_id'):resolved=path.replace(':id',f['segment_id'])
 if path=='/segments/edit' and f.get('segment_id'):query['id']=f['segment_id']
 if path=='/exclusion/add':query.update(id='e',name='Do Not Email',type='emails')
 if path in ('/broadcasts/messages','/transactional/messages'):query.update(type='hard',domain='fixture.invalid',start='2026-11-01T00:00:00Z',end='2026-11-10T00:00:00Z')
 if path in ('/transactional/tag','/transactional/domains'):query.update(start='2026-11-01T00:00:00Z',end='2026-11-10T00:00:00Z',tag='UI fixture')
 if path=='/statmsgs':query.update(type='hard',cid=f['customer_id'],start='2026-11-01T00:00:00Z',end='2026-11-10T00:00:00Z')
 if path=='/broadcasts/details':query.update(cmd='open',isbc='true',returnto='/broadcasts')
 if path=='/policies/servers/edit':query.update(id='ui-visual-policy',sinkid='ui-visual-sink',index='0')
 if path=='/servers/stats':query.update(id='ui-visual-sink',ip='192.0.2.10',domaingroupid='fixture.invalid',settingsid='ui-visual-policy')
 return resolved+('?' + urlencode(query) if query else '')

def server_visual_fixture(page,row):
 if row['route'] not in ('/policies/servers/edit','/servers/stats'):return False
 # Read-only visual data for otherwise unavailable specialist server components.
 # No real server/policy is created, linked, published or contacted.
 sink={'id':'ui-visual-sink','name':'Visual fixture · no real server','ipdata':[{'ip':'192.0.2.10','domain':'fixture.invalid','linkdomain':'fixture.invalid'}]}
 policy={'id':'ui-visual-policy','name':'Visual fixture · unlinked policy','sinks':[{'sink':sink['id'],'allips':False,'pct':100,'algorithm':'custom','iplist':{'192.0.2.10':{'selected':True,'sendcap':1000,'sendrate':100,'mintype':'num','minnum':1,'minpct':1}}}]}
 def respond(route):
  assert route.request.method=='GET'
  path=urlsplit(route.request.url).path
  data=policy if path=='/api/policies/ui-visual-policy' else [policy] if path=='/api/policies' else [{'id':'fixture.invalid','name':'fixture.invalid'}] if path.endswith('/domainoptions') else {'stats':[],'hours':[],'days':[],'limit':1000,'queue':0,'warmup':None} if path.endswith('/stats') else sink
  route.fulfill(status=200,content_type='application/json',body=json.dumps(data))
 page.route('**/api/sinks/ui-visual-sink**',respond);page.route('**/api/policies/ui-visual-policy',respond)
 if row['route']=='/servers/stats':page.route('**/api/policies',respond)
 return True

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--fixture',type=Path,required=True);ap.add_argument('--results',type=Path,required=True);ap.add_argument('--service',default='edcom-client');ap.add_argument('--port',type=int,default=3000);ap.add_argument('--only',default='');ap.add_argument('--widths',default='1440,390');args=ap.parse_args()
 assert args.service in ('edcom-client','edcom-ui-local-review');f=json.loads(args.fixture.read_text());assert f['username'].endswith('@fixture.invalid')
 args.results.mkdir(parents=True,exist_ok=True);LocalFrontend.target=(args.service,args.port)
 server=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);server.daemon_threads=True;threading.Thread(target=server.serve_forever,daemon=True).start()
 rows=inventory(Path('/workspace'));report={'source':args.service,'scope':'Screenshot/geometry audit; findings require image review','screens':[]}
 if args.only:rows=[r for r in rows if r['route'] in args.only.split(',')]
 with sync_playwright() as p:
  browser=p.chromium.launch(headless=True,args=['--disable-dev-shm-usage']);contexts={}
  for role in ('administrator','customer','public'):
   ctx=browser.new_context(viewport={'width':1440,'height':1000},reduced_motion='reduce');contexts[role]=ctx
   ctx.route('**/*',lambda route:route.abort() if urlsplit(route.request.url).hostname not in ('localhost','127.0.0.1') and urlsplit(route.request.url).scheme in ('http','https') else route.continue_())
   if role!='public':
    page=ctx.new_page();page.goto('http://localhost:3000/login');page.get_by_label('Email Address',exact=True).fill(os.environ['EDCOM_UI_ADMIN_EMAIL'] if role=='administrator' else f['username']);page.get_by_label('Password',exact=True).fill(os.environ['EDCOM_UI_ADMIN_PASSWORD'] if role=='administrator' else f['password']);page.get_by_role('button',name='Login',exact=True).click();expect(page.locator('#workspace-main')).to_be_visible(timeout=60000);page.close()
  for index,row in enumerate(rows):
   role='public' if row['group']=='authentication' else 'administrator' if row['group'] in {'administration','delivery settings','operational reporting'} else 'customer'
   for width in map(int,args.widths.split(',')):
    page=contexts[role].new_page();page.set_viewport_size({'width':width,'height':1000 if width==1440 else 844});errors=[];failures=[];page.on('pageerror',lambda e:errors.append(safe_error(e)))
    page.on('response',lambda response:failures.append({'path':urlsplit(response.url).path,'status':response.status}) if response.status>=400 else None)
    ident=str(index+1).zfill(3)+'-'+re.sub(r'[^a-z0-9]+','-',row['route'].strip('/').lower()).strip('-')+'-'+str(width)
    item={**row,'role':role,'width':width,'png':ident+'.png'}
    if server_visual_fixture(page,row):item['fixture_mode']='Read-only synthetic server/policy responses; no real runtime configuration'
    try:
     page.goto('http://localhost:3000'+resolve(row,f),wait_until='domcontentloaded',timeout=60000)
     try:page.wait_for_load_state('networkidle',timeout=4000)
     except Exception:pass
     page.wait_for_function("document.fonts.status==='loaded'",timeout=20000)
     if role!='public':page.wait_for_selector('#workspace-main h1,#workspace-main [role=heading],#workspace-main [role=alert]',timeout=20000)
     else:expect(page.locator('form').first).to_be_visible()
     # Wait for loaders/metadata, without treating perpetual services as ready.
     page.wait_for_timeout(250)
     reveal_full_page(page);redact(page);item['geometry']=page.evaluate(GEOMETRY);item['javascript_errors']=errors;item['failed_http']=failures
     page.screenshot(path=str(args.results/item['png']),full_page=True)
     # Chromium can omit an off-screen opaque-origin iframe in a full-page
     # bitmap. Retain a viewport capture with the actual preview scrolled in.
     frame=page.locator('iframe[title=rawPreview]')
     if frame.count() and frame.first.is_visible():
      frame.first.scroll_into_view_if_needed();page.wait_for_timeout(200)
      supplement=ident+'-raw-preview-viewport.png'
      page.screenshot(path=str(args.results/supplement));item['supplementary_pngs']=[supplement]
     item['state']='captured'
    except Exception as e:item['state']='capture failed';item['error']=safe_error(e)
    report['screens'].append(item);(args.results/'report.json').write_text(json.dumps(report,indent=2));page.close()
    print(str(index+1)+'/'+str(len(rows)),row['route'],width,item['state'],flush=True)
  browser.close()
 server.shutdown();print('Captured '+str(len(report['screens']))+' route/viewport states; human review pending',flush=True)

if __name__=='__main__':main()
