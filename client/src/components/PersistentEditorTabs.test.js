import React,{Component} from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import PersistentEditorTabs from './PersistentEditorTabs';

describe('persistent editor tabs',()=>{
  let div,tabs,mounts,unmounts;
  class Editor extends Component {
    componentDidMount(){mounts++;}
    componentWillUnmount(){unmounts++;}
    render(){return <textarea aria-label="Draft" defaultValue="Original draft"/>;}
  }
  const render=identity=>{tabs=ReactDOM.render(<PersistentEditorTabs id="owned-editor" identity={identity}
    initialTab="content" tabs={[{key:'details',label:'Email details'},{key:'content',label:'Email content'}]}>
    <input aria-label="Subject" required/><Editor/>
  </PersistentEditorTabs>,div);};
  const tab=key=>div.querySelector('#owned-editor-tab-'+key);
  beforeEach(()=>{div=document.createElement('div');document.body.appendChild(div);mounts=0;unmounts=0;render('owned');});
  afterEach(()=>{ReactDOM.unmountComponentAtNode(div);div.remove();});
  it('retains the same mounted editor and unsaved content across repeated switches',()=>{
    const editor=div.querySelector('textarea');editor.value='Edited in two places';
    for(let i=0;i<4;i++){TestUtils.Simulate.click(tab('details'));TestUtils.Simulate.click(tab('content'));}
    expect(div.querySelector('textarea')).toBe(editor);
    expect(editor.value).toBe('Edited in two places');
    expect(mounts).toBe(1);expect(unmounts).toBe(0);
    expect(div.querySelector('#owned-editor-panel-content').hidden).toBe(false);
    expect(div.querySelector('#owned-editor-panel-details').hidden).toBe(true);
  });
  it('reveals an invalid hidden field before focusing and reporting validity',()=>{
    const subject=div.querySelector('input');subject.reportValidity=jest.fn();
    TestUtils.Simulate.invalid(subject);
    expect(div.querySelector('#owned-editor-panel-details').hidden).toBe(false);
    expect(document.activeElement).toBe(subject);
    expect(subject.reportValidity).toHaveBeenCalledTimes(1);
  });
  it('supports keyboard selection and linked tab/panel labels',()=>{
    expect(tab('content').getAttribute('aria-controls')).toBe('owned-editor-panel-content');
    TestUtils.Simulate.keyDown(tab('content'),{key:'Home'});
    expect(tabs.state.active).toBe('details');
    expect(document.activeElement).toBe(tab('details'));
    TestUtils.Simulate.keyDown(tab('details'),{key:'End'});
    expect(tabs.state.active).toBe('content');
    expect(div.querySelector('#owned-editor-panel-content').getAttribute('aria-labelledby')).toBe('owned-editor-tab-content');
  });
  it('resets the selected section when the document or account identity changes',()=>{
    TestUtils.Simulate.click(tab('details'));
    render('other-document');
    expect(tabs.state.active).toBe('content');
  });

it('uses the owning form validation for direct save controls',()=>{
  const form=document.createElement('form');div.parentNode.insertBefore(form,div);form.appendChild(div);
  form.reportValidity=jest.fn(()=>false);
  expect(tabs.validate()).toBe(false);
  expect(form.reportValidity).toHaveBeenCalledTimes(1);
  form.reportValidity.mockReturnValue(true);
  expect(tabs.validate()).toBe(true);
  form.parentNode.insertBefore(div,form);form.remove();
});
});

it('shows separate studio panels while preserving unsaved content, validation and keyboard access',()=>{
 const root=document.createElement('div');document.body.appendChild(root);
 const tabs=ReactDOM.render(<PersistentEditorTabs studio id="studio" initialTab="content"
  tabs={[{key:'details',label:'Email details'},{key:'content',label:'Email content'}]} preview={<p>Preview</p>}>
  <input aria-label="Subject" required/><textarea defaultValue="Draft"/>
 </PersistentEditorTabs>,root);
 try{
  const text=root.querySelector('textarea'),details=root.querySelector('#studio-panel-details'),content=root.querySelector('#studio-panel-content');
  text.value='Unsaved work';
  expect(details.hidden).toBe(true);expect(content.hidden).toBe(false);
  TestUtils.Simulate.click(root.querySelector('#studio-tab-details'));
  expect(details.hidden).toBe(false);expect(content.hidden).toBe(true);
  expect(root.querySelector('#studio-tab-details').getAttribute('aria-selected')).toBe('true');
  TestUtils.Simulate.keyDown(root.querySelector('#studio-tab-details'),{key:'Home'});
  expect(tabs.state.active).toBe('content');expect(root.querySelector('textarea')).toBe(text);expect(text.value).toBe('Unsaved work');
  const subject=root.querySelector('input');subject.reportValidity=jest.fn();TestUtils.Simulate.invalid(subject);
  expect(details.hidden).toBe(false);expect(document.activeElement).toBe(subject);
 }finally{ReactDOM.unmountComponentAtNode(root);root.remove();}
});
