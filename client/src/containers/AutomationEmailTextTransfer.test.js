import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import axios from 'axios';
import download from 'js-file-download';
import Transfer from './AutomationEmailTextTransfer';
jest.mock('axios',()=>({get:jest.fn(),post:jest.fn()}));jest.mock('js-file-download',()=>jest.fn());
const tick=()=>new Promise(r=>setTimeout(r,0));
const button=(node,text)=>Array.from(node.querySelectorAll('button')).find(b=>b.textContent.trim()===text);
let root,instance,reader,refresh;
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);refresh=jest.fn(()=>Promise.resolve());global.FileReader=jest.fn(()=>{reader={readAsText:jest.fn(),result:'<!-- edcom-email-text:1 -->'};return reader;});axios.get.mockImplementation(()=>Promise.resolve({data:{markdown:'document',filename:'owned.md'}}));axios.post.mockImplementation(()=>Promise.resolve({data:{copied:1,updated:0,unchanged:0,message:'Drafts saved'}}));});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();jest.resetAllMocks();});
function mount(props={}){instance=ReactDOM.render(<Transfer automationId="owned" onImported={refresh} {...props}/>,root);}
function choose(file={name:'owned.md',size:100}){TestUtils.Simulate.change(root.querySelector('input'),{target:{files:[file]}});if(reader)reader.onload();}
it('downloads editable text using a read-only API without importing',async()=>{mount();TestUtils.Simulate.click(button(root,'Export editable text'));await tick();expect(axios.get).toHaveBeenCalledWith('/api/automations/owned/email-text');expect(download).toHaveBeenCalledWith('document','owned.md','text/markdown;charset=utf-8');expect(axios.post).not.toHaveBeenCalled();});
it('choosing a file shows only an overwrite warning and requires an explicit import',async()=>{mount();choose();await tick();const modal=document.querySelector('.modal');expect(modal.textContent).toContain('Overwrite email drafts?');expect(modal.textContent).not.toContain('Before');expect(axios.post).not.toHaveBeenCalled();TestUtils.Simulate.click(button(modal,'Overwrite email drafts'));await tick();expect(axios.post).toHaveBeenCalledWith('/api/automations/owned/email-text',{markdown:'<!-- edcom-email-text:1 -->',confirm_overwrite:true});expect(refresh).toHaveBeenCalledTimes(1);expect(root.textContent).toContain('1 copied, 0 updated');});
it('cancel keeps all emails untouched',async()=>{mount();choose();TestUtils.Simulate.click(button(document.querySelector('.modal'),'Cancel'));await tick();expect(axios.post).not.toHaveBeenCalled();expect(instance.state.file).toBe(null);});
it('rejects oversized and empty files before any API call',async()=>{mount();choose({name:'large.md',size:8*1024*1024+1});expect(root.textContent).toContain('at most 8 MB');expect(global.FileReader).not.toHaveBeenCalled();choose();reader.result='';reader.onload();expect(root.textContent).toContain('file is empty');expect(axios.post).not.toHaveBeenCalled();});
it('retains the chosen file and error after server validation fails',async()=>{mount();axios.post.mockImplementation(()=>Promise.reject({response:{data:{title:'Email drafts changed since export'}}}));choose();TestUtils.Simulate.click(button(document.querySelector('.modal'),'Overwrite email drafts'));await tick();expect(document.querySelector('.modal').textContent).toContain('Email drafts changed since export');expect(refresh).not.toHaveBeenCalled();expect(instance.state.file.name).toBe('owned.md');});
it('reports confirmed import separately when refreshing the list fails',async()=>{refresh.mockImplementation(()=>Promise.reject(new Error('offline')));mount();choose();TestUtils.Simulate.click(button(document.querySelector('.modal'),'Overwrite email drafts'));await tick();expect(root.textContent).toContain('1 copied');expect(root.textContent).toContain('import succeeded');expect(axios.post).toHaveBeenCalledTimes(1);});
it('does not enable importing into an archived automation',()=>{mount({archived:true});expect(button(root,'Import edited text').disabled).toBe(true);});
