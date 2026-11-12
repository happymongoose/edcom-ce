import React from 'react';
import ReactDOM from 'react-dom';
import {MenuItem} from 'react-bootstrap';
import {SelectLabel} from './FormControls';
import ConfirmDropdown from './ConfirmDropdown';
let root;
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();});
it('orders shared selects by label and preserves explicitly ordered workflow choices',()=>{
 const options=[{id:'z',name:'Zulu'},{id:'a',name:'alpha'}];
 ReactDOM.render(<SelectLabel id="choice" obj={{choice:'z'}} options={options} onChange={()=>{}} emptyVal="Choose"/>,root);
 expect(Array.from(root.querySelectorAll('option')).map(o=>o.textContent)).toEqual(['Choose','alpha','Zulu']);
 expect(root.querySelector('select').value).toBe('z');
 ReactDOM.render(<SelectLabel id="choice" obj={{choice:'z'}} options={options} onChange={()=>{}} alphabetical={false}/>,root);
 expect(Array.from(root.querySelectorAll('option')).map(o=>o.textContent)).toEqual(['Zulu','alpha']);
});
it('sorts actions within groups and separates the destructive confirmation action',()=>{
 ReactDOM.render(<ConfirmDropdown id="actions" text="Actions" menu="Delete"><MenuItem>Zulu</MenuItem><MenuItem>alpha</MenuItem><MenuItem divider/><MenuItem>Rename</MenuItem><MenuItem>Open</MenuItem></ConfirmDropdown>,root);
 expect(Array.from(root.querySelectorAll('[role="menuitem"]')).map(el=>el.textContent)).toEqual(['alpha','Zulu','Open','Rename','Delete']);
 expect(root.querySelectorAll('.divider')).toHaveLength(2);
});
