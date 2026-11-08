import Library from './ImageLibrary';
import axios from 'axios';
jest.mock('axios',()=>jest.fn());
const auth={loggedInUID:'owned-user',loggedInCookie:'owned-cookie',loggedInImpersonate:'owned-customer'};
let original,requests;
beforeEach(()=>{
 original=window.XMLHttpRequest;requests=[];
 window.XMLHttpRequest=function(){
  this.open=jest.fn();this.setRequestHeader=jest.fn();this.send=jest.fn();this.abort=jest.fn();
  requests.push(this);
 };
});
afterEach(()=>{window.XMLHttpRequest=original;});
function instance(){
 const x=new Library(auth);
 x.setState=(patch,cb)=>{x.state=Object.assign({},x.state,patch);if(cb)cb();};
 return x;
}
function reply(xhr,data,status=200){xhr.status=status;xhr.responseText=JSON.stringify(data);xhr.onload();if(xhr.onloadend)xhr.onloadend();}
const result=name=>({images:[{key:'a'.repeat(64)+'.png',name,url:'https://owned.example/i/a.png',category:'Signatures',tags:['staff']}],categories:['Signatures'],tags:['staff'],has_more:false});
it('uses fixed authenticated customer endpoints and encodes search filters',async()=>{
 const x=instance();x.state.q='Emma & Simon';x.state.category='Staff / team';
 const promise=x.load();const xhr=requests[0];
 expect(xhr.open).toHaveBeenCalledWith('GET','/api/image-library?q=Emma%20%26%20Simon&category=Staff%20%2F%20team&tag=&archived=false&offset=0');
 expect(xhr.setRequestHeader).toHaveBeenCalledWith('X-Auth-Impersonate','owned-customer');
 reply(xhr,result('Owned signature'));await promise;
 expect(x.state.images[0].name).toBe('Owned signature');expect(x.state.busy).toBe(false);
});
it('ignores an older search response rather than showing the wrong result',async()=>{
 const x=instance();const first=x.load();x.state.q='second';const second=x.load();
 reply(requests[1],result('Second'));await second;
 reply(requests[0],result('First'));await first;
 expect(x.state.images[0].name).toBe('Second');
});
it('retains a visible error on failed library access and supports retry',async()=>{
 const x=instance();const first=x.load();reply(requests[0],{title:'Forbidden'},403);await first;
 expect(x.state.error).toContain('retry');expect(x.state.images).toEqual([]);
 const second=x.load();reply(requests[1],result('Recovered'));await second;
 expect(x.state.error).toBe(null);expect(x.state.images[0].name).toBe('Recovered');
});
it('saves metadata without changing an image URL or overwriting email content',async()=>{
 const x=instance(),image=result('Signature').images[0];x.select(image);
 x.state.name='Emma';x.state.editCategory='Team';x.state.editTags='staff, footer';
 x.save();expect(requests[0].open).toHaveBeenCalledWith('PATCH','/api/image-library/'+image.key);
 expect(JSON.parse(requests[0].send.mock.calls[0][0])).toEqual({name:'Emma',category:'Team',tags:['staff','footer']});
 reply(requests[0],Object.assign({},image,{name:'Emma',category:'Team'}));await Promise.resolve();await Promise.resolve();
 expect(x.state.selected.url).toBe(image.url);expect(x.state.selected.name).toBe('Emma');
 x.componentWillUnmount();
});
it('archives through metadata and never issues a file-delete request',async()=>{
 const x=instance(),image=result('Signature').images[0];x.select(image);x.archive();
 expect(requests[0].open).toHaveBeenCalledWith('PATCH','/api/image-library/'+image.key);
 expect(JSON.parse(requests[0].send.mock.calls[0][0])).toEqual({archived:true});
 reply(requests[0],Object.assign({},image,{archived:true}));await Promise.resolve();await Promise.resolve();
 expect(x.state.selected).toBe(null);x.componentWillUnmount();
});
it('rejects oversized uploads before creating a request',()=>{
 const x=instance();x.upload({target:{files:[{size:11*1024*1024}],value:'x'}});
 expect(requests).toHaveLength(0);expect(x.state.error).toContain('10 MB');
});
it('uploads through the existing validated endpoint and selects the reusable result',async()=>{
 const x=instance(),image=result('Signature').images[0];
 const target={files:[new Blob(['owned image'],{type:'image/png'})],value:'x'};x.upload({target});
 expect(requests[0].open).toHaveBeenCalledWith('POST','/api/imageupload');
 expect(requests[0].send.mock.calls[0][0] instanceof FormData).toBe(true);
 reply(requests[0],{link:image.url});await Promise.resolve();await Promise.resolve();
 reply(requests[1],{images:[image],categories:['Signatures'],tags:['staff'],has_more:false});
 await Promise.resolve();await Promise.resolve();await Promise.resolve();
 expect(x.state.selected.key).toBe(image.key);expect(target.value).toBe('');
});
it('aborts in-flight requests and suppresses results after unmount',async()=>{
 const x=instance();const pending=x.load();x.componentWillUnmount();
 expect(requests[0].abort).toHaveBeenCalled();
 reply(requests[0],result('Stale'));await pending;expect(x.state.images).toEqual([]);
});

it('explains tag limits before submitting invalid metadata',()=>{
 const x=instance();x.select(result('Signature').images[0]);x.state.editTags='x'.repeat(41);x.save();
 expect(requests).toHaveLength(0);expect(x.state.error).toContain('40 characters');
});

it('uses the established same-origin session client in structured classic editors',async()=>{
 const cancel=jest.fn();axios.CancelToken={source:()=>({token:'owned-cancel-token',cancel})};
 axios.mockImplementation(()=>Promise.resolve({data:result('Existing classic image')}));
 const x=new Library({});x.setState=(patch,cb)=>{x.state=Object.assign({},x.state,patch);if(cb)cb();};
 await x.load();
 const request=axios.mock.calls.slice(-1)[0][0];
 expect(request.url).toBe('/api/image-library?q=&category=&tag=&archived=false&offset=0');
 expect(request.method).toBe('GET');expect(request.cancelToken).toBe('owned-cancel-token');
 expect(request.headers).toBe(undefined);
 expect(x.state.images[0].name).toBe('Existing classic image');expect(x.requests.length).toBe(0);
});
it('cancels structured-editor requests when the library unmounts',async()=>{
 const cancel=jest.fn();axios.CancelToken={source:()=>({token:'pending',cancel})};
 let fail;axios.mockImplementation(()=>new Promise((resolve,reject)=>{fail=reject;}));
 const x=new Library({});const request=x.request('GET','/api/image-library');
 x.componentWillUnmount();expect(cancel).toHaveBeenCalled();
 fail(new Error('cancelled'));await expect(request).rejects.toMatchObject({message:expect.stringContaining('Please retry')});
});
