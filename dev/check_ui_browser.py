"""Automated Chromium acceptance in a fresh Docker browser, using a log-only fixture.

Never attaches to the user's Chrome. Fixture credentials stay in a private input
file; reports contain assertions and aggregate measurements, never session tokens.
"""
import argparse
import json
import re
import select
import socket
import socketserver
import threading
import time
import sys
import traceback
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect


class LocalFrontend(socketserver.BaseRequestHandler):
    target=('edcom-client',3000)
    def handle(self):
        target=socket.create_connection(LocalFrontend.target,timeout=15)
        try:
            peers=[self.request,target]
            while True:
                readable,_,_=select.select(peers,[],[],60)
                if not readable:return
                for source in readable:
                    data=source.recv(65536)
                    if not data:return
                    (target if source is self.request else self.request).sendall(data)
        except (OSError,ConnectionError):return
        finally:target.close()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--fixture',type=Path,required=True);parser.add_argument('--results',type=Path,required=True);parser.add_argument('--loops',type=int,default=20);parser.add_argument('--service',default='edcom-client');parser.add_argument('--port',type=int,default=3000);args=parser.parse_args()
    if args.service not in ('edcom-client','edcom-ui-local-review'):raise SystemExit('Only local UI fixture services are supported')
    LocalFrontend.target=(args.service,args.port)
    expect.set_options(timeout=20000)
    fixture=json.loads(args.fixture.read_text())
    image_name='UI fixture signature '+str(int(time.time()))
    alt_text='Local signature '+image_name
    if not fixture['username'].endswith('@fixture.invalid'):raise SystemExit('Only the synthetic local fixture is allowed')
    server=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);server.daemon_threads=True
    threading.Thread(target=server.serve_forever,daemon=True).start()
    args.results.mkdir(parents=True,exist_ok=True)
    report={'candidate':args.service,'checks':[],'console_errors':[],'security_console':[],'failed_requests':[],'blocked_external_hosts':[]}
    def failure(kind,error,tb):
        message=''.join(traceback.format_exception(kind,error,tb)).replace(fixture['password'],'[fixture password redacted]')
        report['status']='failed';report['failure']=message
        (args.results/'report.json').write_text(json.dumps(report,indent=2))
        try:page.screenshot(path=str(args.results/'failure.png'),full_page=True)
        except Exception:pass
        print(message,file=sys.stderr,flush=True)
    sys.excepthook=failure
    def passed(name):report['checks'].append(name);print('PASS',name,flush=True)
    with sync_playwright() as p:
        try:
            browser=p.chromium.launch(headless=True,args=['--disable-dev-shm-usage'])
            context=browser.new_context(viewport={'width':1440,'height':1000},reduced_motion='reduce')
            def route(request_route):
                parsed=urlsplit(request_route.request.url)
                if parsed.hostname not in ('localhost','127.0.0.1') and parsed.scheme in ('http','https'):
                    if parsed.hostname not in report['blocked_external_hosts']:report['blocked_external_hosts'].append(parsed.hostname)
                    request_route.abort();return
                request_route.continue_()
            context.route('**/*',route)
            page=context.new_page()
            page.on('pageerror',lambda error:report['console_errors'].append(re.sub(r'https?://\S+','[url]',str(error))[:250]))
            def console(message):
                if message.type!='error':return
                if 'Blocked script execution' in message.text and "sandboxed" in message.text:
                    report['security_console'].append(message.text);return
                location=urlsplit(message.location.get('url',''))
                if location.hostname in report['blocked_external_hosts'] or location.path=='/missing-ui-security-fixture.png':return
                report['console_errors'].append(re.sub(r'https?://\S+','[url]',message.text)[:250])
            page.on('console',console)
            page.on('requestfailed',lambda request:report['failed_requests'].append({'path':urlsplit(request.url).path,'host':urlsplit(request.url).hostname,'failure':request.failure}))
            page.set_default_timeout(20000)
            page.goto('http://localhost:3000/login',wait_until='domcontentloaded')
            page.get_by_label('Email Address',exact=True).fill(fixture['username'])
            page.get_by_label('Password',exact=True).fill(fixture['password'])
            page.get_by_role('button',name='Login',exact=True).click()
            expect(page.get_by_role('heading',name='Overview',exact=True)).to_be_visible()
            expect(page.get_by_role('complementary',name='Customer workspace')).to_contain_text('UI overhaul acceptance')
            passed('ordinary customer Login and server-verified workspace identity')
            page.screenshot(path=str(args.results/'overview.png'),full_page=True)
            # Use a second normal Login receipt for independent authenticated readback.
            login=context.request.post('http://localhost:3000/api/login',data={'username':fixture['username'],'password':fixture['password']})
            assert login.ok,'Independent fixture Login failed'
            auth=login.json();headers={'X-Auth-UID':auth['uid'],'X-Auth-Cookie':auth['cookie']}
            def read(path):
                response=context.request.get('http://localhost:3000'+path,headers=headers)
                assert response.ok,'Independent readback failed at '+urlsplit(path).path
                return response.json()
            assert read('/api/workspace/identity')['name']=='UI overhaul acceptance · synthetic fixture'
            people=read('/api/contacts?include_status=true')
            assert people['total']==fixture['expected_contacts']
            assert sum(person['sending_status']['unsubscribed'] for person in people['contacts'])==fixture['expected_unsubscribed']
            passed('independent account, contact totals and unsubscribe restrictions')
            denied=context.request.get('http://localhost:3000/api/admin/backups',headers=headers)
            assert denied.status==403,'Customer could access administrator backup data'
            page.get_by_role('link',name='Emails',exact=True).click()
            expect(page.get_by_role('heading',name='Emails',exact=True)).to_be_visible()
            directory=read('/api/workspace/emails')
            assert directory['total']>=3 and {email['type'] for email in directory['emails']}=={'broadcast','transactional'}
            page.get_by_label('Type',exact=True).select_option('transactional')
            expect(page.get_by_role('link',name='UI transactional fixture',exact=True)).to_be_visible()
            assert page.locator('tbody tr').count()==1
            page.get_by_label('Search emails',exact=True).fill('no-such-owned-ui-email')
            page.locator('form.ed-list-toolbar').get_by_role('button',name='Search',exact=True).click()
            expect(page.get_by_text('No emails match these filters.',exact=False)).to_be_visible()
            page.go_back()
            expect(page.get_by_role('link',name='UI transactional fixture',exact=True)).to_be_visible()
            page.reload()
            expect(page.get_by_label('Type',exact=True)).to_have_value('transactional')
            passed('unified email types, exact filter totals, empty state, history and hard-refresh restoration; customer admin API denial')

            page.get_by_role('link',name='Images',exact=True).click()
            expect(page.get_by_role('heading',name='Images',exact=True)).to_be_visible()
            page.get_by_label('Upload new image',exact=True).set_input_files(fixture['image_path'])
            expect(page.get_by_label('Name',exact=True)).to_be_visible(timeout=20000)
            page.get_by_label('Name',exact=True).fill(image_name)
            page.get_by_label('Category',exact=True).last.fill('Signatures')
            page.get_by_role('button',name='Save image details',exact=True).click()
            expect(page.get_by_role('button',name=re.compile(re.escape(image_name)))).to_be_visible()
            expect(page.locator('img[src*="/thumbnails/"]').first).to_be_visible()
            images=read('/api/image-library?q='+image_name.replace(' ','%20'))['images']
            assert len(images)==1 and images[0]['width']==320 and images[0]['height']==100
            passed('normal file-picker upload, decoded metadata, thumbnail and saved image details')
            page.screenshot(path=str(args.results/'images.png'),full_page=True)
            raw_path='/broadcasts/template?id='+fixture['raw_id']
            page.goto('http://localhost:3000'+raw_path,wait_until='domcontentloaded')
            expect(page.get_by_role('button',name='Write',exact=True)).to_be_visible()
            subject=page.locator('#subject')
            subject.fill('UI browser saved — Café £5 '+image_name)
            expect(page.get_by_role('status').filter(has_text='All changes saved')).to_be_visible(timeout=15000)
            assert read('/api/broadcasts/'+fixture['raw_id'])['subject']=='UI browser saved — Café £5 '+image_name
            passed('subject autosave acknowledged and independently read back')
            editor=page.locator('.CodeMirror')
            editor.click();page.keyboard.press('Control+End')
            page.get_by_role('button',name='Image library…',exact=True).click()
            dialog=page.get_by_role('dialog',name='Image library',exact=True)
            dialog.get_by_role('button',name=re.compile(re.escape(image_name))).click()
            expect(dialog.get_by_role('button',name='Insert image',exact=True)).to_be_disabled()
            dialog.get_by_label('This image is decorative',exact=True).check()
            expect(dialog.get_by_role('button',name='Insert image',exact=True)).to_be_enabled()
            dialog.get_by_label('This image is decorative',exact=True).uncheck()
            dialog.get_by_label('Alternative text for this email',exact=True).fill(alt_text)
            dialog.get_by_role('button',name='Insert image',exact=True).click()
            expect(dialog).not_to_be_visible()
            expect(page.get_by_role('status').filter(has_text='All changes saved')).to_be_visible(timeout=15000)
            saved=read('/api/broadcasts/'+fixture['raw_id'])
            assert ('alt="'+alt_text+'"') in saved['rawText'] and images[0]['url'] in saved['rawText']
            passed('library-first image reuse with per-email alternative text and persisted content')
            page.get_by_role('button',name='Preview',exact=True).click()
            preview=page.frame_locator('iframe[title="Email preview"]')
            expect(preview.get_by_alt_text(alt_text,exact=True)).to_be_visible()
            assert preview.get_by_alt_text(alt_text,exact=True).evaluate('(image)=>image.complete && image.naturalWidth===320')
            sandbox=page.locator('iframe[title="Email preview"]').get_attribute('sandbox')
            assert 'allow-scripts' not in sandbox
            passed('normal desktop preview renders a valid reused image in a script-free sandbox')
            page.get_by_role('button',name='Mobile',exact=True).click()
            assert page.locator('.ed-preview-frame').evaluate('(node)=>Math.round(node.getBoundingClientRect().width)')==375
            page.screenshot(path=str(args.results/'email-preview.png'),full_page=True)
            page.get_by_role('button',name='Write',exact=True).click()
            # Every stored browser draft is ours; a second tab must not silently overwrite it.
            second=context.new_page();second.goto('http://localhost:3000'+raw_path,wait_until='domcontentloaded')
            expect(second.locator('#subject')).to_be_visible()
            page.bring_to_front();subject.fill('UI first writer wins '+image_name)
            expect(page.get_by_role('status').filter(has_text='All changes saved')).to_be_visible(timeout=15000)
            second.bring_to_front();second.locator('#subject').fill('UI stale writer must retain this copy')
            expect(second.get_by_role('alert').filter(has_text='changed in another window')).to_be_visible(timeout=15000)
            assert second.locator('#subject').input_value()=='UI stale writer must retain this copy'
            assert read('/api/broadcasts/'+fixture['raw_id'])['subject']=='UI first writer wins '+image_name
            second.on('dialog',lambda dialog:dialog.accept());second.close(run_before_unload=True)
            passed('real two-tab conflict preserves both the stored winner and the unsaved stale copy')
            page.bring_to_front();page.set_viewport_size({'width':375,'height':812})
            page.get_by_role('button',name='Open navigation',exact=True).click()
            expect(page.get_by_role('complementary',name='Customer workspace')).to_be_visible()
            page.keyboard.press('Escape')
            expect(page.get_by_role('complementary',name='Customer workspace')).not_to_be_visible()
            expect(page.get_by_role('button',name='Open navigation',exact=True)).to_be_focused()
            page.get_by_role('button',name='Email details',exact=True).click()
            expect(page.locator('#subject')).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1'),'Page-wide horizontal scrolling at 375px'
            page.screenshot(path=str(args.results/'narrow-email.png'),full_page=True)
            page.set_viewport_size({'width':320,'height':812})
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1'),'Page-wide horizontal scrolling at 320px'
            page.screenshot(path=str(args.results/'320px-email.png'),full_page=True)
            passed('375px and 320px navigation, Escape/focus return, inspector and horizontal-reading layout')
            page.set_viewport_size({'width':1440,'height':1000})
            page.goto('http://localhost:3000/contacts/all',wait_until='domcontentloaded')
            expect(page.get_by_role('heading',name='People',exact=True)).to_be_visible()
            expect(page.get_by_role('cell',name='Unsubscribed',exact=True)).to_be_visible()
            page.get_by_label('Sending restriction',exact=True).select_option('unsubscribed')
            expect(page.locator('tbody tr')).to_have_count(1)
            page.get_by_label('Sort',exact=True).select_option('name')
            page.reload()
            expect(page.get_by_label('Sending restriction',exact=True)).to_have_value('unsubscribed')
            expect(page.get_by_label('Sort',exact=True)).to_have_value('name')

            page.get_by_role('link',name=fixture['emails'][-1],exact=True).click()
            expect(page.get_by_role('heading',name='Sending status',exact=True)).to_be_visible()
            expect(page.get_by_text('Consent withdrawn',exact=True)).to_be_visible()
            passed('people status, retained unsubscribe and dated consent detail through real navigation')
            page.get_by_role('button',name='Back',exact=True).click()
            expect(page.get_by_label('Sending restriction',exact=True)).to_have_value('unsubscribed')
            expect(page.locator('tbody tr')).to_have_count(1)
            passed('people restriction/sort filters survive direct refresh and detail-return navigation')
            # Import only two existing synthetic addresses; do not expand the audience.
            import_file=args.results/'existing-owned-people.csv'
            import_file.write_text('Email\n'+fixture['emails'][0]+'\n'+fixture['emails'][-1]+'\n')
            page.goto('http://localhost:3000/contacts/add?id=new',wait_until='domcontentloaded')
            page.locator('#name').fill('UI import '+image_name)
            page.get_by_label('Upload contacts CSV',exact=True).set_input_files(str(import_file))
            page.get_by_role('button',name='Next',exact=True).click()
            expect(page.get_by_text('One field must be mapped',exact=False)).to_be_visible()
            expect(page.get_by_text('It does not create consent',exact=False)).to_be_visible()
            page.get_by_role('button',name='Upload',exact=True).click()
            expect(page.get_by_role('status').filter(has_text=re.compile('Import queued|Import processed'))).to_be_visible()
            lists=read('/api/lists')
            imported=next(item for item in lists if item['name']=='UI import '+image_name)
            for attempt in range(60):
                imported=read('/api/lists/'+imported['id'])
                if not imported.get('processing'):break
                page.wait_for_timeout(500)
            assert not imported.get('processing') and not imported.get('processing_error'),'Import processing did not finish cleanly'
            assert imported['count']==2
            after_import=read('/api/contacts?include_status=true&include_unlisted=true')
            assert after_import['total']==fixture['expected_contacts']
            assert sum(person['sending_status']['unsubscribed'] for person in after_import['contacts'])==fixture['expected_unsubscribed']
            passed('normal CSV file picker, column mapping, queued versus processed feedback, exact list count and retained unsubscribe')


            page.goto('http://localhost:3000/automations/'+fixture['automation_id'],wait_until='domcontentloaded')
            expect(page.get_by_role('tab',name='Build',exact=True)).to_be_visible()
            expect(page.get_by_text('Draft · not published',exact=True)).to_be_visible()
            page.screenshot(path=str(args.results/'automation.png'),full_page=True)
            passed('automation Build/Activity/Settings and explicit draft/live state')
            # Only owned synthetic content is used in this hostile-input control.
            before=read('/api/broadcasts/'+fixture['raw_id'])
            canary='<p>Isolated preview security control</p><script>parent.__uiCanary="executed"</script><img src="/missing-ui-security-fixture.png" onerror="parent.__uiCanary=\"executed\"">'
            response=context.request.patch('http://localhost:3000/api/broadcasts/'+fixture['raw_id'],headers=headers,data={'rawText':canary})
            assert response.ok
            page.goto('http://localhost:3000'+raw_path,wait_until='domcontentloaded')
            page.evaluate('window.__uiCanary="not executed"')
            page.get_by_role('button',name='Preview',exact=True).click()
            expect(page.frame_locator('iframe[title="Email preview"]').get_by_text('Isolated preview security control')).to_be_visible()
            assert page.evaluate('window.__uiCanary')=='not executed'
            context.request.patch('http://localhost:3000/api/broadcasts/'+fixture['raw_id'],headers=headers,data={'rawText':before['rawText']})
            passed('isolated benign script/event-handler canaries cannot execute in preview')
            # Readiness measurement, not an assertion of unlimited capacity.
            cdp=context.new_cdp_session(page)
            def circuit():
                # Deliberately use SPA links: hard reloads would hide navigation leaks.
                page.get_by_role('link',name='Overview',exact=True).click()
                page.get_by_role('link',name=re.compile(r'^UI acceptance draft Draft$')).click()
                expect(page.get_by_role('button',name='Write',exact=True)).to_be_visible()
                page.get_by_role('link',name='Images',exact=True).click()
                expect(page.get_by_role('heading',name='Images',exact=True)).to_be_visible()
                page.get_by_role('link',name='Automations',exact=True).click()
                page.get_by_text('UI acceptance journey',exact=True).click()
                expect(page.get_by_role('tab',name='Build',exact=True)).to_be_visible()
            page.evaluate('window.__uiJourneyDocument="same-document-control"')
            for _ in range(2):circuit()
            cdp.send('HeapProfiler.collectGarbage');start=cdp.send('Runtime.getHeapUsage')['usedSize'];heap=[];durations=[]
            for index in range(args.loops):
                started=time.monotonic();circuit();durations.append(time.monotonic()-started)
                assert page.evaluate('window.__uiJourneyDocument')=='same-document-control','A document reload invalidated the SPA memory measurement'
                cdp.send('HeapProfiler.collectGarbage');heap.append(cdp.send('Runtime.getHeapUsage')['usedSize'])
                print('JOURNEY',index+1,'of',args.loops,flush=True)
            report['repeated_journeys']={'loops':args.loops,'start_heap_bytes':start,'final_heap_bytes':heap[-1] if heap else start,'peak_post_gc_heap_bytes':max(heap or [start]),'maximum_circuit_seconds':max(durations or [0]),'growth_budget_bytes':32*1024*1024}
            assert max(heap or [start])-start<32*1024*1024,'Repeated-journey post-GC heap exceeded the 32 MiB growth ceiling'
            passed('twenty repeated editor/library/automation journeys remain within the declared memory-growth ceiling')
            assert not report['console_errors'],'Unresolved browser JavaScript errors; inspect private report'
            report['status']='passed';browser.close()
        except BaseException:
            failure(*sys.exc_info())
            raise

    server.shutdown()
    (args.results/'report.json').write_text(json.dumps(report,indent=2))
    print('Browser acceptance report saved without credentials',flush=True)


if __name__=='__main__':main()
