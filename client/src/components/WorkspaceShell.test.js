import React from 'react';
import ReactDOM from 'react-dom';
import { MemoryRouter } from 'react-router-dom';
import { WorkspaceShell } from './WorkspaceShell';
import Directory from '../containers/WorkspaceDirectory';
import axios from 'axios';
jest.mock('axios',()=>({get:jest.fn()}));
let div;
beforeEach(()=>{
 div=document.createElement('div');document.body.appendChild(div);
 axios.get.mockReturnValue(Promise.resolve({data:{name:'Owned customer',workspace:'customer'}}));
 ['localStorage','sessionStorage'].forEach(name=>{
  const values={};Object.defineProperty(window,name,{configurable:true,value:{
   getItem:key=>values[key] || null,setItem:(key,value)=>{values[key]=String(value);},removeItem:key=>{delete values[key];}
  }});
 });
});
afterEach(()=>{ReactDOM.unmountComponentAtNode(div);document.body.removeChild(div);});
const props={user:{admin:false,fullname:'Local User',companyname:'Owned customer'},location:{pathname:'/images'},history:{push:jest.fn()}};
it('renders labelled workspace landmarks and a single selected destination',()=>{
 ReactDOM.render(<MemoryRouter><WorkspaceShell {...props}><h1>Images</h1></WorkspaceShell></MemoryRouter>,div);
 expect(div.querySelector('main').textContent).toBe('Images');
 expect(div.querySelector('[aria-label="Main navigation"]')).not.toBe(null);
 expect(div.querySelectorAll('[aria-current="page"]').length).toBe(1);
 expect(div.querySelector('[aria-current="page"]').textContent).toBe('Images');
 expect(div.textContent).not.toContain('Sending health');
});
it('shows the server-verified account and clears only tab-scoped impersonation on exit',async()=>{
 window.sessionStorage.setItem('impersonateid','customer');window.localStorage.setItem('cookieid','kept');
 const exit=jest.fn();
 ReactDOM.render(<MemoryRouter><WorkspaceShell {...props} loggedInImpersonate="customer" exitImpersonation={exit}/></MemoryRouter>,div);
 await Promise.resolve();await Promise.resolve();
 expect(div.querySelector('[role="status"]').textContent).toContain('Owned customer');
 const button=Array.from(div.querySelectorAll('button')).find(x=>x.textContent==='Return to administration');
 button.click();expect(exit).toHaveBeenCalled();
 expect(window.sessionStorage.getItem('impersonateid')).toBe(null);
 expect(window.localStorage.getItem('cookieid')).toBe('kept');
});
it('does not use the administrator company name while verifying an impersonated identity',()=>{
 axios.get.mockReturnValue(new Promise(()=>{}));
 ReactDOM.render(<MemoryRouter><WorkspaceShell {...props} user={{admin:true,fullname:'Administrator',companyname:'Wrong administrator company'}} loggedInImpersonate="customer"/></MemoryRouter>,div);
 expect(div.textContent).not.toContain('Wrong administrator company');
 expect(div.querySelector('[role="status"]').textContent).toContain('Verifying');
});
it('bounds and URL-encodes destination search',()=>{
 const instance=new WorkspaceShell(props);instance.state.query='people & tags';
 instance.search({preventDefault:()=>{}});
 expect(props.history.push).toHaveBeenCalledWith('/workspace/search?q=people%20%26%20tags');
});
it('renders an empty search without exposing administrator-only destinations',()=>{
 ReactDOM.render(<MemoryRouter><Directory {...props} location={{pathname:'/workspace/search',search:'?q=customers'}}/></MemoryRouter>,div);
 expect(div.textContent).toContain('No matching destinations');
 expect(div.querySelector('a[href="/customers"]')).toBe(null);
});
it('renders malformed search URLs without crashing',()=>{
 ReactDOM.render(<MemoryRouter><Directory {...props} location={{pathname:'/workspace/search',search:'?q=%E0%A4%A'}}/></MemoryRouter>,div);
 expect(div.textContent).toContain('All available destinations');
});
