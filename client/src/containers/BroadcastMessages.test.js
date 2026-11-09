import React from 'react';
import ReactDOM from 'react-dom';
import {BroadcastMessages} from './BroadcastMessages';
let root;
beforeEach(()=>{root=document.createElement('div');document.body.appendChild(root);});
afterEach(()=>{ReactDOM.unmountComponentAtNode(root);root.remove();});
function show(search,msgs=[]){return ReactDOM.render(<BroadcastMessages isLoading={false} data={{name:'Owned broadcast'}} msgs={msgs} history={{location:{search},push:jest.fn()}} location={{search}}/>,root);}
it('gives a usable direct-link error for missing, array-valued or unsupported filters',()=>{
 for(const search of ['?id=owned','?type[]=hard&domain=example.invalid','?type=other&domain=example.invalid','?type=hard&domain[]=example.invalid']){
  show(search);expect(root.querySelector('[role="alert"]').textContent).toContain('Choose a bounce type and domain');
  expect(root.querySelector('[role="heading"]').textContent).toBe('Delivery details');
 }
});
it('renders valid delivery records as text and preserves the report context',()=>{
 show('?id=owned&type=hard&domain=example.invalid',[{msg:'<script>not executable</script> & reason',count:2}]);
 expect(root.textContent).toContain('Hard Bounces for Owned broadcast');expect(root.textContent).toContain('<script>not executable</script> & reason');expect(root.querySelector('script')).toBe(null);
});
it('also protects transactional detail routes when their filters are missing',()=>{
 const {TransactionalMessages}=require('./TransactionalMessages');
 for(const search of ['?id=owned','?type[]=soft&domain=example.invalid','?type=soft&domain[]=example.invalid']){
  ReactDOM.render(<TransactionalMessages id="owned" data={[]} history={{location:{search},push:jest.fn()}} location={{search}}/>,root);
  expect(root.querySelector('[role="alert"]').textContent).toContain('transactional report');
 }
});
