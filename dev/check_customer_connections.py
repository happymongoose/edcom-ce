"""Local-only customer connection and unsubscribe editing acceptance; no external sends."""
import argparse
import json
import socketserver
import threading
import time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--fixture',type=Path,required=True)
    parser.add_argument('--results',type=Path,required=True)
    parser.add_argument('--immutable',action='store_true')
    args=parser.parse_args();f=json.loads(args.fixture.read_text())
    assert f['username'].endswith('@fixture.invalid')
    if args.immutable:LocalFrontend.target=('edcom-ui-local-review',8080)
    args.results.mkdir(exist_ok=True,parents=True)
    server=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend)
    server.daemon_threads=True;threading.Thread(target=server.serve_forever,daemon=True).start()
    with sync_playwright() as p:
        browser=p.chromium.launch(args=['--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':1440,'height':1000});page.set_default_timeout(15000)
        errors=[];failed=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('requestfailed',lambda r:failed.append({'path':r.url.split('?')[0],'failure':r.failure}))
        base='http://localhost:3000'
        page.goto(base+'/login');page.get_by_label('Email Address',exact=True).fill(f['username']);page.get_by_label('Password',exact=True).fill(f['password']);page.get_by_role('button',name='Login',exact=True).click();expect(page.locator('#workspace-main')).to_be_visible()
        auth=page.request.post(base+'/api/login',data={'username':f['username'],'password':f['password']}).json()
        headers={'X-Auth-UID':auth['uid'],'X-Auth-Cookie':auth['cookie'],'X-Customer-Connection-Action':'1'}
        def api(method,path,data=None):
            result=getattr(page.request,method)(base+'/api'+path,headers=headers,**({'data':data} if data is not None else {}))
            assert result.ok,(path,result.status)
            return result.json()
        def read(provider):return next(c for c in api('get','/customer-connections')['connections'] if c['provider']==provider)
        def section(provider):return page.locator('[aria-labelledby="'+provider+'-title"]')
        def save(provider):
            with page.expect_response(lambda r:r.request.method=='PUT' and r.url.endswith('/customer-connections/'+provider)) as response:
                section(provider).get_by_role('button',name='Save '+('Postmark' if provider=='postmark' else 'ntfy')+' connection',exact=True).click()
            assert response.value.ok
            expect(section(provider).get_by_text('Connection saved. It has not been verified with the provider.',exact=True)).to_be_visible()
            return response.value.json()
        try:
            for provider in ('postmark','ntfy'):
                c=read(provider)
                if c['configured']:api('post','/customer-connections/'+provider+'/remove',{'revision':c['revision']})
            page.goto(base+'/workspace/settings');page.get_by_role('link',name='Postmark and ntfy connections',exact=False).click()
            expect(page.get_by_role('heading',name='Connections',exact=True)).to_be_visible()
            page.get_by_label('SMTP username / access key',exact=True).fill('owned-ui-access')
            page.locator('#postmark-password').fill('owned-ui-smtp-secret')
            first=save('postmark');assert first['configured'] and not first['verified'];assert 'owned-ui-smtp-secret' not in json.dumps(first)
            expect(page.locator('#postmark-password')).to_have_value('')
            page.locator('#ntfy-token').fill('owned-ui-token');page.get_by_label('Default topic (optional)',exact=True).fill('owned-test-topic');save('ntfy')
            page.reload();expect(section('postmark').get_by_role('status',exact=False).filter(has_text='Saved')).to_be_visible();expect(page.locator('#postmark-password')).to_have_value('');expect(page.locator('#ntfy-token')).to_have_value('')
            page.get_by_label('Authentication',exact=True).select_option('password');page.locator('#ntfy-username').fill('owned-user');page.locator('#ntfy-password').fill('owned-ui-password');save('ntfy')
            c=read('ntfy');assert c['config']['auth_mode']=='password'
            page.get_by_label('Default topic (optional)',exact=True).fill('changed-owned-topic');save('ntfy')
            # Changing the server requires re-entry; browser validation blocks
            # submitting a retained password to the new destination.
            page.get_by_label('Server URL',exact=True).fill('https://notify.example.com')
            section('ntfy').get_by_role('button',name='Save ntfy connection',exact=True).click()
            assert page.locator('#ntfy-password').evaluate('(el)=>el.validity.valueMissing')
            section('ntfy').get_by_role('button',name='Cancel changes',exact=True).click();expect(page.locator('#ntfy-password')).to_have_value('')
            # Real server-side validation remains visible and recoverable.
            page.get_by_label('Server URL',exact=True).fill('http://notify.example.com');page.locator('#ntfy-password').fill('owned-ui-password')
            section('ntfy').get_by_role('button',name='Save ntfy connection',exact=True).click();expect(section('ntfy').get_by_role('alert')).to_contain_text('public HTTPS')
            section('ntfy').get_by_role('button',name='Cancel changes',exact=True).click()
            # Another client wins; a stale save must not overwrite it.
            c=read('ntfy');api('put','/customer-connections/ntfy',{'revision':c['revision'],**c['config'],'default_topic':'newer-client-topic'})
            section('ntfy').get_by_role('button',name='Save ntfy connection',exact=True).click();expect(section('ntfy').get_by_role('alert')).to_contain_text('Reload')
            page.reload();expect(page.get_by_label('Default topic (optional)',exact=True)).to_have_value('newer-client-topic')
            page.screenshot(path=str(args.results/'connections.png'),full_page=True)
            page.set_viewport_size({'width':390,'height':844});expect(section('ntfy')).to_be_visible();page.screenshot(path=str(args.results/'connections-narrow.png'),full_page=True);page.set_viewport_size({'width':1440,'height':1000})
            for provider,title in (('postmark','Postmark'),('ntfy','ntfy')):
                section(provider).get_by_role('button',name='Remove '+title+' connection',exact=True).click()
                modal=page.get_by_role('dialog',name='Remove '+title+' connection',exact=True)
                modal.get_by_role('button',name='Cancel',exact=True).click();assert read(provider)['configured']
                section(provider).get_by_role('button',name='Remove '+title+' connection',exact=True).click()
                page.get_by_role('dialog',name='Remove '+title+' connection',exact=True).get_by_role('button',name='Remove connection',exact=True).click()
                expect(section(provider).get_by_role('status').filter(has_text='Not configured')).to_be_visible();assert not read(provider)['configured']
            a=api('post','/automations',{'name':'Owned unsubscribe editor acceptance '+str(time.time_ns())});aid=a['id']
            page.goto(base+'/automations/'+aid);page.get_by_role('button',name='Add first step',exact=True).click();page.locator('[data-node-type="unsubscribe_contact"]').click()
            modal=page.get_by_role('dialog',name='Add step',exact=True);expect(modal).to_contain_text('across this customer account');modal.get_by_role('button',name='Save step',exact=True).click()
            expect(page.get_by_role('button',name='Edit Unsubscribe contact step 1:',exact=False)).to_be_visible()
            with page.expect_response(lambda r:r.request.method=='PATCH' and r.url.endswith('/api/automations/'+aid)) as response:
                page.get_by_role('button',name='Save',exact=True).first.click()
            assert response.value.ok
            page.get_by_role('dialog',name='Draft saved',exact=True).get_by_role('button',name='Stay in draft',exact=True).click()
            page.reload();expect(page.get_by_role('button',name='Edit Unsubscribe contact step 1:',exact=False)).to_be_visible()
            saved=api('get','/automations/'+aid);assert saved['draft']['nodes'][0]['type']=='unsubscribe_contact' and not saved.get('published_at')
            page.screenshot(path=str(args.results/'unsubscribe.png'),full_page=False)
            assert not errors,errors;assert not failed,failed
            (args.results/'report.json').write_text(json.dumps({'owner':f.get('customer_id'),'automation_id':aid,'postmark_save_reload':True,'ntfy_both_auth_modes':True,'secret_preservation_and_removal':True,'validation_and_stale_revision':True,'unsubscribe_draft_save_reload':True,'no_publication_or_sends':True,'console_errors':errors,'failed_requests':failed},indent=2))
        except Exception:
            page.screenshot(path=str(args.results/'failure.png'),full_page=True);print(page.locator('body').inner_text()[-1800:],flush=True);raise
        finally:browser.close()
    server.shutdown()

if __name__=='__main__':main()
