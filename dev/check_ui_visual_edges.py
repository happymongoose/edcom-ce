"""Inspect narrow iframe painting and real drag events on local owned records."""
import json,socketserver,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend
from audit_ui_visual import redact

f=json.loads(Path('/results/edcom-ui-visual-fixture.json').read_text())
LocalFrontend.target=('edcom-ui-local-review',8080)
s=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);s.daemon_threads=True
threading.Thread(target=s.serve_forever,daemon=True).start()
with sync_playwright() as p:
 b=p.chromium.launch(args=['--disable-dev-shm-usage']);page=b.new_page(viewport={'width':390,'height':844})
 page.goto('http://localhost:3000/login');page.get_by_label('Email Address',exact=True).fill(f['username']);page.get_by_label('Password',exact=True).fill(f['password']);page.get_by_role('button',name='Login',exact=True).click();expect(page.locator('#workspace-main')).to_be_visible()
 page.goto('http://localhost:3000/broadcasts/template?id='+f['raw_id']);expect(page.locator('iframe[title=rawPreview]')).to_be_visible();page.wait_for_timeout(1500)
 frame=page.locator('iframe[title=rawPreview]');frame.scroll_into_view_if_needed();page.wait_for_timeout(300)
 expect(page.frame_locator('iframe[title=rawPreview]').locator('body')).to_contain_text('Local UI acceptance')
 redact(page);page.screenshot(path='/results/edcom-ui-raw-mobile-viewport.png')
 print('Raw preview frame has expected visible content',frame.bounding_box(),flush=True)
 page.goto('http://localhost:3000/forms/edit?id='+f['form_id']);source=page.locator('img.part[alt=Headline]');expect(source).to_be_visible();target=page.locator('#Viewer')
 # The candidate's contained drawer keeps source and destination within reach.
 page.evaluate('scrollTo(0,document.querySelector("#PartDrawer").getBoundingClientRect().top+scrollY-80)')
 source.drag_to(target);expect(target).not_to_contain_text('Your template is empty!')
 page.screenshot(path='/results/edcom-ui-form-mobile-drag.png',full_page=True)
 print('Actual narrow drag succeeded with contained drawer',flush=True)
 b.close()
s.shutdown()
