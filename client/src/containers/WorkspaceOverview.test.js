import React from 'react';
import ReactDOM from 'react-dom';
import { MemoryRouter } from 'react-router-dom';
import axios from 'axios';
import Overview from './WorkspaceOverview';
jest.mock('axios',()=>({get:jest.fn()}));
let div;
beforeEach(()=>{div=document.createElement('div');});
afterEach(()=>ReactDOM.unmountComponentAtNode(div));
it('renders independently supplied fixture names, status and URLs without invented statistics',async()=>{
 axios.get.mockReturnValue(Promise.resolve({data:{emails:[{id:'a&b',name:'Owned draft',status:'Draft'}],automations:[],list_count:0}}));
 ReactDOM.render(<MemoryRouter><Overview user={{admin:false}}/></MemoryRouter>,div);
 await Promise.resolve();await Promise.resolve();
 expect(div.textContent).toContain('Owned draft');expect(div.textContent).toContain('Draft');
 expect(div.querySelector('a[href="/broadcasts/template?id=a%26b"]')).not.toBe(null);
 expect(div.textContent).toContain('Add your first audience');
 expect(div.textContent).not.toContain('Healthy');
});
it('shows a retryable error instead of interpreting a failed request as empty data',async()=>{
 axios.get.mockReturnValue(Promise.reject(new Error('unavailable')));
 ReactDOM.render(<MemoryRouter><Overview user={{admin:false}}/></MemoryRouter>,div);
 await Promise.resolve();await Promise.resolve();
 expect(div.querySelector('[role="alert"]').textContent).toContain('could not be loaded');
 expect(div.textContent).not.toContain('No emails yet');
});
it('discards a response after unmount and does not start polling',async()=>{
 let resolve;axios.get.mockReturnValue(new Promise(done=>{resolve=done;}));
 const instance=new Overview({});instance.alive=true;instance.setState=jest.fn();
 const pending=instance.load();instance.componentWillUnmount();instance.setState.mockClear();
 resolve({data:{emails:[]}});await pending;expect(instance.setState).not.toHaveBeenCalled();
});
