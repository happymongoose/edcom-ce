import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import {MemoryRouter} from 'react-router-dom';
import axios from 'axios';
import {ContactsFind} from './ContactsFind';
import notify from '../utils/notify';

jest.mock('axios',()=>({post:jest.fn(),get:jest.fn()}));
jest.mock('../utils/notify',()=>({show:jest.fn()}));
jest.mock('timeout-as-promise',()=>()=>Promise.resolve());
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
const result=(email='first@example.invalid')=>({metadata_version:1,allprops:['Email','!!added','School.Name'],
  rows:[{Email:email,'!!added':'1700000000','School.Name':'Oak School'}],count:1,
  has_previous:false,has_next:false,first_cursor:{value:email,email},last_cursor:{value:email,email}});
let container,editor;
beforeEach(()=>{container=document.createElement('div');document.body.appendChild(container);axios.post.mockImplementation(()=>Promise.resolve({data:{result:result()}}));});
afterEach(()=>{ReactDOM.unmountComponentAtNode(container);container.remove();jest.clearAllMocks();});
const mount=()=>ReactDOM.render(<MemoryRouter><ContactsFind ref={value=>{editor=value;}}
  id="owned-list" list={{name:'Owned list'}} setLoadedCB={jest.fn()} history={{push:jest.fn()}}/></MemoryRouter>,container);

it('shows contact creation time and exposes independent sorting controls for every displayed field',async()=>{
  mount();await editor.handleSearch();await tick();
  expect(container.querySelector('time').getAttribute('datetime')).toBe('2023-11-14T22:13:20.000Z');
  expect(container.textContent).toContain('Oak School');
  ['Email','Added','School.Name'].forEach(label=>{
    expect(container.querySelector('[aria-label="Sort by '+label+' ascending"]')).not.toBe(null);
    expect(container.querySelector('[aria-label="Sort by '+label+' descending"]')).not.toBe(null);
  });
  TestUtils.Simulate.click(container.querySelector('[aria-label="Sort by Added descending"]'));await tick();
  const payload=axios.post.mock.calls[1][1];
  expect(payload.sort).toEqual({id:'!!added',desc:true});expect(payload.include_added).toBe(true);
  expect(payload.before).toBeUndefined();expect(payload.after).toBeUndefined();
  expect(container.querySelector('[aria-sort="descending"]').textContent).toContain('Added');
});

it('retains the selected order and filter when paging with a unique value-and-email cursor',async()=>{
  mount();await editor.handleSearch();
  editor.setState({filter:'Unsubscribed',sort:{id:'School.Name',desc:true}});
  const cursor={value:'Oak School',email:'last@example.invalid'};
  editor.setState({result:{...result(),count:2,has_next:true,last_cursor:cursor}});
  await editor.next();await tick();
  const payload=axios.post.mock.calls[1][1];
  expect(payload.sort).toEqual({id:'School.Name',desc:true});expect(payload.after).toEqual(cursor);
  expect(payload.parts[1].prop).toBe('Unsubscribed');
});

it('distinguishes the creation date from a customer-authored Added field',async()=>{
  const data=result();data.allprops.push('Added');data.rows[0].Added='Imported profile value';
  axios.post.mockImplementation(()=>Promise.resolve({data:{result:data}}));
  mount();await editor.handleSearch();
  expect(container.querySelector('time').getAttribute('datetime')).toBe('2023-11-14T22:13:20.000Z');
  expect(container.querySelector('[aria-label="Sort by Added ascending"]')).not.toBe(null);
  expect(container.querySelector('[aria-label="Sort by Added (custom field) ascending"]')).not.toBe(null);
  expect(container.textContent).toContain('Imported profile value');
});

it('ignores an older completed query after a newer sort has finished',async()=>{
  mount();let resolveFirst;
  axios.post.mockImplementationOnce(()=>new Promise(resolve=>{resolveFirst=resolve;}));
  const first=editor.handleSearch();
  editor.setState({sort:{id:'!!added',desc:true}});
  axios.post.mockImplementationOnce(()=>Promise.resolve({data:{result:result('new@example.invalid')}}));
  await editor.handleSearch();
  resolveFirst({data:{result:result('stale@example.invalid')}});await first;await tick();
  expect(container.textContent).toContain('new@example.invalid');
  expect(container.textContent).not.toContain('stale@example.invalid');
  expect(container.querySelector('[aria-sort="descending"]').textContent).toContain('Added');
});

it('waits for complete date/sort metadata during a rolling release instead of displaying an old worker page',async()=>{
  mount();
  axios.post.mockImplementationOnce(()=>Promise.resolve({data:{result:{...result('old-worker@example.invalid'),metadata_version:undefined}}}));
  axios.post.mockImplementationOnce(()=>Promise.resolve({data:{result:result('ready@example.invalid')}}));
  await editor.handleSearch();await tick();
  expect(axios.post).toHaveBeenCalledTimes(2);
  expect(container.textContent).toContain('ready@example.invalid');
  expect(container.textContent).not.toContain('old-worker@example.invalid');
});

it('bounds transitional retries and leaves an unsuccessful refresh visibly unclaimed',async()=>{
  mount();
  axios.post.mockImplementation(()=>Promise.resolve({data:{result:{...result(),metadata_version:undefined}}}));
  await editor.handleSearch();
  expect(axios.post).toHaveBeenCalledTimes(9);
  expect(notify.show).toHaveBeenCalledWith('The table could not be refreshed. Please try again.','error');
  expect(container.querySelector('.ReactTable')).toBe(null);
});
