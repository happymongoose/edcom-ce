import React from 'react';
import ReactDOM from 'react-dom';
import {htmlSession,frameRuntime} from './summernoteFrame';
import Editor, {editorDocument} from './TemplateWYSIWYGEditor';

beforeAll(()=>{
  if(!window.crypto || !window.crypto.getRandomValues) Object.defineProperty(window,'crypto',{value:{getRandomValues:bytes=>{bytes.fill(7);return bytes;}},configurable:true});
});
const identity=html=>html;
it('keeps existing HTML byte-for-byte when opening without an edit',()=>{
  const original='<!DOCTYPE html>\n<html><head><style>.x{color:red}</style></head><body class="mail"><p class="x">Before</p><p><br></p><p>After</p></body></html>';
  const session=htmlSession(original,identity);
  expect(session.current()).toBe(original);
  expect(session.changed(session.body)).toBe(null);
  expect(session.current()).toBe(original);
});
it('adds two paragraphs without adding empty elements over repeated reopen cycles',()=>{
  let html='<!DOCTYPE html><html><head><style>@media(max-width:600px){td{display:block}}</style></head><body><table role="presentation"><tbody><tr><td><p>Opening</p><p><br></p><p>Closing</p><a href="{{!!unsublink}}">Unsubscribe</a></td></tr></tbody></table></body></html>';
  const before=new DOMParser().parseFromString(html,'text/html');
  const countEmpty=doc=>Array.from(doc.querySelectorAll('p')).filter(p=>!p.textContent && (!p.innerHTML || p.innerHTML==='<br>')).length;
  for(let cycle=0;cycle<5;cycle++){
    const session=htmlSession(html,identity);
    const body=new DOMParser().parseFromString(session.body,'text/html');
    const td=body.querySelector('td');
    const a=document.createElement('p');a.textContent='First addition '+cycle;td.insertBefore(a,td.children[1]);
    const b=document.createElement('p');b.textContent='Second addition '+cycle;td.insertBefore(b,td.querySelector('a'));
    html=session.changed(body.body.innerHTML);
    const result=new DOMParser().parseFromString(html,'text/html');
    expect(countEmpty(result)).toBe(countEmpty(before));
    expect(result.querySelectorAll('p').length).toBe(3+2*(cycle+1));
    expect(result.querySelector('style').textContent).toBe(before.querySelector('style').textContent);
    expect(result.querySelector('a').getAttribute('href')).toBe('{{!!unsublink}}');
  }
});
it('does not save the vendor empty-document caret as user content',()=>{
  const session=htmlSession('',identity);
  expect(session.changed('<p><br></p>')).toBe(null);
  expect(session.current()).toBe('');
  expect(session.changed('<p>Written</p>')).toBe('<p>Written</p>');
});
it('preserves deliberate blank spacing and body attributes on real edits',()=>{
  const session=htmlSession('<html><body bgcolor="#eee"><p>A</p><p><br></p><p>B</p></body></html>',identity);
  const result=session.changed('<p>A changed</p><p><br></p><p>B</p>');
  const doc=new DOMParser().parseFromString(result,'text/html');
  expect(doc.body.getAttribute('bgcolor')).toBe('#eee');
  expect(doc.querySelectorAll('p').length).toBe(3);
  expect(doc.querySelectorAll('p')[1].innerHTML).toBe('<br>');
});
it('keeps credentials and saved template content out of the executable frame document',()=>{
  const html=editorDocument('https://owned.example','0123456789abcdef');
  expect(html).toContain("script-src 'nonce-0123456789abcdef'");
  expect(html).toContain("connect-src 'none'");
  expect(html).toContain("form-action 'none'");
  expect(html).not.toContain('allow-same-origin');
  expect(html).not.toContain('X-Auth-Cookie');
  expect(html).toContain('purify.');
});
function mount(readOnly=false){
  const root=document.createElement('div'),update=jest.fn();
  document.body.appendChild(root);
  const instance=ReactDOM.render(<Editor fields={['Email','Name']} readOnly={readOnly} data={{rawText:'<p>Initial</p>'}} update={update} />,root);
  const frame=root.querySelector('iframe');
  frame.contentWindow.postMessage=jest.fn();
  return {root,update,instance,frame};
}
it('accepts edits only from its opaque frame and keeps the existing persistence contract',()=>{
  const {root,update,instance,frame}=mount();
  const send=(type,value,source=frame.contentWindow,origin='null')=>instance.receive({source,origin,data:{channel:'edcom-summernote-v1',type,value,revision:instance.revision}});
  expect(frame.getAttribute('sandbox')).toBe('allow-scripts');
  send('ready',null);
  expect(frame.contentWindow.postMessage.mock.calls[0][0].value.html).toBe('<p>Initial</p>');
  send('change','<p>Forged</p>',window);
  send('change','<p>Wrong origin</p>',frame.contentWindow,'https://owned.example');
  expect(update).not.toHaveBeenCalled();
  send('change','<p>Saved edit</p>');
  expect(update).toHaveBeenCalledWith({rawText:{$set:'<p>Saved edit</p>'}});
  ReactDOM.unmountComponentAtNode(root);root.remove();
});
it('rejects edits and uploads in read-only review',()=>{
  const {root,update,instance,frame}=mount(true);
  instance.upload=jest.fn();
  for(const [type,value] of [['ready',null],['change','<p>Changed</p>'],['upload',{id:'1',file:new Blob(['x'])}]])
    instance.receive({source:frame.contentWindow,origin:'null',data:{channel:'edcom-summernote-v1',type,value,revision:instance.revision}});
  expect(update).not.toHaveBeenCalled();expect(instance.upload).not.toHaveBeenCalled();
  ReactDOM.unmountComponentAtNode(root);root.remove();
});

it('preserves public/system doctypes and rejects stale-document edits',()=>{
  const original='<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd"><html><body><p>A</p></body></html>';
  const session=htmlSession(original,identity);
  const changed=session.changed('<p>B</p>');
  expect(changed).toContain('-//W3C//DTD XHTML 1.0 Transitional//EN');
  expect(changed).toContain('http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd');
  const {root,update,instance,frame}=mount();
  instance.receive({source:frame.contentWindow,origin:'null',data:{channel:'edcom-summernote-v1',type:'ready'}});
  instance.receive({source:frame.contentWindow,origin:'null',data:{channel:'edcom-summernote-v1',type:'change',value:'stale',revision:instance.revision-1}});
  expect(update).not.toHaveBeenCalled();
  ReactDOM.unmountComponentAtNode(root);root.remove();
});
it('does not reset content/caret during parent dirty-state renders or intermediate acknowledgements',()=>{
  const {root,update,instance,frame}=mount();
  const receive=html=>instance.receive({source:frame.contentWindow,origin:'null',data:{channel:'edcom-summernote-v1',type:'change',value:html,revision:instance.revision}});
  instance.receive({source:frame.contentWindow,origin:'null',data:{channel:'edcom-summernote-v1',type:'ready'}});
  const revision=instance.revision;
  const render=html=>ReactDOM.render(<Editor fields={['Email','Name']} data={{rawText:html}} update={update}/>,root);
  receive('<p>First key</p>');
  render('<p>Initial</p>');
  expect(instance.revision).toBe(revision);
  receive('<p>Second key</p>');
  render('<p>First key</p>');
  expect(instance.revision).toBe(revision);
  render('<p>Second key</p>');
  expect(instance.revision).toBe(revision);
  expect(frame.contentWindow.postMessage.mock.calls.length).toBe(1);
  render('<p>External replacement</p>');
  expect(instance.revision).toBe(revision+1);
  ReactDOM.unmountComponentAtNode(root);root.remove();
});

it('publishes the exact editor dependencies used by the runtime to the release manifest',()=>{
  const assets=require('./summernoteAssets.json');
  const runtime=require('../../public/editor-runtime.json');
  Object.keys(assets).forEach(key=>expect(runtime[key]).toBe('/static/editor/'+assets[key]));
});

it('restores original bytes on undo, including an empty original and a vendor-normalized baseline',()=>{
  const original='<!doctype html><html><body><p>Original</p></body></html>';
  const session=htmlSession(original,identity);
  session.acceptBaseline('<p>Original</p><p><br></p>');
  expect(session.changed('<p>Edited</p>')).toContain('Edited');
  expect(session.changed('<p>Original</p><p><br></p>')).toBe(original);
  const empty=htmlSession('',identity);
  empty.acceptBaseline('<p><br></p>');
  expect(empty.changed('<p>Written</p>')).toBe('<p>Written</p>');
  expect(empty.changed('<p><br></p>')).toBe('');
  expect(empty.current()).toBe('');
});
it('waits for a matching frame snapshot and committed parent state before allowing save',async()=>{
  const {root,update,instance,frame}=mount();
  instance.receive({source:frame.contentWindow,origin:'null',data:{channel:'edcom-summernote-v1',type:'ready'}});
  let resolved=false;
  const saved=instance.flush().then(()=>{resolved=true;});
  const message=frame.contentWindow.postMessage.mock.calls.slice(-1)[0][0];
  const deliver=(id,revision=instance.revision)=>instance.receive({source:frame.contentWindow,origin:'null',data:{channel:'edcom-summernote-v1',type:'flushed',revision,value:{id,html:'<p>Final keystroke</p>'}}});
  deliver('unrequested');deliver(message.value.id,instance.revision-1);
  expect(update).not.toHaveBeenCalled();
  deliver(message.value.id);
  expect(resolved).toBe(false);
  expect(update.mock.calls[0][0]).toEqual({rawText:{$set:'<p>Final keystroke</p>'}});
  update.mock.calls[0][1]();
  await saved;expect(resolved).toBe(true);
  ReactDOM.unmountComponentAtNode(root);root.remove();
});
it('blocks save while loading/uploading and rejects a timed-out snapshot',async()=>{
  jest.useFakeTimers();
  const {root,instance,frame}=mount();
  await expect(instance.flush()).rejects.toMatchObject({message:'Editor not ready'});
  instance.receive({source:frame.contentWindow,origin:'null',data:{channel:'edcom-summernote-v1',type:'ready'}});
  instance.uploads=[{abort:jest.fn()}];
  await expect(instance.flush()).rejects.toMatchObject({message:'Image upload pending'});
  instance.uploads=[];
  const saved=instance.flush();const rejected=expect(saved).rejects.toMatchObject({message:'Editor snapshot timeout'});
  jest.runTimersToTime(5000);await rejected;
  expect(root.textContent).toContain('has not been saved');
  ReactDOM.unmountComponentAtNode(root);root.remove();jest.useRealTimers();
});
it('cancels pending snapshots when the document is replaced',async()=>{
  const {root,instance,frame,update}=mount();
  instance.receive({source:frame.contentWindow,origin:'null',data:{channel:'edcom-summernote-v1',type:'ready'}});
  const saved=instance.flush();const rejected=expect(saved).rejects.toMatchObject({message:'The editor changed before saving.'});
  ReactDOM.render(<Editor fields={['Email','Name']} data={{id:'other',rawText:'<p>Other</p>'}} update={update}/>,root);
  await rejected;
  expect(Object.keys(instance.flushRequests)).toHaveLength(0);
  ReactDOM.unmountComponentAtNode(root);root.remove();
});

it('uploads copied image bytes through the fixed authenticated parent endpoint',()=>{
  const {root,instance}=mount();
  const OriginalXHR=window.XMLHttpRequest;
  const xhr={open:jest.fn(),setRequestHeader:jest.fn(),send:jest.fn(),abort:jest.fn()};
  window.XMLHttpRequest=jest.fn(()=>xhr);
  try{
    instance.upload({id:'1',bytes:new Uint8Array([1,2,3]).buffer,name:'fixture.png',url:'https://untrusted.invalid/upload'});
    expect(xhr.open).toHaveBeenCalledWith('POST','/api/imageupload');
    expect(xhr.send.mock.calls[0][0] instanceof FormData).toBe(true);
    expect(instance.uploads.length).toBe(1);
    xhr.onloadend();expect(instance.uploads.length).toBe(0);
    instance.upload({id:'2',file:new Blob(['not an allowed protocol message'])});
    expect(window.XMLHttpRequest.mock.calls.length).toBe(1);
  }finally{
    window.XMLHttpRequest=OriginalXHR;
    ReactDOM.unmountComponentAtNode(root);root.remove();
  }
});

it('never inserts an asynchronously loaded image into a replacement document',()=>{
  const OriginalReader=window.FileReader;window.FileReader=function(){this.readAsArrayBuffer=()=>{};};
  const savedBody=document.body.innerHTML,originalJQuery=window.jQuery,originalPurify=window.DOMPurify,OriginalImage=window.Image;
  const images=[],inserted=[],messages=[];let receive,code='',options;
  document.body.innerHTML='<select id="personalize"></select><select id="unsubscribe"></select><div id="editor"></div><div id="status"></div>';
  const context={modules:{codeview:{isActivated:()=>false,sync:()=>{},deactivate:()=>{}}},layoutInfo:{codable:{val:()=>''}}};
  const widget={data:()=>context,summernote:(command,value)=>{
    if(typeof command==='object'){options=command;return widget;}
    if(command==='code'){if(value!==undefined){code=value;return widget;}return code;}
    if(command==='insertNode')inserted.push(value);
    return widget;
  }};
  const listen=jest.spyOn(window,'addEventListener').mockImplementation((type,fn)=>{if(type==='message')receive=fn;});
  const post=jest.spyOn(window,'postMessage').mockImplementation(value=>messages.push(value));
  const events=jest.spyOn(document,'addEventListener').mockImplementation(()=>{});
  window.jQuery=()=>widget;window.DOMPurify={sanitize:value=>value};
  window.Image=function(){this.style={};images.push(this);};
  const send=(type,value)=>receive({source:window.parent,data:{channel:'edcom-summernote-v1',type,value}});
  try{
    frameRuntime(htmlSession);
    send('initialize',{revision:1,html:'<p>Customer A</p>',fields:[],readOnly:false});
    options.callbacks.onImageUpload([{size:1,name:'owned.png',type:'image/png'}]);
    // The reader is not needed for this race: the pending image already has its ID.
    send('uploadResult',{id:'1',url:'https://owned.example/a.png'});
    expect(images.length).toBe(1);
    send('initialize',{revision:2,html:'<p>Customer B</p>',fields:[],readOnly:false});
    images[0].onload();
    expect(inserted).toHaveLength(0);
    send('flush',{id:'snapshot'});
    expect(messages.slice(-1)[0].value.html).toBe('<p>Customer B</p>');
  }finally{
    listen.mockRestore();post.mockRestore();events.mockRestore();
    window.FileReader=OriginalReader;window.jQuery=originalJQuery;window.DOMPurify=originalPurify;window.Image=OriginalImage;document.body.innerHTML=savedBody;
  }
});

it('bounds the editor viewport and keeps toolbar rules outside saved email markup',()=>{
 const html=editorDocument('https://owned.example','fixture');
 expect(html).toContain('.note-toolbar{position:sticky');
 expect(html).toContain('.note-editor.note-frame .note-editing-area{flex:1;min-height:0;overflow:auto}');
 const {root}=mount();
 expect(root.querySelector('iframe').style.minHeight).toBe('300px');
 ReactDOM.unmountComponentAtNode(root);root.remove();
});

it('loads read-only review content even when the review page has no personalization fields',()=>{
 const root=document.createElement('div');document.body.appendChild(root);
 const editor=ReactDOM.render(<Editor readOnly data={{rawText:'<p>Existing review email</p>'}} update={jest.fn()}/>,root);
 const frame=root.querySelector('iframe');frame.contentWindow.postMessage=jest.fn();
 editor.receive({source:frame.contentWindow,origin:'null',data:{channel:'edcom-summernote-v1',type:'ready'}});
 expect(editor.initialized).toBe(true);
 expect(frame.contentWindow.postMessage.mock.calls[0][0].value.html).toBe('<p>Existing review email</p>');
 expect(frame.contentWindow.postMessage.mock.calls[0][0].value.readOnly).toBe(true);
 ReactDOM.unmountComponentAtNode(root);root.remove();
});
