import React from 'react';
import ReactDOM from 'react-dom';
import axios from 'axios';
import ExclusionAdd,{validExclusionContext} from './ExclusionAdd';
import BroadcastDetails from './BroadcastDetails';
jest.mock('axios',()=>({get:jest.fn(),post:jest.fn()}));
jest.mock('../components/SaveNavbar',()=>p=><div><h1>{p.title}</h1><button onClick={p.onBack}>Back</button>{p.children}</div>);
let root;
const props=search=>({history:{location:{search},push:jest.fn()},location:{search},match:{params:{}}});
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);axios.get.mockReset();axios.post.mockReset();});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();});
it('does not submit an exclusion with missing or array-valued context, even through the confirm handler',async()=>{
 for(const search of ['','?id=new&name=Owned&type=emails','?id=e&name=Owned&type[]=emails']){
  const p=props(search);const instance=ReactDOM.render(<ExclusionAdd {...p}/>,root);
  expect(root.querySelector('[role=alert]').textContent).toContain('Choose');
  instance.handleSubmit({preventDefault:jest.fn()});await instance.confirmClicked(true);
  expect(instance.state.showConfirm).toBe(false);
  ReactDOM.unmountComponentAtNode(root);
 }
 expect(axios.post).not.toHaveBeenCalled();
 expect(validExclusionContext({id:'e',name:'Owned',type:'emails'})).toBe(true);
 expect(validExclusionContext({id:'d',name:'Owned',type:'domains'})).toBe(true);
});
it('shows useful instructions for invalid event context without an API request',()=>{
 for(const search of ['','?cmd[]=open','?cmd=constructor','?cmd=unrecognised']){
  ReactDOM.render(<BroadcastDetails {...props(search)}/>,root);
  expect(root.querySelector('[role=alert]').textContent).toContain('Choose an event');
  ReactDOM.unmountComponentAtNode(root);
 }
 expect(axios.get).not.toHaveBeenCalled();
});
it('loads valid event details and returns safely when returnto is external',async()=>{
 axios.get.mockImplementation(()=>Promise.resolve({data:{records:[],total:0,page_size:50}}));
 const p=props('?id=owned&cmd=open&returnto=%2F%2Fevil.invalid');
 ReactDOM.render(<BroadcastDetails {...p}/>,root);
 for(let i=0;i<15;i++)await Promise.resolve();
 expect(axios.get).toHaveBeenCalledWith('/api/broadcasts/owned/details?cmd=open&page=1');
 expect(root.textContent).toContain('No events found');root.querySelector('button').click();
 expect(p.history.push).toHaveBeenCalledWith('/broadcasts');
});
