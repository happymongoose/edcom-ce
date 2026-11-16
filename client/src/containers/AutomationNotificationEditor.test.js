import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import axios from 'axios';
import {MemoryRouter} from 'react-router-dom';
import Editor,{createAutomationNode,automationAddNodeMenuItems} from './AutomationWorkflowEditor';
import update from 'immutability-helper';
jest.mock('axios',()=>({get:jest.fn()}));
const tick=()=>new Promise(done=>setTimeout(done,0));
let root,editor,nodes;
const button=(scope,text)=>Array.from(scope.querySelectorAll('button')).find(b=>b.textContent.trim()===text);
function render(){ReactDOM.render(<MemoryRouter><Editor ref={x=>editor=x} nodes={nodes} emails={[]} lists={[]} automationId="owned" update={(spec,cb)=>{nodes=update({draft:{nodes}},spec).draft.nodes;render();if(cb)cb();}} renderNodeContactCount={()=>null}/></MemoryRouter>,root);}
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);nodes=[{...createAutomationNode('notify_email',{generateId:()=> 'notify'}),recipient_email:'team@example.net',fromemail:'alerts@example.com',subject:'Scorecard {{Email}}',message:'Contact {{Email}}'},{id:'end',type:'exit',label:'Finish'}];axios.get.mockImplementation(()=>Promise.resolve({data:{connections:[{provider:'postmark',id:'owned-postmark',configured:true,config:{stream_id:'outbound'}}]}}));});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();jest.clearAllMocks();});
it('offers Notify by email alphabetically even when there are no email assets',()=>{const menu=automationAddNodeMenuItems(false,false);expect(menu.find(x=>x.type==='notify_email').disabled).not.toBe(true);expect(menu.map(x=>x.label)).toEqual(menu.map(x=>x.label).sort((a,b)=>a.toLowerCase().localeCompare(b.toLowerCase())));});
it('edits and saves a fixed recipient from the graph without changing node type',async()=>{
 render();TestUtils.Simulate.click(button(root,'Visual preview'));const trigger=root.querySelector('button[aria-label^="Edit Notify by email step"]');expect(trigger).not.toBe(null);TestUtils.Simulate.click(trigger);
 const modal=document.querySelector('.modal[role=dialog]');expect(modal.textContent).toContain('Edit Notify by email step');const to=modal.querySelector('input[type=email]');TestUtils.Simulate.change(to,{target:{value:'other@example.net'}});
 TestUtils.Simulate.change(modal.querySelector('select'),{target:{value:'postmark'}});await tick();await tick();TestUtils.Simulate.click(button(modal,'Save'));expect(nodes[0].recipient_email).toBe('other@example.net');expect(nodes[0].type).toBe('notify_email');expect(nodes[0].delivery_service).toBe('postmark');expect(nodes[0].provider_connection_id).toBe('owned-postmark');
});
it('cancel discards recipient changes; invalid recipient disables save',()=>{
 render();TestUtils.Simulate.click(button(root,'Visual preview'));TestUtils.Simulate.click(root.querySelector('button[aria-label^="Edit Notify by email step"]'));let modal=document.querySelector('.modal[role=dialog]');
 TestUtils.Simulate.change(modal.querySelector('input[type=email]'),{target:{value:'{{Email}}'}});expect(button(modal,'Save').disabled).toBe(true);TestUtils.Simulate.click(button(modal,'Cancel'));expect(nodes[0].recipient_email).toBe('team@example.net');
});
