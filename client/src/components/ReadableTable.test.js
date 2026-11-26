import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import ReadableTable,{TableSortHeader} from './ReadableTable';

let container;
beforeEach(()=>{container=document.createElement('div');document.body.appendChild(container);});
afterEach(()=>{ReactDOM.unmountComponentAtNode(container);container.remove();});

it('provides separate labelled direction controls and identifies the active order',()=>{
  const onSort=jest.fn();
  ReactDOM.render(<TableSortHeader label="Added" column="!!added" sort={{id:'!!added',desc:false}} onSort={onSort}/>,container);
  const ascending=container.querySelector('[aria-label="Sort by Added ascending"]');
  const descending=container.querySelector('[aria-label="Sort by Added descending"]');
  expect(ascending.getAttribute('aria-pressed')).toBe('true');
  expect(descending.getAttribute('aria-pressed')).toBe('false');
  expect(descending.type).toBe('button');
  TestUtils.Simulate.click(descending);
  expect(onSort).toHaveBeenCalledWith({id:'!!added',desc:true});
});

it('keeps readable column widths, a keyboard-focusable data scroller and pagination outside it',()=>{
  const table=ReactDOM.render(<ReadableTable label="Customers; scroll horizontally for more columns"
    data={[{name:'A long readable customer name',total:12}]}
    columns={[{Header:'Name',accessor:'name',width:340},{Header:'Total',accessor:'total'}]}
    defaultPageSize={10} minRows={0}/>,container);
  const scroller=container.querySelector('.rt-table');
  expect(scroller.getAttribute('tabindex')).toBe('0');
  expect(scroller.getAttribute('aria-label')).toContain('Customers');
  expect(container.querySelector('.rt-thead').style.minWidth).toBe('520px');
  expect(scroller.contains(container.querySelector('.pagination-bottom'))).toBe(false);
  Object.defineProperty(scroller,'clientWidth',{value:400,configurable:true});
  Object.defineProperty(scroller,'scrollWidth',{value:520,configurable:true});
  table.measure();
  expect(container.textContent).toContain('Scroll horizontally for more columns.');
  Object.defineProperty(scroller,'clientWidth',{value:600,configurable:true});
  table.measure();
  expect(container.textContent).not.toContain('Scroll horizontally for more columns.');
});
