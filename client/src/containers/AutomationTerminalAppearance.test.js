import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import AutomationWorkflowEditor from './AutomationWorkflowEditor';
it('ends Go to and unsubscribe paths without insertion controls and keeps destination editing',()=>{
 const root=document.createElement('div');document.body.appendChild(root);
 try{
  const nodes=[{id:'jump',type:'go_to',label:'Return',target_node_id:'unsubscribe'},
   {id:'unsubscribe',type:'unsubscribe_contact',label:'Unsubscribe'}];
  ReactDOM.render(<AutomationWorkflowEditor nodes={nodes} update={jest.fn()} renderNodeContactCount={()=>null}/>,root);
  const visual=Array.from(root.querySelectorAll('button')).find(e=>e.textContent.trim()==='Visual preview');if(visual)TestUtils.Simulate.click(visual);
  expect(root.querySelector('[aria-label^="Add on Go to"]')).toBe(null);
  expect(root.querySelector('[aria-label="Add after step 1"]')).toBe(null);
  expect(root.querySelector('[aria-label="Add after step 2"]')).toBe(null);
  const jump=root.querySelector('[data-preview-node-id="jump"] button[aria-label^="Edit Go to"]');
  const unsubscribe=root.querySelector('[data-preview-node-id="unsubscribe"] button[aria-label^="Edit Unsubscribe"]');
  expect(jump).not.toBe(null);expect(jump.style.background).toBe('rgb(238, 242, 255)');
  expect(unsubscribe).not.toBe(null);expect(unsubscribe.style.background).toBe('rgb(255, 240, 244)');
  expect(root.querySelector('[aria-label="Show destination of step 1"]')).not.toBe(null);
  TestUtils.Simulate.click(Array.from(root.querySelectorAll('button')).find(e=>e.textContent.trim()==='Edit list'));
  expect(root.querySelector('[data-list-node-type="go_to"]').firstElementChild.style.background).toBe('rgb(238, 242, 255)');
  expect(root.querySelector('[data-list-node-type="unsubscribe_contact"]').firstElementChild.style.background).toBe('rgb(255, 240, 244)');
  TestUtils.Simulate.click(Array.from(root.querySelectorAll('button')).find(e=>e.textContent.trim()==='Visual preview'));
  TestUtils.Simulate.click(root.querySelector('[data-preview-node-id="jump"] button[aria-label^="Edit Go to"]'));expect(document.body.textContent).toContain('Confirm');
 }finally{ReactDOM.unmountComponentAtNode(root);root.remove();}
});
