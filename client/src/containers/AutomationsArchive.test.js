import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import {MemoryRouter} from 'react-router-dom';
import axios from 'axios';
import Automations from './Automations';
import Automation from './Automation';
import notify from '../utils/notify';
jest.mock('axios',()=>({post:jest.fn(),patch:jest.fn(),delete:jest.fn()}));
jest.mock('../components/LoadSave',()=>options=>options.extend);
jest.mock('../components/MenuNavbar',()=>({children})=>require('react').createElement('div',null,children));
jest.mock('../components/SaveNavbar',()=>({buttons,children})=>require('react').createElement('div',null,buttons,children));
jest.mock('react-select2-wrapper',()=>()=>null);
jest.mock('../utils/notify',()=>({show:jest.fn()}));
let root,page,props;
const clickText=text=>TestUtils.Simulate.click(Array.from(root.querySelectorAll('a,button')).find(el=>el.textContent===text));
beforeEach(()=>{
 root=document.createElement('div');document.body.appendChild(root);
 props={data:[{id:'used',name:'Used journey',status:'published',can_delete:false},{id:'unused',name:'Unused draft',status:'draft',can_delete:true},{id:'archived',name:'Retained journey',status:'paused',archived:true,can_delete:false}],history:{push:jest.fn()},reload:jest.fn(()=>Promise.resolve())};
 ReactDOM.render(<MemoryRouter><Automations ref={value=>{page=value;}} {...props}/></MemoryRouter>,root);axios.post.mockReset();notify.show.mockReset();
});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();});
it('separates archived journeys and only offers hard deletion for eligible drafts',()=>{
 expect(root.textContent).toContain('Used journey');expect(root.textContent).not.toContain('Retained journey');
 expect(root.querySelectorAll('[role=menuitem]')).not.toHaveLength(0);
 expect(Array.from(root.querySelectorAll('[role=menuitem]')).filter(el=>el.textContent==='Delete')).toHaveLength(1);
 clickText('Archived (1)');expect(root.textContent).toContain('Retained journey');expect(root.textContent).not.toContain('Used journey');expect(root.textContent).toContain('Restore automation');
});
it('explains pause/retention and prevents duplicate archive requests',async()=>{
 page.setState({archiveTarget:props.data[0]});
 expect(document.body.textContent).toContain('blocks new enrolments');expect(document.body.textContent).toContain('leaves it paused');
 let resolve;axios.post.mockImplementation(()=>new Promise(yes=>{resolve=yes;}));
 const pending=page.archiveConfirmed();await page.archiveConfirmed();expect(axios.post).toHaveBeenCalledTimes(1);
 expect(axios.post).toHaveBeenCalledWith('/api/automations/used/archive');resolve({data:{}});await pending;
 expect(props.reload).toHaveBeenCalledTimes(1);expect(page.state.archiveTarget).toBe(null);expect(axios.delete).not.toHaveBeenCalled();
});
it('restores into the current list without issuing a resume request',async()=>{
 clickText('Archived (1)');axios.post.mockReturnValue(Promise.resolve({data:{status:'paused',archived:false}}));
 await page.restoreClicked(props.data[2]);expect(axios.post).toHaveBeenCalledTimes(1);expect(axios.post).toHaveBeenCalledWith('/api/automations/archived/restore');expect(page.state.showArchived).toBe(false);
});
it('retains the archive view and reports failures',async()=>{
 clickText('Archived (1)');axios.post.mockReturnValue(Promise.reject({response:{data:{title:'Restore unavailable'}}}));
 await page.restoreClicked(props.data[2]);expect(page.state.showArchived).toBe(true);expect(notify.show).toHaveBeenCalledWith('Restore unavailable','error');expect(props.reload).not.toHaveBeenCalled();
});
it('opens archived direct routes read-only and requires restoration before editing',async()=>{
 let editor;ReactDOM.render(<MemoryRouter><Automation ref={value=>{editor=value;}} id="archived" data={{name:'Retained journey',archived:true,status:'paused',draft:{nodes:[]}}} history={props.history} reload={props.reload}/></MemoryRouter>,root);
 expect(root.textContent).toContain('Archived automation');expect(root.querySelector('input')).toBe(null);expect(root.textContent).not.toContain('Publish');
 axios.post.mockReturnValue(Promise.resolve({data:{archived:false,status:'paused'}}));await editor.restoreArchived();expect(axios.post).toHaveBeenCalledWith('/api/automations/archived/restore');expect(props.reload).toHaveBeenCalledTimes(1);
});
