import React from 'react';
import ReactDOM from 'react-dom';
import {MemoryRouter} from 'react-router-dom';
import axios from 'axios';
import PolicyServers from './PolicyServers';
import {StatMsgs,validMessageFilters} from './StatMsgs';
jest.mock('axios',()=>({get:jest.fn()}));
let root;
const settle=async()=>{for(let i=0;i<20;i++)await Promise.resolve();};
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);axios.get.mockReset();});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();});
it('loads a new policy server step with no configured servers',async()=>{
 axios.get.mockImplementation(()=>Promise.resolve({data:[]}));
 ReactDOM.render(<MemoryRouter><PolicyServers location={{search:'?id=new'}} history={{location:{search:'?id=new'},push:jest.fn()}} match={{params:{}}}/></MemoryRouter>,root);
 await settle();expect(root.textContent).toContain('No servers found');expect(root.querySelector('[role="heading"]').textContent).toBe('Policy Editor');
});
it('rejects absent, array-valued, reversed and invalid report dates without a request',()=>{
 for(const search of ['','?type[]=hard','?type=hard&start=no&end=no','?type=hard&start=2026-11-09&end=2026-11-08']){
  ReactDOM.unmountComponentAtNode(root);
  ReactDOM.render(<StatMsgs history={{location:{search},push:jest.fn()}} location={{search}}/>,root);
  expect(root.querySelector('[role="alert"]').textContent).toContain('date range');
 }
 expect(axios.get).not.toHaveBeenCalled();
});
it('keeps valid report filters and presents retry after failure',async()=>{
 expect(validMessageFilters({type:'hard',start:'2026-11-08',end:'2026-11-09'})).toBe(true);
 axios.get.mockImplementationOnce(()=>Promise.reject(new Error('unavailable'))).mockImplementation(()=>Promise.resolve({data:[]}));
 const search='?type=hard&start=2026-11-08&end=2026-11-09&cid=owned';
 ReactDOM.render(<StatMsgs history={{location:{search},push:jest.fn()}} location={{search}}/>,root);await settle();
 expect(root.querySelector('[role="alert"]').textContent).toContain('retry');
 root.querySelector('button').click();await settle();expect(root.textContent).toContain('No messages found');
 expect(axios.get.mock.calls[1][0]).toContain('&cid=owned&type=hard');
});
