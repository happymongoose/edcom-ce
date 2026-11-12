import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import {MemoryRouter} from 'react-router-dom';
import axios from 'axios';
import Automations from './Automations';
import notify from '../utils/notify';
jest.mock('react-select2-wrapper',()=>()=>null);
jest.mock('axios',()=>({post:jest.fn(),patch:jest.fn()}));
jest.mock('../components/LoadSave',()=>options=>options.extend);
jest.mock('../components/MenuNavbar',()=>({children})=>require('react').createElement('div',null,children));
jest.mock('../utils/notify',()=>({show:jest.fn()}));
describe('clone automation from the list',()=>{
 let root,page,props;
 beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);props={data:[{id:'owned',name:'Owned journey',status:'published'}],history:{push:jest.fn()},reload:jest.fn()};ReactDOM.render(<MemoryRouter><Automations ref={value=>{page=value;}} {...props}/></MemoryRouter>,root);axios.post.mockReset();notify.show.mockReset();});
 afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();});
 it('offers the action and opens the newly created copy',async()=>{
  expect(root.textContent).toContain('Clone automation');
  axios.post.mockReturnValue(Promise.resolve({data:{id:'copy'}}));
  await page.cloneClicked(props.data[0]);
  expect(axios.post).toHaveBeenCalledWith('/api/automations/owned/duplicate');
  expect(props.history.push).toHaveBeenCalledWith('/automations/copy');
  expect(page.state.cloningId).toBe(null);
  expect(axios.patch).not.toHaveBeenCalled();
 });
 it('prevents duplicate submissions and retains the list on failure',async()=>{
  let reject;axios.post.mockImplementation(()=>new Promise((resolve,no)=>{reject=no;}));
  const pending=page.cloneClicked(props.data[0]);
  expect(page.state.cloningId).toBe('owned');expect(root.textContent).toContain('Cloning...');
  await page.cloneClicked(props.data[0]);expect(axios.post).toHaveBeenCalledTimes(1);
  reject({response:{data:{title:'Source unavailable'}}});await pending;
  expect(notify.show).toHaveBeenCalledWith('Source unavailable','error');
  expect(page.state.cloningId).toBe(null);expect(props.history.push).not.toHaveBeenCalled();
  axios.post.mockReturnValue(Promise.resolve({data:{id:'retry-copy'}}));
  await page.cloneClicked(props.data[0]);expect(props.history.push).toHaveBeenCalledWith('/automations/retry-copy');
 });
 it('does not navigate back into a clone after the user leaves the list',async()=>{
  let resolve;axios.post.mockImplementation(()=>new Promise(ok=>{resolve=ok;}));
  const pending=page.cloneClicked(props.data[0]);
  ReactDOM.unmountComponentAtNode(root);resolve({data:{id:'late-copy'}});await pending;
  expect(props.history.push).not.toHaveBeenCalled();
 });

});
