import React, {Component} from 'react';
import ReactDOM from 'react-dom';
import withLoadSave from './LoadSave';
let div,instance,seen,patch;
const settle=async()=>{for(let n=0;n<12;n++)await Promise.resolve();};
function render(sent=false){
 class Page extends Component{render(){seen=this.props;return <span>{this.props.saveStatus}</span>;}}
 const data={name:'Original',...(sent?{sent_at:'2026-11-09T10:00:00Z'}:{})};
 Object.defineProperty(data,'_editRevision',{value:'"one"'});
 patch=jest.fn().mockImplementation(()=>Promise.resolve({headers:{etag:'"two"'}}));
 const Wrapped=withLoadSave({extend:Page,initial:{},get:()=>Promise.resolve(data),patch,autosave:true});
 instance=ReactDOM.render(<Wrapped workspacePreview location={{search:'?id=owned'}} history={{location:{search:'?id=owned'}}} match={{params:{}}}/>,div);
}
beforeEach(()=>{jest.useFakeTimers();div=document.createElement('div');});
afterEach(()=>{ReactDOM.unmountComponentAtNode(div);jest.clearAllTimers();jest.useRealTimers();});
it('debounces edits into one conditional draft save and acknowledges only after the server',async()=>{
 render();await settle();seen.update({name:{$set:'First'}});seen.update({name:{$set:'Latest'}});
 expect(patch).not.toHaveBeenCalled();expect(div.textContent).toBe('Unsaved changes');
 jest.runTimersToTime(1800);await settle();
 expect(patch).toHaveBeenCalledTimes(1);
 expect(patch.mock.calls[0][0]).toEqual({id:'owned',data:{name:'Latest'},revision:'"one"',workspacePreview:true});
 expect(div.textContent).toBe('All changes saved');
});
it('flushes the active editor before taking the snapshot',async()=>{
 render();await settle();
 seen.setSavePreparation(()=>{seen.update({name:{$set:'Flushed editor content'}});return Promise.resolve();});
 seen.update({name:{$set:'Typing'}});jest.runTimersToTime(1800);await settle();
 expect(patch.mock.calls[0][0].data.name).toBe('Flushed editor content');
});
it('never autosaves a sent message or continues after closing an editor',async()=>{
 render(true);await settle();seen.update({name:{$set:'Blocked'}});jest.runTimersToTime(5000);await settle();
 expect(patch).not.toHaveBeenCalled();ReactDOM.unmountComponentAtNode(div);
 render();await settle();seen.update({name:{$set:'Leaving'}});ReactDOM.unmountComponentAtNode(div);
 jest.runTimersToTime(5000);await settle();expect(patch).not.toHaveBeenCalled();
});
it('stops automatic retries after a conflict and retains the unsaved copy',async()=>{
 render();await settle();patch.mockImplementation(()=>Promise.reject({response:{status:412}}));
 seen.update({name:{$set:'Keep my copy'}});jest.runTimersToTime(1800);await settle();
 expect(div.textContent).toContain('not been saved');expect(seen.data.name).toBe('Keep my copy');
 jest.runTimersToTime(30000);await settle();expect(patch).toHaveBeenCalledTimes(1);
});
it('marks vendor-editor changes dirty and retains a persistent failure if export is not confirmed',async()=>{
 render();await settle();const prepare=jest.fn().mockReturnValue(Promise.reject(new Error('vendor unavailable')));
 seen.setSavePreparation(prepare);seen.markDirty();expect(div.textContent).toBe('Unsaved changes');
 jest.runTimersToTime(1800);await settle();expect(patch).not.toHaveBeenCalled();expect(seen.saveStatus).toBe('Save failed');
 jest.runTimersToTime(30000);await settle();expect(prepare).toHaveBeenCalledTimes(1);expect(seen.isDirty).toBe(true);
});
