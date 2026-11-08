import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import axios from 'axios';
import DmarcReporting from './DmarcReporting';
jest.mock('axios',()=>({get:jest.fn(),put:jest.fn(),post:jest.fn()}));
jest.mock('../components/MenuNavbar',()=>props=><div>{props.children}</div>);
jest.mock('../components/TitlePage',()=>props=><h1>{props.title}</h1>);
const config=()=>({installed:true,configured:true,mailbox:{label:'Owned connection',report_address:'dmarc@example.test',imap_host:'mail.example.test',
  username:'dmarc@example.test',imap_port:993,password_configured:true,enabled:true,state:{status:'connected',last_success_at:'2026-11-07T14:00:00Z'}},
  domains:[{domain:'example.test',verified_at:null,verification_record:{name:'_edcom-dmarc.example.test',value:'edcom-dmarc-verification=owned-proof'},report_uri:'mailto:dmarc@example.test'}],reports:[]});
describe('customer DMARC reporting',()=>{
  let div,instance;
  const flush=async()=>{for(let i=0;i<8;i++)await Promise.resolve();};
  const button=text=>Array.from(div.querySelectorAll('button')).find(x=>x.textContent===text);
  const mount=extra=>{instance=ReactDOM.render(<DmarcReporting user={{admin:false}} loggedInUID="owned-user" loggedInCookie="owned-cookie" {...extra}/>,div);};
  beforeEach(()=>{
    div=document.createElement('div');document.body.appendChild(div);jest.useFakeTimers();
    axios.get.mockReset();axios.put.mockReset();axios.post.mockReset();
    axios.get.mockReturnValue(Promise.resolve({data:config()}));
    axios.put.mockReturnValue(Promise.resolve({data:config()}));
    axios.post.mockReturnValue(Promise.resolve({data:{queued:true}}));
  });
  afterEach(()=>{ReactDOM.unmountComponentAtNode(div);div.remove();jest.clearAllTimers();});
  it('shows exact domain proof and keeps missing reports explicit',async()=>{
    mount();await flush();
    expect(div.textContent).toContain('_edcom-dmarc.example.test');
    expect(div.textContent).toContain('edcom-dmarc-verification=owned-proof');
    expect(div.textContent).toContain('No reports received yet');
    expect(div.textContent).toContain('do not establish Inbox placement');
    expect(div.querySelector('#password').value).toBe('');
    expect(axios.get.mock.calls[0][1].headers['X-Auth-UID']).toBe('owned-user');
  });
  it('saves only supported mailbox fields and clears the password after success',async()=>{
    mount();await flush();
    TestUtils.Simulate.change(div.querySelector('#password'),{target:{id:'password',value:'fixture-password'}});
    TestUtils.Simulate.submit(div.querySelector('form'));await flush();
    const payload=axios.put.mock.calls[0][1];
    expect(payload.password).toBe('fixture-password');
    expect(payload.domains).toEqual(['example.test']);
    expect(payload.state).toBeUndefined();
    expect(payload.password_configured).toBeUndefined();
    expect(div.querySelector('#password').value).toBe('');
    expect(axios.put.mock.calls[0][2].headers['X-DMARC-Action']).toBe('1');
  });
  it('deduplicates check clicks and shows the queued scheduler state',async()=>{
    mount();await flush();let resolve;
    axios.post.mockReturnValue(new Promise(done=>{resolve=done;}));
    TestUtils.Simulate.click(button('Check mailbox now'));TestUtils.Simulate.click(button('Check mailbox now'));
    expect(axios.post.mock.calls.length).toBe(1);
    resolve({data:{queued:true}});await flush();
    expect(div.textContent).toContain('next five-minute scheduler tick');
  });
  it('ignores an old account response and clears unsaved credentials on account changes',async()=>{
    let oldResolve;
    axios.get.mockReturnValueOnce(new Promise(done=>{oldResolve=done;}));
    mount();
    const other=config();other.mailbox.report_address='new@other.test';other.domains=[];other.mailbox.label='New customer';
    axios.get.mockReturnValue(Promise.resolve({data:other}));
    mount({loggedInUID:'other-user',loggedInCookie:'other-cookie'});
    await flush();
    const old=config();old.mailbox.label='Private old customer';
    oldResolve({data:old});await flush();
    expect(div.textContent).not.toContain('Private old customer');
    expect(div.querySelector('#report_address').value).toBe('new@other.test');
    expect(div.querySelector('#password').value).toBe('');
    expect(axios.get.mock.calls[1][1].headers['X-Auth-UID']).toBe('other-user');
  });
  it('renders exact report counts and source results as escaped text',async()=>{
    const view=config();view.reports=[{report_key:'a'.repeat(64),domain:'example.test',reporter:'<img src=x>',report_id:'owned',end:1793886400,total:5,aligned:3}];
    axios.get.mockReturnValueOnce(Promise.resolve({data:view}));
    mount();await flush();
    expect(div.textContent).toContain('3 (60.0%)');
    expect(div.querySelectorAll('img').length).toBe(0);
    axios.get.mockReturnValueOnce(Promise.resolve({data:{domain:'example.test',reporter:'Owned fixture',report_id:'owned',row_count:2,warnings:['missing_org_name','zero_length_period','<img src=x>'],
      rows:[{source_ip:'192.0.2.1',count:3,dkim:'pass',spf:'fail',disposition:'none'},{source_ip:'2001:db8::1',count:2,dkim:'fail',spf:'fail',disposition:'quarantine'}]}}));
    TestUtils.Simulate.click(button('View sources'));await flush();
    expect(div.textContent).toContain('192.0.2.1');expect(div.textContent).toContain('2001:db8::1');
    expect(div.textContent).toContain('up to 200 of 2 rows');
    expect(div.textContent).toContain('supplied contact address');
    expect(div.textContent).toContain('reporting period may be incomplete');
    expect(div.querySelectorAll('img').length).toBe(0);
  });
  it('shows a failed verification without inventing a verified state',async()=>{
    mount();await flush();
    axios.post.mockReturnValue(Promise.reject({response:{data:{title:'The domain verification TXT record is not published yet'}}}));
    TestUtils.Simulate.click(button('Verify example.test'));await flush();
    expect(div.textContent).toContain('The domain verification TXT record is not published yet');
    expect(div.textContent).toContain('Verification required');
  });
  it('keeps storage exhaustion visible instead of presenting a clean empty inbox',async()=>{
    const view=config();view.quota_messages=2;
    axios.get.mockReturnValueOnce(Promise.resolve({data:view}));
    mount();await flush();
    expect(div.textContent).toContain('Report storage limit reached for 2 messages');
    expect(div.textContent).toContain('Those messages remain in the mailbox');
  });

  it('shows stalled collection as stale even when the last connection succeeded',async()=>{
    const view=config();view.collector_stale=true;
    axios.get.mockReturnValueOnce(Promise.resolve({data:view}));
    mount();await flush();
    expect(div.textContent).toContain('Report checks are overdue');
    expect(div.textContent).toContain('Scheduled mailbox checks are overdue');
  });

  it('prepares new addresses without dropping the existing inbox or sending its credentials',async()=>{
    const view=config();view.managed={available:true,reporting_domain:'reports.example.test'};
    axios.get.mockReturnValueOnce(Promise.resolve({data:view}));
    mount();await flush();
    TestUtils.Simulate.change(div.querySelector('#mode'),{target:{id:'mode',value:'managed'}});
    await flush();
    expect(div.querySelector('#password')).toBe(null);
    expect(button('Prepare new reporting addresses').disabled).toBe(false);
    const overlap=config();overlap.mailbox.handover={enabled:true,status:'prepared'};
    overlap.managed=view.managed;
    overlap.domains[0].managed_report_uri='mailto:r-'+('a'.repeat(48))+'@reports.example.test';
    axios.put.mockReturnValueOnce(Promise.resolve({data:overlap}));
    TestUtils.Simulate.submit(div.querySelector('form'));await flush();
    expect(axios.put.mock.calls[0][0]).toBe('/api/dmarc-reporting/managed');
    expect(axios.put.mock.calls[0][1]).toEqual({domains:['example.test'],enabled:true,confirm_switch:false,prepare_only:true});
    expect(div.textContent).toContain(overlap.domains[0].managed_report_uri);
    expect(div.textContent).toContain('Your old inbox is still connected');
    expect(div.querySelector('#password').value).toBe('');
    expect(button('Finish changeover')).toBeDefined();
    TestUtils.Simulate.click(button('Finish changeover'));await flush();
    expect(axios.post).not.toHaveBeenCalled();
    axios.post.mockReturnValueOnce(Promise.reject({response:{data:{title:'Wait for a matching report'}}}));
    TestUtils.Simulate.click(button('Verify and finish changeover'));await flush();
    expect(axios.post.mock.calls[0][1]).toEqual({confirm_stop_imap:true});
    expect(div.textContent).toContain('Wait for a matching report');
    expect(div.textContent).toContain('Your old inbox is still connected');
  });
  it('keeps managed storage and report-review warnings visible',async()=>{
    const managed=config();managed.mailbox.mode='managed';managed.mailbox.password_configured=false;
    managed.managed={available:true};managed.managed_review_messages=1;managed.receipt_capacity_reached=true;
    managed.domains[0].report_uri='mailto:r-'+('a'.repeat(48))+'@reports.example.test';
    axios.get.mockReturnValueOnce(Promise.resolve({data:managed}));
    mount();await flush();
    expect(button('Check for reports now').disabled).toBe(false);
    expect(button('Stop collection').disabled).toBe(false);
    expect(div.textContent).toContain('1 incoming message could not be fully imported');
    expect(div.textContent).toContain('Pending messages are retained until processed');
    expect(div.textContent).toContain('Processing history is full');
  });
  it('saves a numeric inbox interval and displays the selected value',async()=>{
    mount();await flush();
    expect(div.querySelector('#collection_interval_minutes').value).toBe('120');
    TestUtils.Simulate.change(div.querySelector('#collection_interval_minutes'),{target:{id:'collection_interval_minutes',value:'240'}});
    TestUtils.Simulate.submit(div.querySelector('form'));await flush();
    expect(axios.put.mock.calls[0][1].collection_interval_minutes).toBe(240);
  });
  it('does not offer unavailable managed reception as an active choice',async()=>{
    mount();await flush();
    expect(div.querySelector('option[value="managed"]').disabled).toBe(true);
  });
  it('shows a stopped managed receiver without an inbox error or an overdue schedule',async()=>{
    const view=config();view.mailbox.mode='managed';view.mailbox.enabled=false;view.mailbox.password_configured=false;
    view.mailbox.state.status='disconnected';view.mailbox.next_due_at='2026-11-01T00:00:00Z';view.collector_stale=true;
    view.managed={available:true};
    axios.get.mockReturnValueOnce(Promise.resolve({data:view}));mount();await flush();
    expect(div.textContent).toContain('Report collection stopped');
    expect(div.textContent).toContain('Next check due: Not scheduled');
    expect(div.textContent).toContain('will not accept messages');
    expect(div.textContent).not.toContain('Inbox disconnected');
    expect(div.textContent).not.toContain('Report checks are overdue');
    expect(button('Stop collection').disabled).toBe(true);
    expect(button('Check for reports now').disabled).toBe(true);
    TestUtils.Simulate.change(div.querySelector('#mode'),{target:{id:'mode',value:'imap'}});
    expect(div.textContent).toContain('Report collection stopped');
  });
  it('keeps a paused inbox separate from a disconnected inbox',async()=>{
    const view=config();view.mailbox.enabled=false;view.mailbox.next_due_at='2026-11-01T00:00:00Z';view.collector_stale=true;
    axios.get.mockReturnValueOnce(Promise.resolve({data:view}));mount();await flush();
    expect(div.textContent).toContain('Checks are paused');
    expect(div.textContent).toContain('Next check due: Not scheduled');
    expect(button('Disconnect mailbox').disabled).toBe(false);
    expect(button('Check mailbox now').disabled).toBe(true);
  });

});
