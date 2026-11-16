import React from 'react';
import ReactDOM from 'react-dom';
import {MemoryRouter} from 'react-router-dom';
import TestUtils from 'react-dom/test-utils';
import axios from 'axios';
import AutomationJourney from './AutomationJourney';
import AutomationWorkflowEditor from './AutomationWorkflowEditor';
jest.mock('axios',()=>({get:jest.fn(),post:jest.fn()}));
jest.mock('../components/MenuNavbar',()=>({children})=><div>{children}</div>);
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
const data=()=>({automation:{id:'a',name:'Owned journey',status:'published',published_revision:1,nodes:[
  {id:'wait',type:'wait_duration',label:'Wait here',duration:{days:1,hours:0,minutes:0}},
  {id:'jump',type:'go_to',label:'Loop back',target_node_id:'wait'}, {id:'end',type:'exit',label:'End'}]},
  enrolment:{id:'e',contact_email:'owned@example.invalid',status:'waiting',current_node_id:'wait'},
  history:[{id:'run1',node_id:'wait',node_type:'wait_duration',node_label:'Wait here',status:'completed',action:'wait_start',published_revision:1}],
  visits:{wait:2},expected:'abc',advance_allowed:true,page:1,has_more:false,handoffs:[]});
let root;
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);axios.get.mockImplementation(()=>Promise.resolve({data:data()}));axios.post.mockImplementation(()=>Promise.resolve({data:{updated:true}}));});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);document.body.removeChild(root);jest.clearAllMocks();});
it('renders a finite read-only graph with current/visit labels and no workflow mutation controls',()=>{
  const payload=data();const update=jest.fn();ReactDOM.render(<AutomationWorkflowEditor readOnly nodes={payload.automation.nodes} currentNodeId="wait" journeyVisits={payload.visits} update={update}/>,root);
  expect(root.textContent).toContain('Current position');expect(root.textContent).toContain('Recorded 2 runs');
  const labels=Array.from(root.querySelectorAll('button')).map(button=>button.getAttribute('aria-label') || button.textContent);
  expect(labels.some(label=>/^(Edit |Delete |Add |Move step|Publish|Save)/.test(label))).toBe(false);
  expect(root.querySelectorAll('[draggable=true]')).toHaveLength(0);
  expect(root.querySelectorAll('[data-preview-node-id="wait"]')).toHaveLength(1);
  expect(update).not.toHaveBeenCalled();
});
it('loads one enrolment without mutating it and advances only after an explicit operator action',async()=>{
  ReactDOM.render(<MemoryRouter><AutomationJourney match={{params:{id:'a',enrolmentId:'e'}}}/></MemoryRouter>,root);await tick();
  expect(axios.get).toHaveBeenCalledWith('/api/automations/a/enrolments/e/journey?page=1');expect(axios.post).not.toHaveBeenCalled();
  expect(root.textContent).toContain('owned@example.invalid');expect(root.textContent).toContain('Actual journey history');
  expect(root.querySelector('a').getAttribute('href')).toContain('/contacts/editcontact?id=owned%40example.invalid');
  const advance=Array.from(root.querySelectorAll('button')).find(button=>button.textContent==='Finish wait and advance');TestUtils.Simulate.click(advance);await tick();
  expect(axios.post).toHaveBeenCalledTimes(1);const [url,payload]=axios.post.mock.calls[0];expect(url).toBe('/api/automations/a/enrolments/e/journey/control');expect(payload.action).toBe('advance');expect(payload.expected).toBe('abc');expect(payload.request_id).toMatch(/^journey-/);
});
it('shows an unavailable control reason and preserves history without exposing editing',async()=>{
  axios.get.mockImplementation(()=>Promise.resolve({data:{...data(),advance_allowed:false,advance_reason:'Delivery outcome is uncertain.'}}));
  ReactDOM.render(<MemoryRouter><AutomationJourney match={{params:{id:'a',enrolmentId:'e'}}}/></MemoryRouter>,root);await tick();
  expect(root.textContent).toContain('Delivery outcome is uncertain.');expect(root.textContent).not.toContain('Finish wait and advance');expect(axios.post).not.toHaveBeenCalled();
});
it('handles load errors without silently changing contact state',async()=>{
  axios.get.mockImplementation(()=>Promise.reject(new Error('offline')));
  ReactDOM.render(<MemoryRouter><AutomationJourney match={{params:{id:'a',enrolmentId:'e'}}}/></MemoryRouter>,root);await tick();
  expect(root.querySelector('[role=alert]').textContent).toContain('Unable to load');expect(axios.post).not.toHaveBeenCalled();
});

it('refreshes the authoritative position after a rejected manual action',async()=>{
  ReactDOM.render(<MemoryRouter><AutomationJourney match={{params:{id:'a',enrolmentId:'e'}}}/></MemoryRouter>,root);await tick();
  axios.post.mockImplementation(()=>Promise.reject({response:{data:{title:'The contact moved'}}}));
  axios.get.mockImplementation(()=>Promise.resolve({data:{...data(),advance_allowed:false,advance_reason:'Held for review',enrolment:{...data().enrolment,status:'held'}}}));
  TestUtils.Simulate.click(Array.from(root.querySelectorAll('button')).find(b=>b.textContent==='Finish wait and advance'));await tick();await tick();
  expect(root.textContent).toContain('The contact moved');expect(root.textContent).toContain('Held for review');expect(root.textContent).not.toContain('Finish wait and advance');
});

it('distinguishes sender acceptance from a provider delivery report',async()=>{
  axios.get.mockImplementation(()=>Promise.resolve({data:{...data(),history:[{...data().history[0],email_delivery_status:'accepted',automation_email_name:'Owned welcome',subject:'Welcome'}]}}));
  ReactDOM.render(<MemoryRouter><AutomationJourney match={{params:{id:'a',enrolmentId:'e'}}}/></MemoryRouter>,root);await tick();
  expect(root.textContent).toContain('Accepted by sender; delivery confirmation is separate');expect(root.textContent).toContain('Owned welcome');expect(root.textContent).not.toContain('Provider reported delivery');
});

it('shows the fixed notification recipient separately from the enrolled contact',async()=>{
  axios.get.mockImplementation(()=>Promise.resolve({data:{...data(),history:[{...data().history[0],node_type:'notify_email',email_delivery_status:'accepted',recipient_email:'team@example.net',subject:'Scorecard completed'}]}}));
  ReactDOM.render(<MemoryRouter><AutomationJourney match={{params:{id:'a',enrolmentId:'e'}}}/></MemoryRouter>,root);await tick();
  expect(root.textContent).toContain('Notification to team@example.net');expect(root.textContent).toContain('Scorecard completed');expect(root.textContent).toContain('owned@example.invalid');expect(root.textContent).toContain('Accepted by sender');
});
