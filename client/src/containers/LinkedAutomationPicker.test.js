import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import LinkedAutomationPicker from './LinkedAutomationPicker';
jest.mock('react-select2-wrapper', () => props => <select role="combobox" id={props.id} value={props.value} disabled={props.disabled}
  onChange={event => props.onSelect({params:{data:{id:event.target.value}}})}>
  {props.data.map(item => <option key={item.id} value={item.id}>{item.text}</option>)}
</select>);
const options=[{id:'self',name:'Current automation'},{id:'a',name:'Earlier nurture'},{id:'b',name:'Another nurture'},{id:'old',name:'Archived automation',archived:true}];
let root;
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();});
function mount(value=[], extra={}) {
  let current=value;const change=jest.fn(ids=>{current=ids;render();});
  function render(){ReactDOM.render(<LinkedAutomationPicker id="links" currentId="self" automations={options} value={current} onChange={change} {...extra}/>,root);}
  render();return change;
}
it('shows saved selections and supports adding/removing without modifier keys or unintended changes',()=>{
 const change=mount(['a']);expect(change).not.toHaveBeenCalled();
 expect(Array.from(root.querySelectorAll('option')).map(x=>x.value)).toEqual(['','b']);
 expect(root.querySelector('[aria-label="Remove Earlier nurture"]')).not.toBe(null);
 TestUtils.Simulate.change(root.querySelector('select'),{target:{value:'b'}});
 expect(change.mock.calls[0][0]).toEqual(['a','b']);expect(root.querySelector('select').value).toBe('');
 TestUtils.Simulate.click(root.querySelector('[aria-label="Remove Earlier nurture"]'));
 expect(change.mock.calls[1][0]).toEqual(['b']);expect(root.querySelector('[aria-label="Remove Earlier nurture"]')).toBe(null);
});
it('preserves unavailable saved links until explicitly removed',()=>{
 const change=mount(['missing']);expect(change).not.toHaveBeenCalled();
 TestUtils.Simulate.change(root.querySelector('select'),{target:{value:'a'}});
 expect(change.mock.calls[0][0]).toEqual(['missing','a']);
 TestUtils.Simulate.click(root.querySelector('[aria-label="Remove Unavailable automation (missing)"]'));
 expect(change.mock.calls[1][0]).toEqual(['a']);
});
it('labels keyboard controls and respects disabled settings',()=>{
 const change=mount(['a'],{disabled:true});expect(root.querySelector('[role="combobox"]').getAttribute('aria-label')).toBe('Add a linked automation');
 expect(root.querySelector('[role="combobox"]').getAttribute('aria-describedby')).toBe('links-help');
 expect(root.querySelector('button').disabled).toBe(true);expect(root.querySelector('select').disabled).toBe(true);
 TestUtils.Simulate.change(root.querySelector('select'),{target:{value:'b'}});expect(change).not.toHaveBeenCalled();
});
