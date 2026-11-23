import React from 'react';
import ReactDOM from 'react-dom';
import Details from './AutomationEmailEngagement';
const fixture = status => ({id:'e', subject:'Original subject', engagement:{subject_test:{status,winner_id:'a',variants:[
  {id:'a',subject:'Winner <hello>',or_rate:.5,ctr:.25,ctor:.5},
  {id:'b',subject:'Alternative subject',or_rate:.2,ctr:.1,ctor:.5},
]}}});
let root;
beforeEach(()=>{root=document.createElement('div');});
afterEach(()=>ReactDOM.unmountComponentAtNode(root));
it('shows each running subject and its current rates',()=>{
 ReactDOM.render(<Details email={fixture('collecting')} />,root);
 expect(root.textContent).toContain('Winner <hello>OR 50.00% · CTR 25.00% · CTOR 50.00%');
 expect(root.textContent).toContain('Alternative subjectOR 20.00% · CTR 10.00% · CTOR 50.00%');
 expect(root.querySelector('hello')).toBe(null);
});
it('shows only the selected winner and its figures',()=>{
 ReactDOM.render(<Details email={fixture('selected')} />,root);
 expect(root.textContent).toContain('Winning subjectWinner <hello>OR 50.00%');
 expect(root.textContent).not.toContain('Alternative');
 expect(root.textContent).not.toContain('Original');
});
it('omits Velocity experiment information for Postmark-only email usage',()=>{
 ReactDOM.render(<Details email={fixture('collecting')} data={{draft:{nodes:[{type:'send_postmark',automation_email_id:'e'}]}}} />,root);
 expect(root.textContent).toBe('Subject: Original subject');
 expect(root.querySelector('.email-engagement-rates')).toBe(null);
});
