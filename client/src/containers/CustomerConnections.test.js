import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import {MemoryRouter} from 'react-router-dom';
import axios from 'axios';
import CustomerConnections,{ConnectionForm} from './CustomerConnections';
import {visibleDestinations} from '../utils/workspaceNavigation';
jest.mock('axios',()=>({get:jest.fn(),put:jest.fn(),post:jest.fn()}));
jest.mock('../components/MenuNavbar',()=>({children})=>require('react').createElement('div',null,children));
const fixtures=()=>({encryption_ready:true,connections:[
 {provider:'postmark',id:null,revision:0,configured:false,verified:false,config:{smtp_host:'smtp.postmarkapp.com',smtp_port:587,tls:'starttls',username:'',stream_id:'outbound'}},
 {provider:'ntfy',id:null,revision:0,configured:false,verified:false,config:{server_url:'https://ntfy.sh',auth_mode:'token',username:'',default_topic:''}},
]});
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
let root,page,props,data;
const render=()=>ReactDOM.render(<MemoryRouter><CustomerConnections ref={p=>{page=p;}} {...props}/></MemoryRouter>,root);
const input=(id,value)=>TestUtils.Simulate.change(root.querySelector('#'+id),{target:{name:id.replace(/^(postmark|ntfy)-/,''),value}});
const form=provider=>root.querySelector('[aria-labelledby="'+provider+'-title"] form');
const click=(where,text)=>TestUtils.Simulate.click(Array.from(where.querySelectorAll('button')).find(el=>el.textContent===text));
beforeEach(()=>{
 root=document.createElement('div');document.body.appendChild(root);data=fixtures();props={loggedInUID:'owner',loggedInCookie:'session',loggedInImpersonate:'',user:{admin:false}};
 axios.get.mockImplementation(()=>Promise.resolve({data}));axios.put.mockImplementation((url,payload)=>Promise.resolve({data:{...data.connections.find(c=>url.endsWith(c.provider)),revision:1,configured:true}}));axios.post.mockImplementation(()=>Promise.resolve({data:{...data.connections[1],revision:2}}));
});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();jest.resetAllMocks();});
it('shows both forms and configured status without claiming provider verification or sending',async()=>{
 render();await tick();expect(root.textContent).toContain('does not send emails or notifications');expect(root.querySelector('#postmark-password').value).toBe('');expect(root.querySelector('#ntfy-token')).not.toBe(null);expect(axios.put).not.toHaveBeenCalled();expect(axios.post).not.toHaveBeenCalled();
});
it('saves credentials only in the mutation and clears secret inputs after success',async()=>{
 render();await tick();input('postmark-username','access-key');input('postmark-password','synthetic-secret');
 TestUtils.Simulate.submit(form('postmark'));await tick();expect(axios.put.mock.calls[0][1].password).toBe('synthetic-secret');expect(axios.get.mock.calls[0][1].headers['X-Auth-UID']).toBe('owner');expect(root.querySelector('#postmark-password').value).toBe('');expect(root.textContent).toContain('Password saved.');expect(root.textContent).toContain('not been verified');
});
it('preserves an omitted saved secret and requires re-entry after context changes',async()=>{
 data.connections[0]={...data.connections[0],configured:true,revision:4};render();await tick();
 expect(root.querySelector('#postmark-password').required).toBe(false);TestUtils.Simulate.submit(form('postmark'));await tick();expect(axios.put.mock.calls[0][1].password).toBe(undefined);
 input('postmark-username','changed');expect(root.querySelector('#postmark-password').required).toBe(true);expect(root.textContent).toContain('Re-enter your secret');
});
it('supports both ntfy authentication methods and clears old secrets on server/auth changes',async()=>{
 render();await tick();input('ntfy-token','owned-token');input('ntfy-server_url','https://notify.example.com');expect(root.querySelector('#ntfy-token').value).toBe('');
 input('ntfy-auth_mode','password');expect(root.querySelector('#ntfy-token')).toBe(null);expect(root.querySelector('#ntfy-username')).not.toBe(null);input('ntfy-username','owned');input('ntfy-password','owned-password');input('ntfy-default_topic','staff');TestUtils.Simulate.submit(form('ntfy'));await tick();
 const payload=axios.put.mock.calls[0][1];expect(payload.password).toBe('owned-password');expect(payload.token).toBe(undefined);expect(payload.server_url).toBe('https://notify.example.com');expect(payload.default_topic).toBe('staff');
});
it('cancel clears transient credentials without saving',async()=>{
 render();await tick();input('ntfy-token','transient');click(form('ntfy'),'Cancel changes');expect(root.querySelector('#ntfy-token').value).toBe('');expect(axios.put).not.toHaveBeenCalled();
});
it('requires named removal confirmation and uses the latest revision',async()=>{
 data.connections[1]={...data.connections[1],configured:true,revision:4};render();await tick();click(form('ntfy'),'Remove ntfy connection');expect(axios.post).not.toHaveBeenCalled();
 const dialog=document.querySelector('.modal[role="dialog"]');expect(dialog.textContent).toContain("this customer's");click(dialog,'Remove connection');await tick();expect(axios.post.mock.calls[0][0]).toBe('/api/customer-connections/ntfy/remove');expect(axios.post.mock.calls[0][1]).toEqual({revision:4});expect(root.querySelector('#ntfy-token').value).toBe('');
});
it('does not duplicate pending saves and keeps useful errors after failure',async()=>{
 render();await tick();let reject;axios.put.mockImplementation(()=>new Promise((resolve,no)=>{reject=no;}));input('ntfy-token','owned');TestUtils.Simulate.submit(form('ntfy'));TestUtils.Simulate.submit(form('ntfy'));expect(axios.put.mock.calls.length).toBe(1);reject({response:{data:{title:'Connection changed',description:'Reload these settings'}}});await tick();expect(root.textContent).toContain('Reload these settings');expect(root.querySelector('#ntfy-token').value).toBe('owned');
});
it('clears secrets on account switches and ignores stale account responses',async()=>{
 render();await tick();input('ntfy-token','old-customer-secret');let resolve;axios.get.mockImplementation(()=>new Promise(done=>{resolve=done;}));props={...props,loggedInImpersonate:'another-customer'};render();expect(root.querySelector('#ntfy-token')).toBe(null);
 resolve({data:fixtures()});await tick();expect(root.querySelector('#ntfy-token').value).toBe('');expect(axios.get.mock.calls.filter(call=>call[0]==='/api/customer-connections').slice(-1)[0][1].headers['X-Auth-Impersonate']).toBe('another-customer');
});
it('ignores a save response from the previous customer after switching accounts',async()=>{
 render();await tick();let resolve;axios.put.mockImplementation(()=>new Promise(done=>{resolve=done;}));input('ntfy-token','owned');TestUtils.Simulate.submit(form('ntfy'));props={...props,loggedInImpersonate:'another'};render();await tick();resolve({data:{...data.connections[1],configured:true,revision:9}});await tick();expect(page.state.view.connections[1].revision).toBe(0);expect(root.querySelector('#ntfy-token').value).toBe('');
});
it('disables save when encryption is unavailable and keeps provider settings off admin navigation',async()=>{
 data.encryption_ready=false;render();await tick();expect(root.textContent).toContain('Secure credential storage is unavailable');expect(form('postmark').querySelector('button[type="submit"]').disabled).toBe(true);
 expect(visibleDestinations({user:{admin:true}}).some(x=>x[2]==='/settings/connections')).toBe(false);expect(visibleDestinations({user:{admin:true},loggedInImpersonate:'owned'}).some(x=>x[2]==='/settings/connections')).toBe(true);
});
it('keeps a valid administrator session out of customer-only credential requests',async()=>{
 props={...props,user:{admin:true}};render();await tick();expect(axios.get).not.toHaveBeenCalled();expect(root.textContent).toContain('Use Login as Customer');expect(root.querySelector('input')).toBe(null);
});
it('tests only a saved revision without submitting transient credentials or sending messages',async()=>{
 data.connections[0]={...data.connections[0],configured:true,revision:5};render();await tick();
 axios.post.mockImplementation(()=>Promise.resolve({data:{passed:true,message:'SMTP login accepted. No email was sent.'}}));
 click(form('postmark'),'Test connection');await tick();
 expect(axios.post.mock.calls[0][0]).toBe('/api/customer-connections/postmark/test');expect(axios.post.mock.calls[0][1]).toEqual({revision:5});expect(axios.put).not.toHaveBeenCalled();expect(root.textContent).toContain('login check passed');expect(root.textContent).toContain('No email was sent.');
 input('postmark-password','not-saved');expect(Array.from(form('postmark').querySelectorAll('button')).find(b=>b.textContent==='Test connection').disabled).toBe(true);click(form('postmark'),'Test connection');await tick();expect(axios.post.mock.calls.length).toBe(1);
});
it('blocks duplicate tests and displays rejection and stale-settings guidance without marking verified',async()=>{
 data.connections[1]={...data.connections[1],configured:true,revision:3};render();await tick();let resolve;axios.post.mockImplementation(()=>new Promise(done=>{resolve=done;}));
 click(form('ntfy'),'Test connection');click(form('ntfy'),'Test connection');expect(axios.post.mock.calls.length).toBe(1);resolve({data:{passed:false,message:'The provider rejected the saved login.'}});await tick();expect(root.textContent).toContain('provider rejected');expect(root.textContent).not.toContain('login check passed');
 axios.post.mockImplementation(()=>Promise.reject({response:{data:{description:'Reload these settings before testing'}}}));click(form('ntfy'),'Test connection');await tick();expect(root.textContent).toContain('Reload these settings');
});
it('ignores old test results when switching customer accounts',async()=>{
 data.connections[0]={...data.connections[0],configured:true,revision:3};render();await tick();let resolve;axios.post.mockImplementation(()=>new Promise(done=>{resolve=done;}));click(form('postmark'),'Test connection');props={...props,loggedInImpersonate:'another'};render();await tick();resolve({data:{passed:true,message:'Old customer result'}});await tick();expect(root.textContent).not.toContain('Old customer result');
});
it('loads optional Postmark webhook credentials only on explicit request and clears them on close',async()=>{
 data.connections[0]={...data.connections[0],configured:true,revision:4};render();await tick();expect(axios.post).not.toHaveBeenCalled();
 axios.post.mockImplementation(()=>Promise.resolve({data:{url:'https://edcom.example.com/api/customer-postmark-feedback/owned',username:'owned',password:'owned-webhook-secret'}}));click(form('postmark'),'Webhook setup');await tick();
 expect(axios.post.mock.calls[0][0]).toBe('/api/customer-connections/postmark/webhook-setup');expect(axios.post.mock.calls[0][1]).toEqual({revision:4});
 const secret=document.getElementById('postmark-webhook-password');expect(secret.type).toBe('password');expect(secret.value).toBe('owned-webhook-secret');expect(document.body.textContent).not.toContain('owned-webhook-secret');
 const dialog=document.querySelector('[role=dialog][aria-labelledby=postmark-webhook-title]');click(dialog,'Close');await tick();expect(document.getElementById('postmark-webhook-password')).toBe(null);
});
