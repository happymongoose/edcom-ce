import {ContactsAdd} from './ContactsAdd';
import axios from 'axios';
jest.mock('axios',()=>{const a=jest.fn();a.post=jest.fn();a.get=jest.fn();return a;});
jest.mock('../utils/tracking',()=>({sendGA4Event:jest.fn()}));
function instance(){
 const x=new ContactsAdd({id:'new',save:jest.fn().mockReturnValue(Promise.resolve({data:{id:'created-once'}})),data:{}});
 x.state={...x.state,type:'manual',indmap:[0],propmap:{0:'Email'}};x.dataToCSV=()=> 'Email\nowned@fixture.invalid';
 x.validateUpload=()=>true;x.setState=(patch)=>{x.state={...x.state,...patch};};return x;
}
beforeEach(()=>{axios.mockReturnValue(Promise.resolve({data:{key:'owned-upload'}}));axios.post.mockReturnValue(Promise.resolve({}));axios.get.mockReturnValue(Promise.resolve({data:{processing:'Importing',processing_error:''}}));});
it('does not equate upload success with imported contacts or change consent',async()=>{
 const x=instance();await x.handleSubmit2({preventDefault:jest.fn()});
 expect(axios.post).toHaveBeenCalledWith('/api/lists/created-once/import',{key:'owned-upload',colmap:['Email'],headers:true,override:false});
 expect(x.state.importAccepted).toBe(true);expect(x.state.importProcessing).toBe(true);expect(x.state.isUploading).toBe(false);
});
it('retains mapping and reuses a created list after a failed import request',async()=>{
 const x=instance();axios.post.mockReturnValueOnce(Promise.reject(new Error('offline')));
 await x.handleSubmit2({preventDefault:jest.fn()});expect(x.state.importError).toContain('mapping');expect(x.state.isUploading).toBe(false);
 await x.handleSubmit2({preventDefault:jest.fn()});expect(x.props.save).toHaveBeenCalledTimes(1);expect(x.state.importAccepted).toBe(true);
});
it('blocks duplicate in-flight imports and reports a durable processing error',async()=>{
 const x=instance();let done;axios.mockReturnValue(new Promise(resolve=>{done=resolve;}));
 const first=x.handleSubmit2({preventDefault:jest.fn()});await x.handleSubmit2({preventDefault:jest.fn()});
 done({data:{key:'owned-upload'}});axios.get.mockReturnValue(Promise.resolve({data:{processing_error:'Rejected'}}));await first;
 expect(x.state.importAccepted).not.toBe(true);expect(x.state.importError).toContain('could not be confirmed');
});
