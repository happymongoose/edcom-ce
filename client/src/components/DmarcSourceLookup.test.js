import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import axios from 'axios';
import Lookup from './DmarcSourceLookup';
jest.mock('axios',()=>({get:jest.fn()}));
const data=()=>({ip:'8.8.8.8',hostname:{status:'found',values:['dns.google']},network:{status:'found',name:'Google',description:['Shared network']},checked_at:'2026-11-14T12:00:00Z'});
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
describe('DMARC source identification',()=>{
 let div;beforeEach(()=>{div=document.createElement('div');document.body.appendChild(div);axios.get.mockReset();});afterEach(()=>{ReactDOM.unmountComponentAtNode(div);div.remove();});
 const render=(props={})=>ReactDOM.render(<Lookup ip="8.8.8.8" headers={{'X-Auth-Impersonate':'owned'}} {...props}/>,div);
 it('looks up only on demand, forwards account headers and links only to RIPEstat',async()=>{
  axios.get.mockImplementation(()=>Promise.resolve({data:data()}));render();expect(axios.get).not.toHaveBeenCalled();
  TestUtils.Simulate.click(div.querySelector('button'));expect(div.textContent).toContain('Looking up');await tick();
  expect(axios.get).toHaveBeenCalledWith('/api/dmarc-reporting/sources/8.8.8.8/lookup',{headers:{'X-Auth-Impersonate':'owned'}});
  expect(div.textContent).toContain('dns.google');expect(div.textContent).toContain('Google');expect(div.textContent).toContain('not a verified website');
  expect(div.querySelector('a').href).toBe('https://stat.ripe.net/8.8.8.8');expect(div.querySelector('a').rel).toContain('noopener');
 });
 it('escapes lookup values and does not navigate to returned arbitrary URLs',async()=>{
  const result=data();result.hostname.values=['<img src=x onerror=alert(1)>'];result.network.name='<script>alert(1)</script>';result.record_url='javascript:alert(1)';
  axios.get.mockImplementation(()=>Promise.resolve({data:result}));render();TestUtils.Simulate.click(div.querySelector('button'));await tick();
  expect(div.querySelector('script,img')).toBe(null);expect(div.textContent).toContain('<script>');expect(div.querySelector('a').href).toContain('https://stat.ripe.net/');
 });
 it('distinguishes missing records and temporary failures and permits retry',async()=>{
  const result=data();result.hostname={status:'not_found',values:[]};result.network={status:'unavailable',name:null,description:[]};
  axios.get.mockImplementation(()=>Promise.resolve({data:result}));render();TestUtils.Simulate.click(div.querySelector('button'));await tick();
  expect(div.textContent).toContain('No public reverse-DNS');expect(div.textContent).toContain('temporarily unavailable');expect(div.querySelector('button').textContent).toContain('Try lookup again');
  axios.get.mockImplementation(()=>Promise.reject({}));TestUtils.Simulate.click(div.querySelector('button'));await tick();expect(div.querySelector('[role=alert]').textContent).toContain('try again');
 });
 it('ignores stale results after switching customer or IP and prevents duplicate clicks',async()=>{
  let finish;axios.get.mockReturnValue(new Promise(resolve=>{finish=resolve;}));render();
  TestUtils.Simulate.click(div.querySelector('button'));TestUtils.Simulate.click(div.querySelector('button'));expect(axios.get).toHaveBeenCalledTimes(1);
  render({headers:{'X-Auth-Impersonate':'other'}});finish({data:data()});await tick();expect(div.textContent).not.toContain('Google');
  axios.get.mockImplementation(()=>Promise.resolve({data:data()}));TestUtils.Simulate.click(div.querySelector('button'));await tick();render({ip:'1.1.1.1'});expect(div.textContent).not.toContain('Google');
 });
 it('ignores results after unmount',async()=>{
  let finish;axios.get.mockReturnValue(new Promise(resolve=>{finish=resolve;}));render();TestUtils.Simulate.click(div.querySelector('button'));
  ReactDOM.unmountComponentAtNode(div);finish({data:data()});await tick();expect(div.textContent).toBe('');
 });
});
