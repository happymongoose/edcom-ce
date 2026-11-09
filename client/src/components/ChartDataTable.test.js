import React from 'react';
import ReactDOM from 'react-dom';
import ChartDataTable from './ChartDataTable';
let div;
beforeEach(()=>{div=document.createElement('div');document.body.appendChild(div);});
afterEach(()=>{ReactDOM.unmountComponentAtNode(div);document.body.removeChild(div);});
it('provides a labelled table with exact counts and distinguishes unknown from zero',()=>{
 ReactDOM.render(<ChartDataTable data={[{day:'9 Nov',Delivered:12,Opens:0,Errors:null}]} labelKey="day" series={['Delivered','Opens','Errors']}/>,div);
 div.querySelector('button').click();
 expect(div.querySelector('caption').textContent).toContain('counts per interval');
 expect(div.querySelector('thead').textContent).toContain('Accepted by receiving server');
 expect(Array.from(div.querySelectorAll('td')).map(td=>td.textContent)).toEqual(['12','0','Not available']);
});
it('bounds rendered rows and pages through large datasets',()=>{
 ReactDOM.render(<ChartDataTable data={Array.from({length:123},(_,index)=>({day:index,Opens:index}))} labelKey="day" series={['Opens']}/>,div);
 div.querySelector('button').click();
 expect(div.querySelectorAll('tbody tr').length).toBe(50);
 Array.from(div.querySelectorAll('button')).find(button=>button.textContent==='Next data page').click();
 expect(div.querySelector('tbody th').textContent).toBe('50');
});
