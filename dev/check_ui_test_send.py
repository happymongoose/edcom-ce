"""Actual browser test-send to a named local log-only route; no external SMTP."""
import argparse,json,re,socketserver,threading,time
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--fixture',type=Path,required=True);parser.add_argument('--results',type=Path,required=True);args=parser.parse_args()
    fixture=json.loads(args.fixture.read_text())
    if not fixture['username'].endswith('@fixture.invalid'):raise SystemExit('Synthetic local fixture required')
    args.results.mkdir(parents=True,exist_ok=True)
    LocalFrontend.target=('edcom-ui-local-review',8080)
    server=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);server.daemon_threads=True
    threading.Thread(target=server.serve_forever,daemon=True).start()
    expect.set_options(timeout=20000)
    report={'checks':[],'external_delivery':False,'capture':'local debug log only'}
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=['--disable-dev-shm-usage'])
        context=browser.new_context(viewport={'width':1440,'height':1000})
        context.route('**/*',lambda route:route.abort() if urlsplit(route.request.url).hostname not in ('localhost','127.0.0.1') and urlsplit(route.request.url).scheme in ('http','https') else route.continue_())
        page=context.new_page()
        try:
            login=context.request.post('http://localhost:3000/api/login',data={'username':fixture['username'],'password':fixture['password']})
            assert login.ok
            auth=login.json();headers={'X-Auth-UID':auth['uid'],'X-Auth-Cookie':auth['cookie']}
            def read(path):
                response=context.request.get('http://localhost:3000'+path,headers=headers);assert response.ok
                return response.json()
            # Validate the persisted route instead of inferring safety from its label.
            routes=read('/api/userroutes');assert len(routes)==1 and routes[0]['id']==fixture['route_id']
            page.goto('http://localhost:3000/login');page.get_by_label('Email Address',exact=True).fill(fixture['username']);page.get_by_label('Password',exact=True).fill(fixture['password']);page.get_by_role('button',name='Login',exact=True).click()
            expect(page.get_by_role('heading',name='Overview',exact=True)).to_be_visible()
            before={row['id'] for row in read('/api/debug-email-logs')}
            original=read('/api/broadcasts/'+fixture['raw_id']);subject='UI browser capture — Café £5 '+str(int(time.time()))
            page.goto('http://localhost:3000/broadcasts/template?id='+fixture['raw_id'])
            page.locator('#subject').fill(subject)
            expect(page.get_by_role('status').filter(has_text='All changes saved')).to_be_visible()
            page.locator('#save-sec2 button.LoaderButton').filter(has_text='Send Test Email').click()
            modal=page.locator('#testmodal');expect(modal).to_be_visible()
            if not modal.locator('#totextedit').is_visible():modal.get_by_role('button',name='Edit Email Addresses',exact=True).click()
            modal.locator('#totextedit').fill(fixture['emails'][0]);modal.get_by_role('button',name='Save Email Addresses',exact=True).click()
            expect(modal.locator('#route')).to_have_value(fixture['route_id'])
            modal.get_by_role('button',name='Send',exact=True).click()
            expect(modal).not_to_be_visible()
            expect(page.get_by_text('Test email submitted',exact=True)).to_be_visible()
            captured=[row for row in read('/api/debug-email-logs') if row['id'] not in before]
            assert len(captured)==1
            message=captured[0]
            assert message['recipient_email']==fixture['emails'][0] and message['subject']==subject
            from email.utils import parseaddr
            assert parseaddr(message['from'])[1]=='sender@fixture.invalid' and message['replyto']=='replies@fixture.invalid'
            assert message['route_id']==fixture['route_id'] and message['backend_id']==fixture['debug_backend_id']
            assert 'Café £5' in message['html'] and 'alt="Local signature ' in message['html'] and '/i/' in message['html']
            stored=read('/api/broadcasts/'+fixture['raw_id'])
            assert not stored.get('sent_at') and not stored.get('scheduled_for')
            assert read('/api/contacts?include_status=true')['total']==fixture['expected_contacts']
            report['checks']=['normal customer Login','actual test-send modal and selected log-only route','one durable captured message','exact recipient, Unicode subject, body, image URL and alt text','broadcast remains unsent and unscheduled','contact total unchanged']
            page.locator('#subject').fill(original['subject']);expect(page.get_by_role('status').filter(has_text='All changes saved')).to_be_visible()
            assert read('/api/broadcasts/'+fixture['raw_id'])['subject']==original['subject']
            report['status']='passed';page.screenshot(path=str(args.results/'test-submitted.png'),full_page=True)
        except BaseException as error:
            report['status']='failed';report['error']=re.sub(r'https?://\S+','[url]',str(error)).replace(fixture['password'],'[redacted]')
            page.screenshot(path=str(args.results/'failure.png'),full_page=True)
            raise
        finally:
            (args.results/'report.json').write_text(json.dumps(report,indent=2));browser.close()
    server.shutdown();print(json.dumps(report),flush=True)


if __name__=='__main__':main()
