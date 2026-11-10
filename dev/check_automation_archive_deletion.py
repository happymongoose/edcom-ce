"""Local synthetic automation acceptance. Never sends mail or uses production."""
import argparse
import json
import socketserver
import threading
import time
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from check_ui_browser import LocalFrontend


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--fixture', type=Path, required=True)
    parser.add_argument('--results', type=Path, required=True)
    parser.add_argument('--immutable', action='store_true')
    args = parser.parse_args()
    fixture = json.loads(args.fixture.read_text())
    assert fixture['username'].endswith('@fixture.invalid')
    if args.immutable:
        LocalFrontend.target = ('edcom-ui-local-review', 8080)
    args.results.mkdir(parents=True, exist_ok=True)
    server = socketserver.ThreadingTCPServer(('127.0.0.1', 3000), LocalFrontend)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=['--disable-dev-shm-usage'])
        page = browser.new_page(viewport={'width':1440, 'height':900})
        page.set_default_timeout(15000)
        errors, failed = [], []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('requestfailed', lambda r: failed.append({'url':r.url.split('?')[0], 'error':r.failure}))
        base = 'http://localhost:3000'
        page.goto(base + '/login')
        page.get_by_label('Email Address', exact=True).fill(fixture['username'])
        page.get_by_label('Password', exact=True).fill(fixture['password'])
        page.get_by_role('button', name='Login', exact=True).click()
        expect(page.locator('#workspace-main')).to_be_visible()
        auth = page.request.post(base+'/api/login', data={'username':fixture['username'], 'password':fixture['password']}).json()
        headers = {'X-Auth-UID':auth['uid'], 'X-Auth-Cookie':auth['cookie']}
        def api(method, path, data=None):
            response = getattr(page.request, method)(base+'/api'+path, headers=headers, **({'data':data} if data is not None else {}))
            assert response.ok, (method, path, response.status)
            return response.json()
        automation = api('post','/automations',{'name':'Owned archive and deletion acceptance '+str(time.time_ns())})
        aid = automation['id']
        path = '/automations/'+aid
        nodes = [{'id':'s'+str(i), 'type':'wait_duration', 'label':'Wait '+str(i), 'duration':{'days':0,'hours':1,'minutes':0}} for i in range(1,31)]
        api('patch',path,{'draft':{'nodes':nodes}})
        def save():
            with page.expect_response(lambda r:r.request.method=='PATCH' and r.url.endswith('/api'+path)) as response:
                page.get_by_role('button',name='Save',exact=True).first.click()
            assert response.value.ok
            reminder = page.get_by_role('dialog',name='Draft saved',exact=True)
            expect(reminder).to_be_visible()
            reminder.get_by_role('button',name='Stay in draft',exact=True).click()
        def delete(sid):
            page.locator('[data-preview-node-id="'+sid+'"]').get_by_title('Delete step',exact=True).click()
            dialog = page.get_by_role('dialog',name='Delete step',exact=True)
            expect(dialog).to_be_visible()
            dialog.get_by_role('button',name='Delete step',exact=True).click()
            expect(dialog).not_to_be_visible()
        try:
            page.goto(base+path)
            page.get_by_role('button',name='Visual preview',exact=True).click()
            for sid in ('s15','s16','s22','s25','s8','s10','s29','s28'):
                delete(sid)
                nodes = [node for node in nodes if node['id']!=sid]
                actual = page.locator('.automation-visual-card').evaluate_all('(xs)=>xs.map(el=>el.dataset.previewNodeId)')
                assert actual == [node['id'] for node in nodes]
            save()
            assert api('get',path)['draft']['nodes'] == nodes
            page.reload()
            expect(page.locator('.automation-visual-card')).to_have_count(len(nodes))
            page.screenshot(path=str(args.results/'long-sequence.png'),full_page=False)
            # Shared final target: deleting it creates a normal End, then both
            # the preceding Go to and the explicit End can be removed visually.
            api('patch',path,{'draft':{'nodes':[{'id':'jump','type':'go_to','label':'Jump','target_node_id':'last'},nodes[-1] | {'id':'last'}]}})
            page.reload()
            delete('last')
            expect(page.locator('.automation-path-end-label[data-preview-node-id]')).to_have_count(1)
            delete('jump')
            expect(page.locator('.automation-visual-card')).to_have_count(0)
            ending = page.locator('.automation-path-end-label[data-preview-node-id]')
            end_id = ending.get_attribute('data-preview-node-id')
            delete(end_id)
            expect(page.get_by_role('button',name='Add first step',exact=True)).to_be_visible()
            save()
            assert api('get',path)['draft']['nodes'] == []
            # Email body/preheader remain editable during a test; restarting
            # retains subjects and settings with a new, empty cohort.
            email = api('post',path+'/emails',{'name':'Owned subject acceptance','type':'raw','subject':'Baseline','fromname':'Fixture','fromemail':'sender@fixture.invalid','returnpath':'sender@fixture.invalid','rawText':'<p>Original body</p>'})
            email_path = path+'/emails/'+email['id']
            tests_path = email_path+'/subject-tests'
            first = api('post',tests_path,{'action':'start','previous_id':None,'variants':[{'subject':'Original A','weight':50},{'subject':'Original B','weight':50}],'maximum_sends':20,'hours':12,'metric':'ctr'})
            page.goto(base+email_path)
            page.get_by_role('tab',name='Email details',exact=True).click()
            page.locator('#preheader').fill('Changed while testing')
            page.get_by_role('tab',name='Write',exact=True).click()
            code = page.locator('.CodeMirror')
            expect(code).to_be_visible()
            code.click()
            page.keyboard.press('ControlOrMeta+a')
            page.keyboard.type('<p>Changed body while testing</p>')
            with page.expect_response(lambda r:r.request.method=='PATCH' and r.url.endswith(email_path) and '/api/' in r.url) as response:
                page.get_by_role('button',name='Save',exact=True).first.click()
            assert response.value.ok
            saved = api('get','/studio'+email_path)
            assert saved['preheader']=='Changed while testing'
            assert saved['rawText']=='<p>Changed body while testing</p>'
            assert api('get',tests_path)[0]['id']==first['id']
            page.get_by_role('tab',name='Email details',exact=True).click()
            page.get_by_role('button',name='Restart test',exact=True).click()
            confirm = page.get_by_role('dialog',name='Confirm subject experiment',exact=True)
            confirm.get_by_role('button',name='Confirm',exact=True).click()
            expect(confirm).not_to_be_visible()
            tests = api('get',tests_path)
            fresh = next(test for test in tests if test['status']!='archived')
            assert fresh['id']!=first['id']
            assert [(v['subject'],v['weight']) for v in fresh['variants']]==[('Original A',50),('Original B',50)]
            assert all(v['assigned']==0 for v in fresh['statistics'])
            assert (fresh['maximum_sends'],fresh['hours'],fresh['metric'])==(20,12,'ctr')
            page.reload()
            page.get_by_role('tab',name='Email details',exact=True).click()
            expect(page.get_by_role('button',name='Restart test',exact=True)).to_be_visible()
            page.screenshot(path=str(args.results/'subject-restart.png'),full_page=False)
            # Archive from list, direct-route read-only, restore without publish.
            page.goto(base+'/automations')
            row = page.locator('tr').filter(has=page.locator('a[href="'+path+'"]'))
            row.get_by_role('button',name='Actions',exact=True).click()
            row.get_by_role('menuitem',name='Archive automation',exact=True).click()
            modal = page.get_by_role('dialog',name='Archive automation',exact=True)
            modal.get_by_role('button',name='Archive automation',exact=True).click()
            expect(row).to_have_count(0)
            page.get_by_role('tab',name='Archived',exact=False).click()
            expect(page.locator('a[href="'+path+'"]')).to_be_visible()
            page.locator('a[href="'+path+'"]').click()
            expect(page.get_by_role('heading',name='Archived automation',exact=True)).to_be_visible()
            expect(page.get_by_role('button',name='Save',exact=True)).to_have_count(0)
            assert api('get',path)['archived'] is True
            page.get_by_role('button',name='Restore automation',exact=True).click()
            expect(page.get_by_role('button',name='Save',exact=True).first).to_be_visible()
            restored = api('get',path)
            assert restored['archived'] is False and restored['status']=='draft'
            assert not restored.get('published_at') and not restored.get('enrolled_count')
            page.screenshot(path=str(args.results/'restored.png'),full_page=False)
            assert not errors, errors
            assert not failed, failed
            (args.results/'report.json').write_text(json.dumps({'automation_id':aid,'repeated_deletions':8,'saved_and_reloaded':True,'final_target_and_end_deleted':True,'archive_direct_route_restore':True,'body_preheader_edit_and_subject_restart':True,'console_errors':errors,'failed_requests':failed},indent=2))
        except Exception:
            page.screenshot(path=str(args.results/'failure.png'),full_page=False)
            print(page.locator('body').inner_text()[-1800:],flush=True)
            raise
        finally:
            browser.close()
    server.shutdown()

if __name__ == '__main__':
    main()
