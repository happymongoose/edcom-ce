import React from 'react';
import ReactDOM from 'react-dom';
import moment from 'moment';
import Timeframe from './Timeframe';
jest.mock('react-bootstrap-daterangepicker',()=>({children})=><div>{children}</div>);
let root;
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();});
it('exposes the complete date range as a named button and keeps the icon separate',()=>{
 const start=moment('2026-11-08T21:00:00'),end=moment('2026-11-11T00:00:00');
 ReactDOM.render(<Timeframe initialStart={start} initialEnd={end} onChange={jest.fn()}/>,root);
 const button=root.querySelector('button');expect(button.type).toBe('button');
 expect(button.getAttribute('aria-label')).toBe('Date range: '+start.format('lll')+' to '+end.format('lll'));
 expect(button.querySelector('span').textContent).toContain(end.format('lll'));
 expect(button.querySelector('i').getAttribute('aria-hidden')).toBe('true');
 expect(root.querySelector('input')).toBe(null);
});
it('preserves applying the selected range and its hourly rounding contract',()=>{
 const changed=jest.fn(),start=moment('2026-11-08T21:00:00'),end=moment('2026-11-11T00:00:00');
 const instance=ReactDOM.render(<Timeframe initialStart={start} initialEnd={end} onChange={changed}/>,root);
 instance.onApply(null,{startDate:moment('2026-11-08T22:37:21'),endDate:moment('2026-11-09T23:19:59')});
 expect(changed).toHaveBeenCalledTimes(1);
 expect(changed.mock.calls[0][0].format('HH:mm:ss')).toBe('22:00:00');expect(changed.mock.calls[0][1].format('HH:mm:ss')).toBe('23:00:00');
 expect(root.querySelector('span').textContent).toContain(changed.mock.calls[0][0].format('lll'));
});
