import {BroadcastReview} from './BroadcastReview';
import update from 'immutability-helper';
import axios from 'axios';
jest.mock('axios',()=>({get:jest.fn(),post:jest.fn()}));
jest.mock('../utils/tracking',()=>({sendGA4Event:jest.fn()}));
jest.mock('../components/TemplateEditor',()=>({ReadOnlyTemplateEditor:()=>null}));
jest.mock('../components/TemplateRawEditor',()=>()=>null);
jest.mock('../components/TemplateWYSIWYGEditor',()=>()=>null);
jest.mock('../components/TemplateBeefreeEditor',()=>()=>null);
jest.mock('../components/StudioPreview',()=>()=>null);
jest.mock('../components/MenuNavbar',()=>()=>null);
const audience={complete:true,count:8,remaining:5,suppressed:2,unavailable:1};
function instance(when='now'){
 const props={id:'owned',workspacePreview:true,history:{push:jest.fn()},data:{name:'Owned',subject:'Owned subject',fromname:'Sender',returnpath:'sender@example.invalid',lists:['owned-list'],segments:[],tags:[],when,scheduled_for:new Date(Date.now()+86400000).toISOString(),last_calc:{...audience,review_id:'previous'}},save:jest.fn().mockImplementation(()=>Promise.resolve({headers:{etag:'"saved"'}}))};
 const page=new BroadcastReview(props);page.alive=true;page.setState=(patch,cb)=>{page.state={...page.state,...patch};if(cb)cb();};
 props.update=(patch,cb)=>{props.data=update(props.data,patch);if(cb)cb();};
 axios.post.mockImplementation(()=>Promise.resolve({data:{id:'fresh-owned-review'}}));
 axios.get.mockImplementation(()=>Promise.resolve({data:audience}));
 return page;
}
beforeEach(()=>{axios.post.mockClear();axios.get.mockClear();});
it('persists only a draft during audience refresh, never schedules before confirmation',async()=>{
 const page=instance('schedule');await page.handleSubmit({preventDefault:()=>{}});
 expect(page.props.save).toHaveBeenCalledWith({when:'draft',scheduled_for:null});
 expect(page.props.save).toHaveBeenCalledTimes(1);
 expect(page.state.showConfirm).toBe(true);expect(page.state.confirmMsg).toContain('Schedule for');
 expect(axios.post.mock.calls.some(call=>call[0].endsWith('/start'))).toBe(false);
 expect(page.props.history.push).not.toHaveBeenCalled();
});
it('requires another explicit confirmation if eligible counts change after review',async()=>{
 const page=instance();axios.get.mockImplementation(()=>Promise.resolve({data:{...audience,remaining:4,suppressed:3}}));
 await page.confirmClicked(true);
 expect(page.state.showConfirm).toBe(true);expect(page.state.confirmMsg).toContain('audience changed');
 expect(page.props.save).toHaveBeenCalledTimes(1);
 expect(axios.post.mock.calls.some(call=>call[0].endsWith('/start'))).toBe(false);
});
it('serializes a double confirmation and binds start to the saved revision and fresh receipt',async()=>{
 const page=instance();await Promise.all([page.confirmClicked(true),page.confirmClicked(true)]);
 const starts=axios.post.mock.calls.filter(call=>call[0].endsWith('/start'));
 expect(starts.length).toBe(1);
 expect(starts[0][2].headers).toEqual({'If-Match':'"saved"','X-EDCOM-Reviewed':'true','X-EDCOM-Audience-Review':'fresh-owned-review'});
 expect(page.props.history.push).toHaveBeenCalledWith('/broadcasts');
});
it('keeps a failed audience calculation visible and performs no send or schedule',async()=>{
 const page=instance('schedule');axios.post.mockImplementation(()=>Promise.reject(new Error('offline')));
 await page.handleSubmit({preventDefault:()=>{}});
 expect(page.state.reviewError).toContain('offline');expect(page.state.showConfirm).toBe(false);
 expect(page.props.save).toHaveBeenCalledTimes(1);expect(page.props.history.push).not.toHaveBeenCalled();
});
it('stops audience work when the editor is closed while saving',async()=>{
 const page=instance();let resolve;page.props.save.mockImplementation(()=>new Promise(done=>{resolve=done;}));
 const pending=page.refreshAudience();page.componentWillUnmount();resolve({});await pending;
 expect(axios.post).not.toHaveBeenCalled();
});
