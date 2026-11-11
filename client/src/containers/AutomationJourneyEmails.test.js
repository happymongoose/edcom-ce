import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import axios from 'axios';
import Automation from './Automation';
jest.mock('axios',()=>({get:jest.fn(),post:jest.fn(),patch:jest.fn(),delete:jest.fn()}));
jest.mock('../utils/notify',()=>({show:jest.fn()}));
jest.mock('react-select2-wrapper',()=>()=>null);
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
const button=(root,text)=>Array.from(root.querySelectorAll('button')).find(e=>e.textContent.trim()===text);
const dialog=()=>document.querySelector('.modal[role="dialog"]');
const click=e=>TestUtils.Simulate.click(e);
let root,emails,history;
beforeEach(()=>{
 emails=[{id:'welcome',name:'Welcome <email>',subject:'Your welcome',modified:'2026-11-11T00:00:00Z'}];
 history={location:{search:''},push:jest.fn()};root=document.createElement('div');document.body.appendChild(root);
 const data={id:'test',name:'Journey test',entry:{type:'manual'},draft:{nodes:[]}};
 axios.get.mockImplementation(url=>Promise.resolve({data:url==='/api/automations/test'?data:url.endsWith('/emails')?emails:url.includes('/enrolments')?{summary:{}}:url.includes('/preflight')?{}:[]}));
 axios.post.mockImplementation(()=>Promise.resolve({data:{}}));
 axios.delete.mockImplementation(()=>{emails=[];return Promise.resolve({data:{}});});
});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();jest.resetAllMocks();});
async function mount(){ReactDOM.render(<Automation workspacePreview={true} history={history} match={{params:{id:'test'}}}/>,root);await tick();await tick();}
function action(name){click(root.querySelector('#automation-email-actions-welcome'));click(Array.from(root.querySelectorAll('.automation-journey-email-actions .dropdown-menu a')).find(e=>e.textContent.trim()===name));}

it('groups row actions in one named menu and escapes authored names',async()=>{
 await mount();expect(root.querySelectorAll('.automation-journey-email-row').length).toBe(1);
 expect(root.querySelector('[aria-label="Actions for Welcome <email>"]')).not.toBe(null);
 expect(root.querySelector('.automation-journey-email-content h4').textContent).toBe('Welcome <email>');
 expect(root.querySelector('.automation-journey-email-content img')).toBe(null);
 action('Edit');expect(history.push).toHaveBeenCalledWith('/automations/test/emails/welcome');
});
it('retains the customer-scoped duplicate operation',async()=>{
 await mount();action('Duplicate');await tick();
 expect(axios.post).toHaveBeenCalledWith('/api/studio/automations/test/emails/welcome/duplicate');
 expect(axios.delete).not.toHaveBeenCalled();
});
['Cancel','Escape','close'].forEach(kind=>it(kind+' dismisses named confirmation without deleting',async()=>{
 await mount();action('Delete');expect(dialog().textContent).toContain('Welcome <email>');expect(axios.delete).not.toHaveBeenCalled();
 if(kind==='Escape'){const e=new window.Event('keydown',{bubbles:true});e.keyCode=27;document.dispatchEvent(e);}
 else click(kind==='close'?dialog().querySelector('.close'):button(dialog(),'Cancel'));
 await new Promise(resolve=>setTimeout(resolve,350));expect(dialog()).toBe(null);expect(axios.delete).not.toHaveBeenCalled();
 expect(document.activeElement.id).toBe('automation-email-actions-welcome');
}));
it('requires explicit confirmation and sends one delete while competing clicks are ignored',async()=>{
 await mount();let done;axios.delete.mockImplementation(()=>new Promise(resolve=>{done=resolve;}));
 action('Delete');const confirm=button(dialog(),'Delete email');click(confirm);click(confirm);click(button(dialog(),'Cancel'));
 expect(axios.delete.mock.calls).toEqual([['/api/automations/test/emails/welcome']]);expect(dialog()).not.toBe(null);
 emails=[];done({data:{}});await tick();await tick();
 expect(root.querySelector('.automation-journey-email-row')).toBe(null);
});
it('preserves the server deletion guard and permits cancellation after a refusal',async()=>{
 await mount();axios.delete.mockImplementation(()=>Promise.reject({response:{data:{description:'This email is used by a published step'}}}));
 action('Delete');click(button(dialog(),'Delete email'));await tick();
 expect(dialog().querySelector('[role="alert"]').textContent).toContain('published step');
 expect(root.querySelectorAll('.automation-journey-email-row').length).toBe(1);
 click(button(dialog(),'Cancel'));expect(axios.delete.mock.calls.length).toBe(1);
});
