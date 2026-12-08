import React from 'react';
import ReactDOM from 'react-dom';
import {Simulate} from 'react-dom/test-utils';
import axios from 'axios';
import TransactionalLog from './TransactionalLog';
import MarketingLog from './MarketingLog';
jest.mock('axios',()=>({get:jest.fn(),post:jest.fn()}));
jest.mock('../components/MenuNavbar',()=>props=><div>{props.children}</div>);
jest.mock('../utils/notify',()=>({show:jest.fn()}));
const settle=async()=>{for(let i=0;i<25;i++)await Promise.resolve();};
let root;
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);axios.get.mockReset();axios.post.mockReset();});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();});
const data={records:[{id:'owned',subject:'Owned automation email',to:'owned@example.invalid',fromemail:'sender@example.invalid',ts:'2026-12-08T10:00:00Z',summary_status:'Held',source_name:'Owned workflow',provider:'Velocity',status:'Review this step',history:[]}],sources:[{id:'sequence',name:'Owned workflow'}],page_size:10,total:21};

it('uses the same seven-column table, correct endpoint, search, source filter and pagination',async()=>{
 axios.get.mockImplementation(()=>Promise.resolve({data}));
 ReactDOM.render(<TransactionalLog logKind="automation" history={{push:jest.fn()}}/>,root);await settle();
 expect(axios.get.mock.calls[0][0]).toBe('/api/message-logs/automation');
 expect(Array.from(root.querySelectorAll('thead th')).map(x=>x.textContent)).toEqual(['Status','From','To','Subject','Date and time','Opened','Clicked']);
 const search=root.querySelector('input[type="text"]');search.value='owned';Simulate.change(search);await settle();
 expect(axios.get.mock.calls[1][1].params.search).toBe('owned');
 const source=root.querySelector('select');source.value='sequence';Simulate.change(source);await settle();
 expect(axios.get.mock.calls[2][1].params.source).toBe('sequence');
 const next=Array.from(root.querySelectorAll('button')).find(b=>b.textContent==='Next');Simulate.click(next);await settle();
 expect(axios.get.mock.calls[3][1].params.page).toBe(2);
 Simulate.click(root.querySelector('tbody tr'));
 expect(document.querySelector('.modal').textContent).toContain('Automation message details');
 expect(document.querySelector('.modal').textContent).toContain('Owned workflow');
 Simulate.click(document.querySelector('.modal-footer button'));
});

it('exports current filters and reports failure without showing stale rows',async()=>{
 axios.get.mockImplementationOnce(()=>Promise.resolve({data})).mockImplementation(()=>Promise.reject(new Error('offline')));
 axios.post.mockImplementation(()=>Promise.resolve({data:{id:'export'}}));
 ReactDOM.render(<TransactionalLog logKind="funnel" history={{push:jest.fn()}}/>,root);await settle();
 Simulate.click(Array.from(root.querySelectorAll('button')).find(b=>b.textContent==='Export to CSV'));await settle();
 expect(axios.post.mock.calls[0][0]).toBe('/api/message-logs/funnel/export');
 const search=root.querySelector('input[type="text"]');search.value='missing';Simulate.change(search);await settle();
 expect(root.querySelector('[role="alert"]').textContent).toContain('unavailable');
 expect(root.querySelector('tbody')).toBe(null);
});

it('maps each direct route to its log and resets state when changing log kind',()=>{
 for(const [path,kind] of [['broadcasts','broadcast'],['automations','automation'],['funnels','funnel']]){
  const rendered=MarketingLog({location:{pathname:'/'+path+'/log'}});
  expect(rendered.props.logKind).toBe(kind);expect(rendered.key).toBe(kind);
 }
});

it('explains a reversed date range without a request and clears it cleanly',async()=>{
 axios.get.mockImplementation(()=>Promise.resolve({data}));
 const page=ReactDOM.render(<TransactionalLog logKind="automation" history={{push:jest.fn()}}/>,root);
 await settle();
 await new Promise(resolve=>page.setState({start:'2026-12-09T00:00',end:'2026-12-08T00:00'},resolve));
 await page.reload();await settle();
 expect(root.querySelector('[role="alert"]').textContent).toContain('From date/time must be before');
 expect(axios.get.mock.calls.length).toBe(1);
 Simulate.click(Array.from(root.querySelectorAll('button')).find(b=>b.textContent==='Clear'));await settle();
 expect(root.querySelector('[role="alert"]')).toBe(null);expect(root.querySelector('tbody')).not.toBe(null);
});
