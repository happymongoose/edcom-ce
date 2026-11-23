import React from 'react';
import ReactDOM from 'react-dom';
import Rates, {showVelocityRates} from './EmailEngagementRates';
it('distinguishes zero activity from unavailable denominators', () => {
  const root = document.createElement('div');
  ReactDOM.render(<Rates stats={{or_rate: 0, ctr: .125, ctor: null}} transactional />, root);
  expect(root.textContent).toBe('OR 0.00% · CTR 12.50% · CTOR —');
  expect(root.firstChild.title).toContain('older unattributed sends are excluded');
  ReactDOM.unmountComponentAtNode(root);
});
it('hides Postmark-only emails and includes mixed Velocity history', () => {
  const data = {draft: {nodes: [{type: 'send_postmark', automation_email_id: 'e'}]}};
  expect(showVelocityRates({id: 'e'}, data)).toBe(false);
  data.published = {nodes: [{type: 'send_email', automation_email_id: 'e'}]};
  expect(showVelocityRates({id: 'e'}, data)).toBe(true);
});
