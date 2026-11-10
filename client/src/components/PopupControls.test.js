import React from 'react';
import ReactDOM from 'react-dom';
import {LinkPopup} from './PopupControls';

let root,popup,confirm;
beforeEach(()=>{
 root=document.createElement('div');document.body.appendChild(root);confirm=jest.fn();
 popup=ReactDOM.render(<LinkPopup actions nocolor onPopup={()=>({url:'https://example.invalid/',addTags:['saved'],removeTags:['pending']})} onConfirm={confirm}/>,root);
 popup.onClicked();
});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();});
it('opens saved rules and normalizes tags when confirming the same link',()=>{
 expect(document.querySelector('[aria-label="Tags to add on click"]').value).toBe('saved');
 popup.setState({addTags:' Saved, interested, saved ',removeTags:' Pending '});popup.confirmClicked(true);
 expect(confirm).toHaveBeenCalledWith('https://example.invalid/',undefined,undefined,{addTags:['saved','interested'],removeTags:['pending']});
 expect(popup.state.showModal).toBe(false);
});
it('keeps invalid or conflicting tag rules open without committing a link',()=>{
 for(const addTags of ['<script>',Array(21).fill('a').join(','),'x'.repeat(129),'pending']){
  popup.setState({addTags});popup.confirmClicked(true);expect(confirm).not.toHaveBeenCalled();expect(popup.state.showModal).toBe(true);expect(popup.state.error).toBeTruthy();
 }
});
it('does not commit on cancel or allow actions on unsubscribe links',()=>{
 popup.setState({type:'unsub'});popup.confirmClicked(true);expect(confirm).not.toHaveBeenCalled();
 popup.confirmClicked(false);expect(confirm).not.toHaveBeenCalled();expect(popup.state.showModal).toBe(false);
});
it('preserves callers that do not enable click actions',()=>{
 ReactDOM.render(<LinkPopup nocolor onPopup={()=>({url:'https://example.invalid/'})} onConfirm={confirm}/>,root);
 popup.onClicked();popup.confirmClicked(true);
 expect(confirm).toHaveBeenCalledWith('https://example.invalid/',undefined,undefined,undefined);
});
