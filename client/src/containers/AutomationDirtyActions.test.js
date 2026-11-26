import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import axios from 'axios';
import Automation from './Automation';
import AutomationEmailTextTransfer from './AutomationEmailTextTransfer';
import AutomationWorkflowEditor from './AutomationWorkflowEditor';

jest.mock('axios', () => ({get: jest.fn(), patch: jest.fn(), post: jest.fn()}));
jest.mock('react-select2-wrapper', () => () => null);
jest.mock('../utils/notify', () => ({show: jest.fn()}));
const tick = () => new Promise(resolve => setTimeout(resolve, 0));
const copy = value => JSON.parse(JSON.stringify(value));
const button = (root, name) => Array.from(root.querySelectorAll('button')).find(b => b.textContent.trim() === name);
let root, stored, owner;
beforeEach(() => {
  stored = {id:'test', name:'Clean automation', status:'published', published_revision:1, published_at:'2026-01-01',
    entry:{type:'manual'}, reentry:'once', publication_pending:false,
    draft:{nodes:[{id:'end',type:'exit',label:'Exit'}]}, published:{nodes:[{id:'end',type:'exit',label:'Exit'}]}};
  axios.get.mockImplementation(url => Promise.resolve({data:url==='/api/automations/test' ? copy(stored) : url.includes('/enrolments') ? {summary:{}} : []}));
  axios.patch.mockImplementation((url, data) => {stored={...stored,...copy(data),publication_pending:true};return Promise.resolve({data:copy(stored)});});
  root=document.createElement('div');document.body.appendChild(root);
});
afterEach(() => {ReactDOM.unmountComponentAtNode(root);root.remove();jest.resetAllMocks();});
async function mount(extra={}) {owner=ReactDOM.render(<Automation history={{location:{search:''},push:jest.fn()}} match={{params:{id:'test'}}} {...extra} />,root);await tick();}
function name(value) {const input=root.querySelector('input#name');TestUtils.Simulate.change(input,{target:{id:'name',value,type:'text'}});}
async function save() {TestUtils.Simulate.click(button(root,'Save'));await tick();}

it('disables both actions for a clean published automation, including Save and Close',async () => {
  await mount();expect(button(root,'Save').disabled).toBe(true);expect(button(root,'Publish').disabled).toBe(true);
  expect(Array.from(root.querySelectorAll('li.disabled')).some(item=>item.textContent==='Save and Close')).toBe(true);
  TestUtils.Simulate.submit(root.querySelector('form'));await tick();expect(axios.patch).not.toHaveBeenCalled();
});
it('enables after an edit and disables again when the exact edit is reverted',async () => {
  await mount();name('Changed');expect(button(root,'Save').disabled).toBe(false);expect(button(root,'Publish').disabled).toBe(false);
  name('Clean automation');expect(button(root,'Save').disabled).toBe(true);expect(button(root,'Publish').disabled).toBe(true);
});
it('keeps Publish available for a saved unpublished draft while Save is disabled',async () => {
  stored.publication_pending=true;await mount();expect(button(root,'Save').disabled).toBe(true);expect(button(root,'Publish').disabled).toBe(false);
});
it('disables Save after success while preserving pending publication',async () => {
  await mount();name('Changed');await save();expect(axios.patch).toHaveBeenCalledTimes(1);
  expect(button(root,'Save').disabled).toBe(true);expect(button(root,'Publish').disabled).toBe(false);
});
it('retains unsaved state and allows retry after a failed save',async () => {
  await mount();name('Changed');axios.patch.mockImplementation(()=>Promise.reject(new Error('offline')));await save();
  expect(button(root,'Save').disabled).toBe(false);expect(button(root,'Publish').disabled).toBe(false);
});
it('does not discard edits made while the preceding save is in flight',async () => {
  await mount();name('First edit');let finish;axios.patch.mockImplementation(()=>new Promise(resolve=>{finish=resolve;}));
  TestUtils.Simulate.click(button(root,'Save'));name('Second edit');finish({data:{...stored,name:'First edit',publication_pending:true}});await tick();
  expect(root.querySelector('input#name').value).toBe('Second edit');expect(button(root,'Save').disabled).toBe(false);
});
it('reloads the publication state after publishing without treating metadata as an edit',async () => {
  stored.publication_pending=true;await mount();stored={...stored,publication_pending:false,published_revision:2,modified:'later'};
  await owner.reloadData();await tick();expect(button(root,'Save').disabled).toBe(true);expect(button(root,'Publish').disabled).toBe(true);
});
it('enables Publish for imported email-only edits without overwriting unsaved workflow changes',async () => {
  await mount({workspacePreview:true});name('Keep my unsaved name');stored.publication_pending=true;
  const transfer=TestUtils.findRenderedComponentWithType(owner,AutomationEmailTextTransfer);
  await transfer.props.onImported();await tick();expect(root.querySelector('input#name').value).toBe('Keep my unsaved name');
  name('Clean automation');expect(button(root,'Save').disabled).toBe(true);expect(button(root,'Publish').disabled).toBe(false);
});

it('does not show a publication reminder for a metadata-only save already applied by the API',async () => {
  await mount();name('Renamed');axios.patch.mockImplementation((url,data)=>Promise.resolve({data:{...stored,...copy(data),publication_pending:false}}));
  await save();expect(button(root,'Save').disabled).toBe(true);expect(button(root,'Publish').disabled).toBe(true);
  expect(document.querySelector('.modal[role="dialog"]')).toBe(null);
});
it('does not let a clean import result hide a later saved workflow change',async () => {
  await mount({workspacePreview:true});const transfer=TestUtils.findRenderedComponentWithType(owner,AutomationEmailTextTransfer);
  await transfer.props.onImported();name('Later edit');await save();expect(button(root,'Publish').disabled).toBe(false);
});

it('shows a saved missing reply destination and persists Stop immediately with one selection', async () => {
  stored.stop_on_reply=true;stored.reply_node_id='deleted-reply-step';
  await mount();
  const select=root.querySelector('#reply_node_id');
  expect(select.value).toBe('deleted-reply-step');
  expect(select.options[select.selectedIndex].textContent).toBe('Missing step — choose a reply destination');
  expect(root.textContent).toContain('The selected reply step has been deleted.');
  expect(button(root,'Save').disabled).toBe(true);
  TestUtils.Simulate.change(select,{target:{value:''}});
  expect(select.value).toBe('');
  expect(root.textContent).not.toContain('The selected reply step has been deleted.');
  await save();
  expect(stored.reply_node_id).toBe(null);
  expect(stored.stop_on_reply).toBe(true);
  await owner.reloadData();await tick();
  expect(root.querySelector('#reply_node_id').value).toBe('');
});

it('removes a deleted reply root and its exclusive tail without changing stop-on-reply', async () => {
  stored.stop_on_reply=true;stored.reply_node_id='reply';
  stored.draft.nodes.push({id:'reply',type:'wait_duration',label:'Reply wait',duration:{days:1,hours:0,minutes:0}},{id:'tail',type:'exit',label:'Reply ending'});
  await mount();
  const editor=TestUtils.findRenderedComponentWithType(owner,AutomationWorkflowEditor);
  editor.openStructureEditor('delete','reply');await tick();
  expect(document.body.textContent).toContain('Deleting the reply step also removes its exclusive reply path.');
  editor.saveStructureEditor();await tick();
  const select=root.querySelector('#reply_node_id');
  expect(select.value).toBe('');
  expect(root.textContent).not.toContain('The selected reply step has been deleted.');
  await save();
  expect(stored.reply_node_id).toBe(null);
  expect(stored.stop_on_reply).toBe(true);
  expect(stored.draft.nodes.map(node=>node.id)).toEqual(['end']);
});

it('keeps valid reply destinations and Stop immediately free of missing-step warnings', async () => {
  stored.stop_on_reply=true;stored.reply_node_id='end';await mount();
  expect(root.querySelector('#reply_node_id').value).toBe('end');
  expect(root.textContent).not.toContain('Missing step');
  TestUtils.Simulate.change(root.querySelector('#reply_node_id'),{target:{value:''}});
  expect(root.querySelector('#reply_node_id').value).toBe('');
  expect(root.textContent).not.toContain('The selected reply step has been deleted.');
});

it('passes saved reply routing to the graph and retains Stop immediately after save and reload', async () => {
  stored.stop_on_reply=true;stored.reply_node_id='reply';
  stored.draft.nodes.push({id:'reply',type:'exit',label:'Reply ending'});
  await mount();
  const editor=TestUtils.findRenderedComponentWithType(owner,AutomationWorkflowEditor);
  expect(editor.props.stopOnReply).toBe(true);expect(editor.props.replyNodeId).toBe('reply');
  expect(root.querySelector('[aria-label="Reply path"]')).not.toBe(null);
  TestUtils.Simulate.change(root.querySelector('#reply_node_id'),{target:{value:''}});
  await save();await owner.reloadData();await tick();
  expect(stored.reply_node_id).toBe(null);expect(editor.props.replyNodeId).toBe(null);
  expect(root.querySelector('[aria-label="Reply path"]')).toBe(null);
  expect(stored.draft.nodes.map(node=>node.id)).toEqual(['end']);
});

it('cleans existing disconnected steps when saving without touching the published graph',async()=>{
  stored.draft.nodes.push({id:'orphan',type:'exit',label:'Unused ending'});
  await mount();expect(button(root,'Save').disabled).toBe(false);
  await save();await tick();
  expect(stored.draft.nodes.map(node=>node.id)).toEqual(['end']);
  expect(stored.published.nodes.map(node=>node.id)).toEqual(['end']);
  expect(button(root,'Save').disabled).toBe(true);
});

it('disabling reply handling removes only exclusive reply nodes and preserves shared continuations',async()=>{
  stored.stop_on_reply=true;stored.reply_node_id='reply';
  stored.draft.nodes=[{id:'start',type:'go_to',label:'Normal path',target_node_id:'shared'},
    {id:'reply',type:'wait_duration',label:'Reply wait',duration:{days:1,hours:0,minutes:0}},
    {id:'shared',type:'exit',label:'Shared ending'}];
  await mount();
  const checkbox=Array.from(root.querySelectorAll('input[type="checkbox"]')).find(input=>input.parentElement.textContent.includes('Stop this automation'));
  TestUtils.Simulate.change(checkbox,{target:{checked:false}});
  await save();
  expect(stored.stop_on_reply).toBe(false);expect(stored.reply_node_id).toBe(null);
  expect(stored.draft.nodes.map(node=>node.id)).toEqual(['start','shared']);
});
