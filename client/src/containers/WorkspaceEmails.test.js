import Emails from './WorkspaceEmails';
import axios from 'axios';
jest.mock('axios',()=>({get:jest.fn()}));
function instance(search=''){
 const x=new Emails({location:{search,state:{}},history:{push:jest.fn(),replace:jest.fn()}});
 x.alive=true;x.setState=(patch,cb)=>{x.state={...x.state,...patch};if(cb)cb();};return x;
}
it('restores bounded URL filters and sends them to server-side pagination',async()=>{
 const x=instance('?q=Caf%C3%A9&type=transactional&status=template&page=2&sort=name');
 axios.get.mockReturnValue(Promise.resolve({data:{total:26,page:2,pages:2,emails:[]}}));await x.load();
 expect(axios.get).toHaveBeenCalledWith('/api/workspace/emails',{params:{q:'Café',type:'transactional',status:'template',page:2,sort:'name'}});
 expect(x.state.data.total).toBe(26);expect(x.state.loading).toBe(false);
 x.apply({page:1});expect(x.props.history.push.mock.calls[0][0]).toContain('q=Caf%C3%A9');
});
it('retains filters on failure and discards stale or unmounted requests',async()=>{
 const x=instance('?q=retained');axios.get.mockReturnValue(Promise.reject(new Error('offline')));await x.load();
 expect(x.state.error).toBe(true);expect(x.state.q).toBe('retained');
 let resolve;axios.get.mockReturnValue(new Promise(done=>{resolve=done;}));const pending=x.load();x.componentWillUnmount();
 x.setState=jest.fn();resolve({data:{total:0}});await pending;expect(x.setState).not.toHaveBeenCalled();
});
it('does not trust unsupported URL choices or unbounded page numbers',()=>{
 const x=instance('?type=arbitrary&status=unknown&sort=rawText&page=999999999');
 expect(x.state.type).toBe('all');expect(x.state.status).toBe('all');expect(x.state.sort).toBe('updated');expect(x.state.page).toBe(100000);
});
