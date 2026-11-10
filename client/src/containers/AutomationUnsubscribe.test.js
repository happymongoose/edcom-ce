import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import AutomationWorkflowEditor,{automationAddNodeMenuItems,createAutomationNode,automationWorkflowPreviewFlow,automationNodeSummary} from './AutomationWorkflowEditor';
import {fallsThrough,removeStep} from './automationStructure';
const wait=id=>({id,type:'wait_duration',label:'Wait',duration:{days:0,hours:1,minutes:0}});
const button=(root,text)=>Array.from(root.querySelectorAll('button')).find(el=>el.textContent.trim()===text);
it('offers an unsubscribe action whose label, summary and terminal behavior are explicit',()=>{
 expect(automationAddNodeMenuItems(false,false).some(item=>item.type==='unsubscribe_contact' && !item.disabled)).toBe(true);
 const node=createAutomationNode('unsubscribe_contact');expect(node.label).toBe('Unsubscribe contact');expect(fallsThrough(node)).toBe(false);expect(automationNodeSummary(node)).toContain('end active journeys');
 const flow=automationWorkflowPreviewFlow([wait('first'),node,wait('other')]);expect(flow.main.map(b=>b.item.id)).toEqual(['first',node.id]);expect(flow.extras[0].reachable).toBe(false);
});
it('renders the action as an editable terminal and explains the account-wide consequence',()=>{
 const root=document.createElement('div');document.body.appendChild(root);
 try{
  const nodes=[createAutomationNode('unsubscribe_contact')];
  ReactDOM.render(<AutomationWorkflowEditor nodes={nodes} update={jest.fn()} />,root);
  expect(root.textContent).toContain('Unsubscribe contact');expect(root.textContent).toContain('Automation ends');
  const edit=root.querySelector('button[aria-label^="Edit Unsubscribe contact"]');expect(edit).not.toBe(null);TestUtils.Simulate.click(edit);
  expect(document.body.textContent).toContain('across this customer account');expect(document.body.textContent).toContain('Saving a draft does not unsubscribe anyone');
 }finally{ReactDOM.unmountComponentAtNode(root);root.remove();}
});
it('adds the action through the visual drawer without invoking any external side effect',()=>{
 const root=document.createElement('div');document.body.appendChild(root);let spec;
 try{
  ReactDOM.render(<AutomationWorkflowEditor nodes={[]} update={value=>{spec=value;}} />,root);
  TestUtils.Simulate.click(root.querySelector('[aria-label="Add first step"]'));
  TestUtils.Simulate.click(document.querySelector('[data-node-type="unsubscribe_contact"]'));
  const dialog=document.querySelector('.modal[role="dialog"]');expect(dialog.textContent).toContain('unsubscribes the current contact');
  TestUtils.Simulate.click(button(dialog,'Save step'));expect(spec.draft.$apply({nodes:[]}).nodes[0].type).toBe('unsubscribe_contact');
 }finally{ReactDOM.unmountComponentAtNode(root);root.remove();}
});
it('deleting an unsubscribe boundary never silently joins a later disconnected path',()=>{
 const node=createAutomationNode('unsubscribe_contact');const nodes=[wait('first'),node,wait('other')];
 const result=removeStep(nodes,node.id,'',createAutomationNode);expect(result.map(n=>n.type)).toEqual(['wait_duration','exit','wait_duration']);expect(result[2].id).toBe('other');
});
