"""Owned local editor acceptance; never sends mail or touches production."""
import json,os,re,socketserver,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from check_ui_browser import LocalFrontend
from audit_ui_visual import redact

f=json.loads(Path('/results/edcom-ui-visual-fixture.json').read_text())
assert f['username'].endswith('@fixture.invalid')
LocalFrontend.target=('edcom-ui-local-review',8080) if os.environ.get('EDCOM_UI_IMMUTABLE')=='1' else ('edcom-client',3000)
s=socketserver.ThreadingTCPServer(('127.0.0.1',3000),LocalFrontend);s.daemon_threads=True
threading.Thread(target=s.serve_forever,daemon=True).start()
out=Path('/results/edcom-experiments-browser');out.mkdir(exist_ok=True)
with sync_playwright() as p:
 b=p.chromium.launch(args=['--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':1000});errors=[]
 page.on('pageerror',lambda error:errors.append(str(error)))
 page.goto('http://localhost:3000/login');page.get_by_label('Email Address',exact=True).fill(f['username']);page.get_by_label('Password',exact=True).fill(f['password']);page.get_by_role('button',name='Login',exact=True).click();expect(page.locator('#workspace-main')).to_be_visible()
 page.goto('http://localhost:3000/broadcasts/template?id='+f['visual_id'])
 frame=page.frame_locator('iframe[title="Email visual editor"]')
 expect(frame.locator('.note-editable')).to_be_visible()
 baseline=frame.locator('.note-editable').inner_html();label='Owned link action acceptance '+str(time.time_ns())
 frame.locator('.note-editable').click();page.keyboard.press('Control+k')
 expect(frame.locator('#edcom-link-add')).to_be_visible()
 print('Actual Summernote link dialog loaded',flush=True)
 frame.locator('.note-link-text').fill(label)
 frame.locator('.note-link-url').fill('https://example.com/editor-acceptance')
 frame.locator('#edcom-link-add').fill('VIP, interested')
 frame.locator('#edcom-link-remove').fill('old')
 redact(page);page.screenshot(path=str(out/'classic-link-dialog.png'),full_page=True)
 frame.locator('.note-link-btn').click()
 anchor=frame.locator('.note-editable a',has_text=label)
 expect(anchor).to_have_attribute('data-edcom-add-tags','["vip","interested"]')
 expect(anchor).to_have_attribute('data-edcom-remove-tags','["old"]')
 frame.get_by_role('button',name=re.compile('^Undo')).click();expect(frame.locator('.note-editable')).to_have_js_property('innerHTML',baseline)
 frame.get_by_role('button',name=re.compile('^Redo')).click();expect(anchor).to_have_attribute('data-edcom-add-tags','["vip","interested"]')
 print('Actual editor insertion, single-command undo and redo retain both action attributes',flush=True)
 page.wait_for_timeout(3000);page.reload();expect(frame.locator('.note-editable')).to_be_visible()
 expect(anchor).to_have_attribute('data-edcom-add-tags','["vip","interested"]')
 print('Autosave and hard reload preserve link actions',flush=True)
 anchor.click();page.keyboard.press('Control+k');expect(frame.locator('#edcom-link-add')).to_have_value('vip, interested')
 frame.locator('#edcom-link-remove').fill('vip');frame.locator('.note-link-btn').click()
 expect(frame.locator('[role=alert]')).to_contain_text('both added and removed')
 frame.locator('#edcom-link-remove').fill('old')
 for width in (1440,768,390):
  page.set_viewport_size({'width':width,'height':844});page.wait_for_timeout(200)
  page.locator('iframe[title="Email visual editor"]').scroll_into_view_if_needed();frame.locator('.note-link-btn').scroll_into_view_if_needed()
  page.screenshot(path=str(out/('classic-link-'+str(width)+'.png')),full_page=True)
  print('Footer bounds',width,frame.locator('.note-link-btn').bounding_box(),flush=True)
  expect(frame.locator('.note-link-btn')).to_be_in_viewport()
 frame.locator('#edcom-link-add').fill('');frame.locator('#edcom-link-remove').fill('');frame.locator('.note-link-btn').click()
 expect(anchor).not_to_have_attribute('data-edcom-add-tags',re.compile('.+'))
 print('Edit, overlap validation, responsive footer and removing actions pass',flush=True)
 assert not errors,errors
 print('ERRORS',errors,flush=True)
 b.close()
s.shutdown()
