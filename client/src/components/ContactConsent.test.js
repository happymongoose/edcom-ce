import React from 'react';
import ReactDOM from 'react-dom';
import axios from 'axios';
import ContactConsent from './ContactConsent';
jest.mock('axios',()=>({get:jest.fn()}));
let div;
beforeEach(()=>{div=document.createElement('div');});
afterEach(()=>ReactDOM.unmountComponentAtNode(div));
it('explains independent restrictions and dated evidence without implying that an import resubscribes',async()=>{
 axios.get.mockReturnValue(Promise.resolve({data:{page:1,has_more:false,events:[{type:'withdrawn',occurred_at:'2026-11-09T10:00:00Z',source:'Owned signup'}]}}));
 ReactDOM.render(<ContactConsent email="owned@example.invalid" status={{label:'Complaint recorded',reasons:['Complaint recorded','Unsubscribed']}}/>,div);
 await Promise.resolve();await Promise.resolve();
 expect(div.textContent).toContain('Complaint recorded');expect(div.textContent).toContain('Unsubscribed');
 expect(div.textContent).toContain('Consent withdrawn');expect(div.textContent).toContain('does not resubscribe');
});
it('distinguishes unavailable history from no recorded history',async()=>{
 axios.get.mockReturnValue(Promise.reject(new Error('offline')));
 ReactDOM.render(<ContactConsent email="owned@example.invalid"/>,div);
 await Promise.resolve();await Promise.resolve();
 expect(div.querySelector('[role="alert"]').textContent).toContain('unavailable');
 expect(div.textContent).not.toContain('No dated consent events');
});
