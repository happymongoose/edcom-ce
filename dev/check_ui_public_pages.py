"""Normal public-page rendering, separate from hostile email preview fixtures."""
import json,socketserver,threading
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend

root=Path('/results/edcom-ui-public-pages');assert (root/'confirmation.html').is_file() and (root/'success.html').is_file()
output=Path('/results/edcom-ui-public-browser');output.mkdir(exist_ok=True)
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
snapshots=ThreadingHTTPServer(('127.0.0.1',3100),partial(Quiet,directory=str(root)))
LocalFrontend.target=('edcom-ui-local-review',8080)
application=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);application.daemon_threads=True
for server in (snapshots,application):threading.Thread(target=server.serve_forever,daemon=True).start()
report={'status':'passed','public_posts_performed':0,'checks':[]}
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,args=['--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':320,'height':812})
    try:
        for name,url,title,confirm in (
            ('native-confirmation','http://127.0.0.1:3100/confirmation.html','Unsubscribe from email',True),
            ('native-success','http://127.0.0.1:3100/success.html','You have been unsubscribed',False),
            ('api-confirmation','http://localhost:3000/l?t=unsub&c=ui-public-visual-control&u=ui-public-owned-control','Unsubscribe from email',True)):
            response=page.goto(url);assert response.status==200
            expect(page.get_by_role('heading',name=title,exact=True)).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1')
            assert page.locator('script,iframe,.ed-sidebar,link[rel="stylesheet"]').count()==0
            assert page.locator('main').count()==1
            if confirm:
                assert page.locator('form').get_attribute('method').lower()=='post'
                assert page.get_by_role('button',name='Unsubscribe',exact=True).bounding_box()['height']>=44
                page.keyboard.press('Tab');expect(page.get_by_role('button',name='Unsubscribe',exact=True)).to_be_focused()
            else:assert page.locator('form').count()==0
            page.screenshot(path=str(output/(name+'.png')),full_page=True);report['checks'].append(name+': 320px, keyboard, headings, safe POST contract, no application chrome or external assets')
        browser.close()
    except BaseException as error:
        report['status']='failed';report['error']=str(error);page.screenshot(path=str(output/'failure.png'),full_page=True);raise
    finally:(output/'report.json').write_text(json.dumps(report,indent=2))
for server in (snapshots,application):server.shutdown()
print(json.dumps(report),flush=True)
