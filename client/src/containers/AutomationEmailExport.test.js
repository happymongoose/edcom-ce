import React from 'react';
import ReactDOM from 'react-dom';
import axios from 'axios';
import download from 'js-file-download';
import AutomationEmailExport, {exportMarkdown, htmlMarkdown, exportFilename, fenced, loadExport} from './AutomationEmailExport';
jest.mock('axios', () => ({get: jest.fn()}));
jest.mock('js-file-download', () => jest.fn());
const automation = {id: 'owned', name: 'Scorecard / MAT', published_revision: 4, stop_on_reply: true,
  draft: {nodes: [{id:'second',type:'send_email',automation_email_id:'b'}, {id:'first',type:'send_postmark',automation_email_id:'a'}, {id:'repeat',type:'send_email',automation_email_id:'b'}]},
  published: {nodes: [{id:'pub',type:'send_email',automation_email_id:'a'}, {id:'missing',email_id:'gone'}]}};
const emails = [{id:'a',name:'Alpha',subject:'Saved subject',fromname:'Sarah',fromemail:'sarah@example.com',replyto:'reply@example.com',returnpath:'sender@example.com',preheader:'Preview',type:'raw',rawText:'<h1>Hello {{First name}}</h1><p>Have <strong>this gift</strong>.</p><a href="https://example.com/gift?a=1&amp;b=2">Get it</a><img alt="Gift" src="https://example.com/gift.png">'},
  {id:'b',name:'Beta',type:'beefree',rawText:JSON.stringify({html:'<p>BeeFree body</p>',json:{}})}, {id:'z',name:'Unused Z',rawText:'<p>Old</p>'}, {id:'c',name:'Unused C',rawText:'<p>Older</p>'}];
afterEach(() => {jest.clearAllMocks();});
it('exports each used email once in saved workflow order, then alphabetic unused emails and missing references', () => {
  const output=exportMarkdown(automation,emails,[],{},new Date('2026-11-13T10:00:00Z'));
  expect(output.indexOf('### Email: Beta')).toBeLessThan(output.indexOf('### Email: Alpha'));
  expect(output.match(/### Email: Beta/g)).toHaveLength(1);
  expect(output.indexOf('### Email: Unused C')).toBeLessThan(output.indexOf('### Email: Unused Z'));
  expect(output).toContain('draft step 3 (repeat)');expect(output).toContain('published step 1 (pub)');
  expect(output).toContain('## Unavailable referenced emails');expect(output).toContain('gone');
  expect(output).toContain('2026-11-13T10:00:00.000Z');expect(output).toContain('Published revision: 4');
  expect(output).toContain('Delivery service: Postmark, EDCOM account route');
});
it('preserves sender metadata, all subject variants, variables, formatted text and original destinations', () => {
  const tests={a:[{id:'experiment',status:'collecting',variants:[{id:'one',subject:'Subject A'},{id:'two',subject:'Subject B'}]}]};
  const output=exportMarkdown(automation,emails,[],tests);
  ['From name: Sarah','From address: sarah@example.com','Sender address: sender@example.com','Reply-To: reply@example.com','Preheader: Preview','Subject A','Subject B','{{First name}}','**this gift**','[Get it](<https://example.com/gift?a=1&b=2>)','![Gift](<https://example.com/gift.png>)','BeeFree body','#### Saved source'].forEach(value=>expect(output).toContain(value));
  expect(output).not.toContain('trackingid=');
  expect(htmlMarkdown('<p>{{first_name, default=Friend}}</p>')).toBe('{{first_name, default=Friend}}');
});
it('exports legacy rich text and nested columns, buttons and images while retaining saved source', () => {
  const legacy={id:'l',name:'Legacy',type:'',rawText:'<p>Hello</p>',parts:[{type:'Columns',parts:[[{type:'Text',content:{blocks:[{key:'x',text:'Rich text',type:'unstyled',depth:0,inlineStyleRanges:[],entityRanges:[]}],entityMap:{}}}],[{type:'Button',text:'Gift button',link:'https://example.com/resource'},{type:'Image',src:'https://example.com/pic.png',alt:'Picture'}]]}]};
  const output=exportMarkdown({id:'a'},[legacy]);
  ['Rich text','[Gift button](<https://example.com/resource>)','![Picture](<https://example.com/pic.png>)','"type": "Columns"'].forEach(value=>expect(output).toContain(value));
});
it('preserves source when HTML is complex or invalid BeeFree, with fences safe for embedded backticks', () => {
  const source='```\n# owner content\n````';expect(fenced(source)).toBe('`````\n'+source+'\n`````');
  const output=exportMarkdown({id:'a'},[{id:'bad',type:'beefree',rawText:'invalid ``` JSON'}]);
  expect(output).toContain('could not be converted');expect(output).toContain('invalid ``` JSON');
});
it('distinguishes the saved draft body from a differing live body and includes a stored text alternative', () => {
  const output=exportMarkdown({id:'a'},[{id:'e',rawText:'<p>Draft</p>',plainText:'Text alternative'}],[{id:'e',rawText:'<p>Live</p>'}]);
  expect(output).toContain('Earlier saved body (differs from saved draft)');
  expect(exportMarkdown({id:'a',published_at:'2026-11-13',published:{nodes:[{type:'send_email',automation_email_id:'e'}]}},[{id:'e',rawText:'Draft'}],[{id:'e',rawText:'Live'}])).toContain('Published body (differs from saved draft)');expect(output).toContain('Text alternative');
  expect(output).toContain('Unsaved edits are excluded');expect(output).toContain('Draft');expect(output).toContain('Live');
});
it('converts content inertly, excludes executable readable markup and avoids unsafe Markdown destinations', () => {
  window.ownedExportCanary=0;
  const result=htmlMarkdown('<script>window.ownedExportCanary=1</script><p onclick="window.ownedExportCanary=1">Hello</p><a href="javascript:alert(1)">Bad</a><ol><li>First</li><li>Second</li></ol>');
  expect(window.ownedExportCanary).toBe(0);expect(result).not.toContain('<script>');expect(result).not.toContain('](<javascript:');expect(result).toContain('1. First');
});
it('handles an empty automation, absent optional data, Unicode and safe download names', () => {
  expect(exportMarkdown({id:'a',name:'SEMH é'},[])).toContain('SEMH é');
  expect(exportMarkdown({id:'a'},[])).toContain('No emails in this section.');
  expect(exportFilename({id:'a/../../b',name:'../Scorecard: MAT'})).toBe('Scorecard-MAT-ab.md');
});
it('loads only saved account-scoped GET APIs, including all subject tests, without mutation', async () => {
  axios.get.mockImplementation(url=>Promise.resolve({data:url==='/api/automations/owned'?automation:url.includes('subject-tests')?[]:emails}));
  const result=await loadExport('owned');expect(result.automation).toBe(automation);
  expect(axios.get.mock.calls.map(call=>call[0])).toContain('/api/studio/automations/owned/emails');
  expect(axios.get).toHaveBeenCalledTimes(7);
});
it('downloads only after all requests succeed and shows loading/error states with no partial file on failure', async () => {
  const root=document.createElement('div');document.body.appendChild(root);
  let finish;axios.get.mockImplementation(()=>new Promise(resolve=>{finish=resolve;}));
  const component=ReactDOM.render(<AutomationEmailExport automationId="owned" />,root);
  component.export();expect(root.textContent).toContain('Preparing the Markdown download');expect(root.querySelector('button').disabled).toBe(true);expect(download).not.toHaveBeenCalled();
  finish({data:[]}); // Other pending snapshot requests intentionally remain pending; remount a failure control.
  ReactDOM.unmountComponentAtNode(root);
  axios.get.mockImplementation(()=>Promise.reject(new Error('denied')));
  const failure=ReactDOM.render(<AutomationEmailExport automationId="other" />,root);await failure.export();
  expect(root.querySelector('[role=alert]').textContent).toContain('No file was downloaded');expect(download).not.toHaveBeenCalled();
  axios.get.mockImplementation(url=>Promise.resolve({data:url==='/api/automations/owned'?automation:[]}));
  ReactDOM.unmountComponentAtNode(root);const success=ReactDOM.render(<AutomationEmailExport automationId="owned" />,root);await success.export();
  expect(download).toHaveBeenCalledTimes(1);expect(download.mock.calls[0][1]).toBe('Scorecard-MAT-owned.md');
  ReactDOM.unmountComponentAtNode(root);document.body.removeChild(root);
});
