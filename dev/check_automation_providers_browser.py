"""Isolated local provider form journeys; no publication or external messages."""
import argparse,json,socketserver,threading,time
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--fixture',type=Path,required=True);ap.add_argument('--results',type=Path,required=True);args=ap.parse_args()
    f=json.loads(args.fixture.read_text());assert f['username'].endswith('@fixture.invalid')
    args.results.mkdir(parents=True,exist_ok=True);LocalFrontend.target=('edcom-ui-local-review',8080)
    server=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);server.daemon_threads=True;threading.Thread(target=server.serve_forever,daemon=True).start()
    with sync_playwright() as p:
        browser=p.chromium.launch(args=['--disable-dev-shm-usage']);ctx=browser.new_context(viewport={'width':1440,'height':1000});page=ctx.new_page();page.set_default_timeout(20000)
        ctx.route('**/*',lambda r:r.abort() if urlsplit(r.request.url).hostname not in ('localhost','127.0.0.1') and urlsplit(r.request.url).scheme in ('http','https') else r.continue_())
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)));base='http://localhost:3000'
        page.goto(base+'/login');page.get_by_label('Email Address',exact=True).fill(f['username']);page.get_by_label('Password',exact=True).fill(f['password']);page.get_by_role('button',name='Login',exact=True).click();expect(page.locator('#workspace-main')).to_be_visible()
        auth=ctx.request.post(base+'/api/login',data={'username':f['username'],'password':f['password']}).json();headers={'X-Auth-UID':auth['uid'],'X-Auth-Cookie':auth['cookie'],'X-Customer-Connection-Action':'1'}
        def api(method,path,data=None):
            r=getattr(ctx.request,method)(base+'/api'+path,headers=headers,**({'data':data} if data is not None else {}));assert r.ok,(path,r.status,r.text()[:250]);return r.json()
        def section(provider):return page.locator('[aria-labelledby="'+provider+'-title"]')
        try:
            connections=api('get','/customer-connections')['connections'];saved={}
            for c in connections:
                extra={'username':'owned-browser-key','password':'owned-browser-secret'} if c['provider']=='postmark' else {'server_url':'https://ntfy.sh','auth_mode':'token','username':'','token':'owned-browser-token','default_topic':'owned-browser-topic'}
                saved[c['provider']]=api('put','/customer-connections/'+c['provider'],{**c['config'],'revision':c['revision'],**extra})
            page.goto(base+'/settings/connections');expect(section('postmark').get_by_role('button',name='Test connection',exact=True)).to_be_enabled()
            calls=[]
            def check(route):
                body=route.request.post_data_json;assert set(body)=={'revision'};calls.append(body)
                route.fulfill(status=200,content_type='application/json',body=json.dumps({'passed':True,'code':'authenticated','message':'Saved login authenticated. No message was sent.','message_sent':False}))
            page.route('**/api/customer-connections/*/test',check)
            for provider in ('postmark','ntfy'):
                section(provider).get_by_role('button',name='Test connection',exact=True).click();expect(section(provider)).to_contain_text('login check passed')
            assert len(calls)==2
            page.get_by_label('SMTP username / access key',exact=True).fill('unsaved-owned-key');expect(section('postmark').get_by_role('button',name='Test connection',exact=True)).to_be_disabled();section('postmark').get_by_role('button',name='Cancel changes',exact=True).click()
            section('postmark').get_by_role('button',name='Webhook setup',exact=True).click();expect(section('postmark').get_by_role('alert')).to_contain_text('HTTPS is required')
            # This local HTTP install must reject setup. Exercise the modal with
            # synthetic data; the real HTTPS/setup contract is a backend test.
            page.route('**/api/customer-connections/postmark/webhook-setup',lambda r:r.fulfill(status=200,content_type='application/json',body=json.dumps({'url':'https://edcom.fixture.invalid/api/customer-postmark-feedback/owned','username':'owned','password':'x'*64,'events':['Delivery','Bounce','SpamComplaint'],'include_content':False})))
            section('postmark').get_by_role('button',name='Webhook setup',exact=True).click();modal=page.get_by_role('dialog',name='Postmark delivery feedback setup',exact=True);expect(modal).to_be_visible();password=modal.get_by_label('HTTP Basic password',exact=True);expect(password).to_have_attribute('type','password');assert len(password.input_value())==64;modal.locator('.modal-footer').get_by_role('button',name='Close',exact=True).click();expect(page.locator('#postmark-webhook-password')).to_have_count(0)
            page.screenshot(path=str(args.results/'connections.png'),full_page=True)
            source=api('post','/automations',{'name':'Owned provider browser acceptance '+str(time.time_ns())});aid=source['id']
            email=api('post','/automations/'+aid+'/emails',{'name':'Owned provider draft','type':'raw'})
            page.goto(base+'/automations/'+aid);page.get_by_role('button',name='Add first step',exact=True).click();page.locator('[data-node-type="send_email"]').click();modal=page.get_by_role('dialog',name='Add step',exact=True)
            modal.locator('#automation_email_id').select_option(email['id']);modal.get_by_label('Delivery service',exact=True).select_option('postmark');expect(modal.get_by_label('Customer connection',exact=True)).to_have_value(saved['postmark']['id']);modal.get_by_role('button',name='Save step',exact=True).click()
            page.get_by_role('button',name='Add after step 1',exact=True).click();page.locator('[data-node-type="send_ntfy"]').click();modal=page.get_by_role('dialog',name='Add step',exact=True);expect(modal.get_by_label('Customer connection',exact=True)).to_have_value(saved['ntfy']['id'])
            expect(modal.get_by_role('button',name='Save step',exact=True)).to_be_disabled();modal.get_by_label('Notification title',exact=True).fill('Owned reminder');modal.get_by_label('Notification message',exact=True).fill('Follow up for {{Email}}');modal.get_by_label('Priority',exact=True).select_option('4');modal.get_by_label('Open URL (optional)',exact=True).fill('https://example.com/login');modal.get_by_role('button',name='Save step',exact=True).click()
            page.get_by_role('button',name='Save',exact=True).first.click();page.get_by_role('dialog',name='Draft saved',exact=True).get_by_role('button',name='Stay in draft',exact=True).click();page.reload()
            current=api('get','/automations/'+aid);nodes=current['draft']['nodes'];assert [n['type'] for n in nodes]==['send_postmark','send_ntfy'];assert nodes[0]['provider_connection_id']==saved['postmark']['id'];assert nodes[1]['message']=='Follow up for {{Email}}' and nodes[1]['priority']==4;assert not current.get('published_at')
            for width in (1440,390):
                page.set_viewport_size({'width':width,'height':1000 if width==1440 else 844});page.screenshot(path=str(args.results/('workflow-'+str(width)+'.png')),full_page=True)
            assert not errors,errors
            (args.results/'report.json').write_text(json.dumps({'automation_id':aid,'immutable_candidate':True,'saved_revision_test_buttons':True,'authentication_ui_response':'isolated intercepted response; actual TLS covered separately','dirty_test_disabled':True,'webhook_http_guard_and_synthetic_modal_masking':True,'postmark_and_ntfy_draft_save_readback':True,'notification_validation':True,'desktop_and_mobile':True,'no_publication_or_messages':True,'console_errors':errors},indent=2))
        except Exception:
            page.screenshot(path=str(args.results/'failure.png'),full_page=True);print(page.locator('body').inner_text()[-1800:],flush=True);raise
        finally:
            for provider in saved:
                current=next(c for c in api('get','/customer-connections')['connections'] if c['provider']==provider)
                if current['configured']:api('post','/customer-connections/'+provider+'/remove',{'revision':current['revision']})
            browser.close()
    server.shutdown()

if __name__=='__main__':main()
