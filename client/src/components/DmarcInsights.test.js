import React from 'react';
import ReactDOM from 'react-dom';
import DmarcInsights from './DmarcInsights';
const summary=()=>({days:14,reports:2,messages:10,passed:8,failed:2,sources_truncated:false,
 domains:[{domain:'example.test',reports:2,reporters:1,passed:8,failed:2,end:1794500000}],
 sources:[{domain:'example.test',ip:'192.0.2.1',messages:8,passed:8,failed:0,rejected:0,quarantined:0,known_edcom:true},
 {domain:'example.test',ip:'192.0.2.2',messages:2,passed:0,failed:2,rejected:1,quarantined:1,known_edcom:false}]});
describe('plain English DMARC findings',()=>{
 let div;beforeEach(()=>{div=document.createElement('div');document.body.appendChild(div);});afterEach(()=>{ReactDOM.unmountComponentAtNode(div);div.remove();});
 it('explains failures without declaring unfamiliar servers to be attackers',()=>{
  ReactDOM.render(<DmarcInsights summary={summary()}/>,div);
  expect(div.textContent).toContain('8 of 10 reported emails passed');expect(div.textContent).toContain('2 could not be verified');
  expect(div.textContent).toContain('Your EDCOM server');expect(div.textContent).toContain('Unidentified sending server');
  expect(div.textContent).toContain('forwarded mail or impersonation');expect(div.textContent).toContain('rejecting 1 and quarantining 1');
  expect(div.textContent).toContain('does not prove Inbox placement');expect(div.textContent).toContain('does not change DNS');
 });
 it('keeps absent data explicit and escapes receiver-authored values',()=>{
  const view=summary();view.reports=0;ReactDOM.render(<DmarcInsights summary={view}/>,div);expect(div.textContent).toContain('no recent reports');expect(div.textContent).not.toContain('No authentication failures');
  view.reports=2;view.domains[0].domain='<img src=x onerror=alert(1)>';ReactDOM.render(<DmarcInsights summary={view}/>,div);expect(div.querySelectorAll('img').length).toBe(0);
 });
 it('bounds the initial source list and makes overall totals independent of the displayed subset',()=>{
  const view=summary();view.sources=Array.from({length:12},(_,i)=>({...view.sources[1],ip:'192.0.2.'+i}));view.sources_truncated=true;
  ReactDOM.render(<DmarcInsights summary={view}/>,div);expect(div.textContent).toContain('first 100 sources');expect(div.textContent).toContain('Show 2 more sources');
  const more=Array.from(div.querySelectorAll('details')).find(x=>x.querySelector('summary').textContent==='Show 2 more sources');expect(more.hasAttribute('open')).toBe(false);
  expect(div.textContent).toContain('8 of 10 reported emails');
 });
 it('does not hide overdue collection behind passing historical results',()=>{
  const view=summary();view.failed=0;view.passed=10;
  ReactDOM.render(<DmarcInsights summary={view} collectorStale={true}/>,div);
  expect(div.textContent).toContain('Report collection is overdue');expect(div.textContent).toContain('may be out of date');
 });

});
