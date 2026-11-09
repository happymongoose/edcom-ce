"""Browser draft isolation and selected-step return on the owned synthetic journey."""
import argparse,json,socketserver,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from urllib.parse import urlsplit
from check_ui_browser import LocalFrontend


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--fixture',type=Path,required=True);parser.add_argument('--results',type=Path,required=True);args=parser.parse_args()
    fixture=json.loads(args.fixture.read_text());assert fixture['username'].endswith('@fixture.invalid')
    args.results.mkdir(parents=True,exist_ok=True);LocalFrontend.target=('edcom-ui-local-review',8080)
    server=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);server.daemon_threads=True;threading.Thread(target=server.serve_forever,daemon=True).start()
    expect.set_options(timeout=20000);report={'checks':[],'published':False}
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=['--disable-dev-shm-usage']);context=browser.new_context(viewport={'width':1440,'height':1000})
        context.route('**/*',lambda route:route.abort() if urlsplit(route.request.url).hostname not in ('localhost','127.0.0.1') and urlsplit(route.request.url).scheme in ('http','https') else route.continue_())
        page=context.new_page()
        try:
            auth=context.request.post('http://localhost:3000/api/login',data={'username':fixture['username'],'password':fixture['password']}).json()
            headers={'X-Auth-UID':auth['uid'],'X-Auth-Cookie':auth['cookie']}
            def read(path):
                response=context.request.get('http://localhost:3000'+path,headers=headers);assert response.ok;return response.json()
            base='/api/automations/'+fixture['automation_id'];email_path=base+'/emails/'+fixture['automation_email_id']
            live=read(email_path);draft=read('/api/studio/automations/'+fixture['automation_id']+'/emails/'+fixture['automation_email_id'])
            workflow=read(base);step=next(node['id'] for node in workflow['draft']['nodes'] if node['type']=='send_email')
            page.goto('http://localhost:3000/login');page.get_by_label('Email Address',exact=True).fill(fixture['username']);page.get_by_label('Password',exact=True).fill(fixture['password']);page.get_by_role('button',name='Login',exact=True).click();expect(page.get_by_role('heading',name='Overview',exact=True)).to_be_visible()
            page.goto('http://localhost:3000/automations/'+fixture['automation_id'])
            expect(page.get_by_role('tab',name='Build',exact=True)).to_be_visible()
            page.get_by_text('UI journey email',exact=True).filter(visible=True).click()
            page.get_by_role('button',name='Edit email draft',exact=True).click()
            expect(page.locator('#subject')).to_be_visible()
            subject='Unpublished browser draft '+str(int(time.time()));page.locator('#subject').fill(subject)
            expect(page.get_by_role('status').filter(has_text='All changes saved')).to_be_visible()
            assert read('/api/studio/automations/'+fixture['automation_id']+'/emails/'+fixture['automation_email_id'])['subject']==subject
            assert read(email_path)['subject']==live['subject']
            assert not read(base).get('published_at')
            page.get_by_role('button',name='Back',exact=True).click()
            expect(page.get_by_role('button',name='Edit email draft',exact=True)).to_be_visible()
            assert ('step='+step) in page.url
            page.screenshot(path=str(args.results/'returned-step.png'),full_page=True)
            report['checks']=['open send-email step from Build','open shared email studio from selected step','acknowledged automation draft autosave','independent draft versus unchanged original source readback','return to the same selected step without publication'];report['status']='passed'
        except BaseException as error:
            report['status']='failed';report['error']=str(error).replace(fixture['password'],'[redacted]');page.screenshot(path=str(args.results/'failure.png'),full_page=True);raise
        finally:(args.results/'report.json').write_text(json.dumps(report,indent=2));browser.close()
    server.shutdown();print(json.dumps(report),flush=True)


if __name__=='__main__':main()
