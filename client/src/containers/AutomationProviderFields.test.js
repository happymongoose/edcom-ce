import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import {MemoryRouter} from 'react-router-dom';
import axios from 'axios';
import Fields,{providerValues,providerFieldError} from './AutomationProviderFields';
import {createAutomationNode,automationNodeSummary} from './AutomationWorkflowEditor';
import {fallsThrough,movableNode,removeStep} from './automationStructure';
jest.mock('axios',()=>({get:jest.fn()}));
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
let root,node,change;
function render(){ReactDOM.render(<MemoryRouter><Fields node={node} scopeKey="owned-automation" onChange={change}/></MemoryRouter>,root);}
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);node={id:'send',type:'send_email',automation_email_id:'email'};change=jest.fn(patch=>{node={...node,...patch};render();});axios.get.mockImplementation(()=>Promise.resolve({data:{connections:[{provider:'postmark',id:'owned-postmark',configured:true,config:{stream_id:'outbound'}},{provider:'ntfy',id:'owned-ntfy',configured:true,config:{server_url:'https://notify.example.com',default_topic:'owned-topic'}}]}}));});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();jest.resetAllMocks();});
it('keeps existing email steps on EDCOM without loading credentials',()=>{render();expect(root.querySelector('select').value).toBe('edcom');expect(axios.get).not.toHaveBeenCalled();expect(providerValues(node)).toEqual({});});
it('selects an owned Postmark connection and stores an explicit action for rollback safety',async()=>{
 render();TestUtils.Simulate.change(root.querySelector('select'),{target:{value:'postmark'}});await tick();await tick();expect(node.provider_connection_id).toBe('owned-postmark');expect(providerValues(node).type).toBe('send_postmark');expect(providerFieldError(node)).toBe('');expect(root.textContent).toContain('Consent and suppression still apply');expect(root.querySelector('input[type=password]')).toBe(null);
});
it('creates an editable movable notification with plain-text fields and destination disclosure',async()=>{
 node=createAutomationNode('send_ntfy',{generateId:()=> 'notify'});render();await tick();await tick();expect(node.provider_connection_id).toBe('owned-ntfy');expect(root.textContent).toContain('topic subscribers');expect(root.textContent).toContain('Saved default: owned-topic');expect(root.querySelector('textarea').maxLength).toBe(4096);expect(fallsThrough(node)).toBe(true);expect(movableNode(node)).toBe(true);expect(automationNodeSummary(node,{})).toContain('notification');
 expect(providerFieldError(node)).toContain('title');node={...node,title:'Owned title',message:'Hello {{Email}}',priority:3};expect(providerFieldError(node)).toBe('');
});
it('denies missing connections invalid topics priorities and click credentials',()=>{
 const base={type:'send_ntfy',title:'Title',message:'Message',priority:3,provider_connection_id:'owned'};
 for(const patch of [{provider_connection_id:''},{topic:'wrong/topic'},{priority:99},{priority:true},{click_url:'https://user:password@example.com'}])expect(providerFieldError({...base,...patch})).not.toBe('');
});
it('does not carry secrets or unrelated fields into an automation node',()=>{
 const value=providerValues({type:'send_ntfy',title:'Title',message:'Message',priority:3,token:'secret',password:'secret',config:{password:'secret'}});expect(JSON.stringify(value)).not.toContain('secret');
});
it('ignores a stale connection load after switching back to EDCOM',async()=>{
 let resolve;axios.get.mockImplementation(()=>new Promise(done=>{resolve=done;}));node={...node,delivery_service:'postmark'};render();node={...node,delivery_service:'edcom'};render();resolve({data:{connections:[{provider:'postmark',id:'stale',configured:true,config:{stream_id:'outbound'}}]}});await tick();expect(node.provider_connection_id).toBe(undefined);expect(root.textContent).not.toContain('stale');
});

const notification=()=>({...createAutomationNode('notify_email',{generateId:()=> 'notify-email'}),recipient_email:'team@example.net',fromemail:'alerts@example.com',subject:'Scorecard: {{Email}}',message:'Hello {{First Name}}'});
it('offers a fixed-address notification without requiring an automation email asset',()=>{
 node=notification();render();expect(fallsThrough(node)).toBe(true);expect(movableNode(node)).toBe(true);expect(providerFieldError(node)).toBe('');expect(axios.get).not.toHaveBeenCalled();
 expect(root.querySelector('input[type=email]').value).toBe('team@example.net');expect(root.textContent).toContain('not the enrolled contact');expect(root.textContent).toContain('Velocity (EDCOM route)');expect(automationNodeSummary(node,{})).toContain('team@example.net');
});
it('retains notification type and fixed recipient when selecting Postmark',async()=>{
 node=notification();render();TestUtils.Simulate.change(root.querySelector('select'),{target:{value:'postmark'}});await tick();await tick();
 expect(node.provider_connection_id).toBe('owned-postmark');expect(providerValues(node).type).toBe('notify_email');expect(providerValues(node).recipient_email).toBe('team@example.net');expect(providerFieldError(node)).toBe('');expect(root.textContent).not.toContain('Consent and suppression still apply');
});
it('validates fixed recipient sender headers and notification body before save',()=>{
 for(const patch of [{recipient_email:'{{Email}}'},{recipient_email:'a@example.com,b@example.com'},{fromemail:'Name <a@example.com>'},{replyto:'broken'},{subject:'Hello\nBcc: b@example.com'},{message:' '},{fromname:'{{Email}}'},{delivery_service:'other'}])expect(providerFieldError({...notification(),...patch})).not.toBe('');
});
it('updates the message and recipient through labelled inputs and omits hidden provider state',()=>{
 node=notification();render();TestUtils.Simulate.change(root.querySelector('textarea'),{target:{value:'Completed by {{Email}}'}});expect(node.message).toBe('Completed by {{Email}}');
 const value=providerValues({...node,token:'secret',provider_connection_context:'hidden',unrelated:'value'});expect(value.provider_connection_context).toBe(undefined);expect(value.token).toBe(undefined);expect(value.type).toBe('notify_email');
});
