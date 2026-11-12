import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import axios from 'axios';
import ReplyTrackingSettings from './ReplyTrackingSettings';
jest.mock('axios',()=>({get:jest.fn(),post:jest.fn()}));
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
let root,page;
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);axios.get.mockReset();axios.post.mockReset();
 axios.get.mockReturnValue(Promise.resolve({data:{available:true,configured:false,enabled:false,revision:3,forwarding:{}}}));});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();});
const mount=()=>ReactDOM.render(<ReplyTrackingSettings ref={value=>{page=value;}} requestHeaders={{'X-Auth-Impersonate':'owned'}}/>,root);
it('shows connection scope and connects once using the saved revision and account',async()=>{
 mount();await tick();expect(root.textContent).toContain('normal mailbox');expect(root.textContent).toContain('wording is not interpreted');expect(root.textContent).toContain('Automatic replies are ignored');expect(root.textContent).toContain('Postmark emails are not tracked');
 let finish;axios.post.mockImplementation(()=>new Promise(resolve=>{finish=resolve;}));const pending=page.connect();await page.connect();
 expect(axios.post).toHaveBeenCalledTimes(1);expect(axios.post).toHaveBeenCalledWith('/api/customer-connections/replies',{revision:3,enabled:true},{headers:{'X-Auth-Impersonate':'owned','X-Customer-Connection-Action':'1'}});
 finish({data:{available:true,configured:true,enabled:true,revision:4,forwarding:{}}});await pending;expect(root.textContent).toContain('Enabled.');
});
it('shows failed and uncertain mailbox forwarding without claiming delivery',async()=>{
 axios.get.mockReturnValue(Promise.resolve({data:{configured:true,forwarding:{accepted:4,failed:1,uncertain:2}}}));mount();await tick();
 expect(root.textContent).toContain('3 replies need a mailbox forwarding check');expect(root.textContent).toContain('prevent duplicate messages');
});
it('retains useful connection errors',async()=>{mount();await tick();axios.post.mockReturnValue(Promise.reject({response:{data:{title:'Central inbox unavailable',description:'The operator must connect the inbox'}}}));await page.connect();expect(root.textContent).toContain('The operator must connect the inbox');});
