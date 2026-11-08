import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import Button from './ImageLibraryButton';

jest.mock('./ImageLibrary',()=>()=>require('react').createElement('span',{className:'owned-library'}));
let root,instance,onSelect,original,images;
beforeEach(()=>{
 root=document.createElement('div');document.body.appendChild(root);onSelect=jest.fn();images=[];
 original=window.Image;window.Image=function(){this.naturalWidth=240;this.naturalHeight=60;images.push(this);};
 instance=ReactDOM.render(<Button identity="owned-block" onSelect={onSelect}/>,root);
});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();window.Image=original;});
function open(){TestUtils.Simulate.click(root.querySelector('button'));}
it('opens the library first instead of a fresh file upload',()=>{
 open();expect(instance.state.open).toBe(true);expect(root.querySelector('.owned-library')).not.toBe(null);
 expect(root.querySelector('input[type=file]')).toBe(null);
});
it('applies the selected existing URL, real dimensions and per-email alternative text',()=>{
 open();instance.select({url:'https://owned.example/i/signature.png'},'Staff signature');
 expect(onSelect).not.toHaveBeenCalled();images[0].onload();
 expect(onSelect).toHaveBeenCalledWith({url:'https://owned.example/i/signature.png',alt:'Staff signature',width:240,height:60});
 expect(instance.state.open).toBe(false);
});
it('does not apply an image after cancellation or document replacement',()=>{
 open();instance.select({url:'https://owned.example/i/a.png'},'A');instance.close();images[0].onload();
 expect(onSelect).not.toHaveBeenCalled();
 open();instance.select({url:'https://owned.example/i/b.png'},'B');
 ReactDOM.render(<Button identity="other-block" onSelect={onSelect}/>,root);images[1].onload();
 expect(onSelect).not.toHaveBeenCalled();expect(instance.state.open).toBe(false);
});
it('does not apply late callbacks after unmount or a read-only transition',()=>{
 open();instance.select({url:'https://owned.example/i/a.png'},'A');
 ReactDOM.render(<Button identity="owned-block" disabled onSelect={onSelect}/>,root);images[0].onload();
 expect(onSelect).not.toHaveBeenCalled();expect(root.querySelector('button').disabled).toBe(true);
 ReactDOM.render(<Button identity="owned-block" onSelect={onSelect}/>,root);
 open();instance.select({url:'https://owned.example/i/b.png'},'B');ReactDOM.unmountComponentAtNode(root);images[1].onload();
 expect(onSelect).not.toHaveBeenCalled();
});
it('keeps the existing block unchanged on a failed image load and permits retry',()=>{
 open();instance.select({url:'https://owned.example/i/missing.png'},'Missing');images[0].onerror();
 expect(onSelect).not.toHaveBeenCalled();expect(instance.state.busy).toBe(false);
 expect(root.textContent).toContain('could not be loaded');
 open();instance.select({url:'https://owned.example/i/valid.png'},'Valid');images[1].onload();
 expect(onSelect.mock.calls.length).toBe(1);
});
