import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import ScheduleTime from './ScheduleTime';
let div,onChange,onValidity;
beforeEach(()=>{div=document.createElement('div');onChange=jest.fn();onValidity=jest.fn();});
afterEach(()=>ReactDOM.unmountComponentAtNode(div));
it('requires an explicit choice when a newly entered local time occurs twice',()=>{
 ReactDOM.render(<ScheduleTime zone="Europe/London" value="2026-11-09T09:00:00.000Z" onChange={onChange} onValidity={onValidity}/>,div);
 const input=div.querySelector('input[type="datetime-local"]');
 TestUtils.Simulate.change(input,{target:{value:'2026-10-25T01:30'}});
 expect(onValidity).toHaveBeenLastCalledWith(false);
 expect(div.querySelectorAll('input[type="radio"]').length).toBe(2);
 TestUtils.Simulate.change(div.querySelectorAll('input[type="radio"]')[1]);
 expect(onChange).toHaveBeenLastCalledWith('2026-10-25T01:30:00.000Z');
 expect(onValidity).toHaveBeenLastCalledWith(true);
});
it('retains the exact occurrence of an already stored schedule',()=>{
 ReactDOM.render(<ScheduleTime zone="Europe/London" value="2026-10-25T00:30:00.000Z" onChange={onChange} onValidity={onValidity}/>,div);
 expect(onChange).toHaveBeenLastCalledWith('2026-10-25T00:30:00.000Z');
 expect(onValidity).toHaveBeenLastCalledWith(true);
});
