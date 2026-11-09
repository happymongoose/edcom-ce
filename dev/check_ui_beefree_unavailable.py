"""Isolated offline-SDK browser control; does not certify the vendor service."""
import argparse,json,socketserver,threading,time
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--fixture',type=Path,required=True);parser.add_argument('--results',type=Path,required=True);args=parser.parse_args()
    fixture=json.loads(args.fixture.read_text());assert fixture['username'].endswith('@fixture.invalid')
    args.results.mkdir(parents=True,exist_ok=True);LocalFrontend.target=('edcom-ui-local-review',8080)
    server=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);server.daemon_threads=True;threading.Thread(target=server.serve_forever,daemon=True).start()
    expect.set_options(timeout=25000);report={'control':'external SDK deliberately unavailable','vendor_service_accepted':False}
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=['--disable-dev-shm-usage']);context=browser.new_context(viewport={'width':1440,'height':1000})
        context.route('**/*',lambda route:route.abort() if urlsplit(route.request.url).hostname not in ('localhost','127.0.0.1') and urlsplit(route.request.url).scheme in ('http','https') else route.continue_())
        page=context.new_page()
        try:
            auth=context.request.post('http://localhost:3000/api/login',data={'username':fixture['username'],'password':fixture['password']}).json();headers={'X-Auth-UID':auth['uid'],'X-Auth-Cookie':auth['cookie']}
            original=json.dumps({'html':'<p>Owned unavailable editor control — Café</p>','json':{'page':{'body':{'rows':[]}}}})
            created=context.request.post('http://localhost:3000/api/broadcasts',headers=headers,data={'name':'UI offline Beefree '+str(int(time.time())),'subject':'Stored subject','type':'beefree','rawText':original,'parts':[],'bodyStyle':{},'when':'draft','fromname':'UI fixture sender','fromemail':'sender@fixture.invalid','returnpath':'sender@fixture.invalid','replyto':'replies@fixture.invalid','route':fixture['route_id']})
            assert created.ok;ident=created.json()['id'];report['fixture_id']=ident
            page.goto('http://localhost:3000/login');page.get_by_label('Email Address',exact=True).fill(fixture['username']);page.get_by_label('Password',exact=True).fill(fixture['password']);page.get_by_role('button',name='Login',exact=True).click();expect(page.get_by_role('heading',name='Overview',exact=True)).to_be_visible()
            page.goto('http://localhost:3000/broadcasts/template?id='+ident)
            expect(page.get_by_role('alert').filter(has_text='stored content is unchanged')).to_be_visible()
            page.get_by_role('button',name='Retry editor',exact=True).click();expect(page.get_by_role('alert').filter(has_text='stored content is unchanged')).to_be_visible()
            page.get_by_role('button',name='Preview',exact=True).click();expect(page.frame_locator('iframe[title="Email preview"]').get_by_text('Owned unavailable editor control — Café',exact=True)).to_be_visible()
            stored=context.request.get('http://localhost:3000/api/broadcasts/'+ident,headers=headers).json();assert stored['rawText']==original and not stored.get('sent_at')
            report['status']='passed';report['checks']=['bounded unavailable-editor state','retry remains usable','stored HTML preview remains available in sandbox','exact original HTML/JSON remains unchanged','no broadcast send']
            page.screenshot(path=str(args.results/'stored-preview.png'),full_page=True)
        except BaseException as error:
            report['status']='failed';report['error']=str(error).replace(fixture['password'],'[redacted]');page.screenshot(path=str(args.results/'failure.png'),full_page=True);raise
        finally:(args.results/'report.json').write_text(json.dumps(report,indent=2));browser.close()
    server.shutdown();print(json.dumps(report),flush=True)


if __name__=='__main__':main()
