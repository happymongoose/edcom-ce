import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import {FormControl,MenuItem} from 'react-bootstrap';
import AlphabeticalSelect from './AlphabeticalSelect';
import AlphabeticalDropdownButton from './AlphabeticalDropdownButton';
import {alphabeticalOptionChildren} from '../utils/alphabeticalChildren';
let root;
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();});
it('sorts visible labels while preserving the selected value and change event through Bootstrap',()=>{
 const onChange=jest.fn();
 ReactDOM.render(<FormControl componentClass={AlphabeticalSelect} value="z" onChange={event=>onChange(event.target.value)}><option value="">Choose</option><option value="z">Zebra</option><option value="a">alpha</option></FormControl>,root);
 const select=root.querySelector('select');expect(Array.from(select.options).map(x=>x.text)).toEqual(['Choose','alpha','Zebra']);expect(select.value).toBe('z');expect(onChange).not.toHaveBeenCalled();
 select.value='a';TestUtils.Simulate.change(select);expect(onChange).toHaveBeenCalledWith('a');
});
it('sorts labelled groups and each group without crossing the group boundary',()=>{
 ReactDOM.render(<AlphabeticalSelect defaultValue="d"><option value="">All choices</option><optgroup label="Z group"><option value="d">Delta</option><option value="b">beta</option></optgroup><optgroup label="A group"><option value="c">Charlie</option><option value="a">alpha</option></optgroup></AlphabeticalSelect>,root);
 expect(Array.from(root.querySelectorAll('optgroup')).map(x=>x.label)).toEqual(['A group','Z group']);expect(Array.from(root.querySelector('select').options).map(x=>x.text)).toEqual(['All choices','alpha','Charlie','beta','Delta']);expect(root.querySelector('select').value).toBe('d');
});
it('allows semantic ordering and keeps the caller array unchanged',()=>{
 const choices=Object.freeze([<option key="z" value="z">Zebra</option>,<option key="a" value="a">alpha</option>]);
 alphabeticalOptionChildren(choices);expect(choices[0].props.value).toBe('z');
 ReactDOM.render(<AlphabeticalSelect alphabetical={false} defaultValue="z">{choices}</AlphabeticalSelect>,root);expect(Array.from(root.querySelector('select').options).map(x=>x.value)).toEqual(['z','a']);
});
it('alphabetises icon labels and keeps destructive actions after the existing separator',()=>{
 ReactDOM.render(<AlphabeticalDropdownButton id="owned-menu" title="Actions"><MenuItem>Zebra</MenuItem><MenuItem><span aria-hidden="true" className="fa fa-plus"/>{' '}alpha</MenuItem><MenuItem divider/><MenuItem>Delete</MenuItem></AlphabeticalDropdownButton>,root);
 expect(Array.from(root.querySelectorAll('.dropdown-menu li')).map(x=>x.textContent.trim())).toEqual(['alpha','Zebra','','Delete']);
});
