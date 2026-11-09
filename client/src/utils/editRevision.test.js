import axios from 'axios';
import {getDraft,patchDraft} from './editRevision';
jest.mock('axios',()=>({get:jest.fn(),patch:jest.fn()}));
it('keeps concurrency metadata outside serialized customer email content',async()=>{
 axios.get.mockReturnValue(Promise.resolve({data:{subject:'Owned draft'},headers:{etag:'"owned-revision"'}}));
 const data=await getDraft('/api/broadcasts/owned');
 expect(data._editRevision).toBe('"owned-revision"');
 expect(JSON.stringify(data)).toBe('{"subject":"Owned draft"}');
 patchDraft('/api/broadcasts/owned',data,data._editRevision);
 expect(axios.patch).toHaveBeenCalledWith('/api/broadcasts/owned',data,{headers:{'If-Match':'"owned-revision"'}});
});
it('retains the original two-argument caller contract when no revision is available',()=>{
 patchDraft('/api/broadcasts/legacy',{subject:'Legacy'});
 expect(axios.patch).toHaveBeenCalledWith('/api/broadcasts/legacy',{subject:'Legacy'});
});
