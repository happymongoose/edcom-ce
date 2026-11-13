import React, {Component} from 'react';
import ReactDOM from 'react-dom';
import withLoadSave from './LoadSave';

let roots=[];
afterEach(() => {roots.forEach(root => {ReactDOM.unmountComponentAtNode(root);root.remove();});roots=[];});
const settle=async () => {for(let n=0;n<12;n++)await Promise.resolve();};
const denied=status => ({response:{status,data:{description:'private server detail'}}});

function mount(options={}) {
  const loaded=jest.fn(),history={goBack:jest.fn(),location:{search:'?id='+(options.id || 'owned')+(options.query || '')}},seen={};
  class Page extends Component {
    constructor(props) {super(props);props.setLoadedCB(() => loaded(this.props));}
    render() {seen.props=this.props;return <div>{this.props.isLoading?'Loading':(this.props.data.name || 'New record')}</div>;}
  }
  const Wrapped=withLoadSave({initial:{},extend:Page,...options});
  const root=document.createElement('div');document.body.appendChild(root);roots.push(root);
  const instance=ReactDOM.render(<Wrapped location={{search:'?id='+(options.id || 'owned')}} match={{params:{}}} history={history} />,root);
  return {root,instance,loaded,history,seen};
}

for(const status of [403,404]) {
  it('shows a safe actionable error for '+status+' instead of running loaded-page work',async () => {
    const test=mount({get:() => Promise.reject(denied(status))});await settle();
    expect(test.root.textContent).toContain('may not have access');
    expect(test.root.textContent).not.toContain('private server detail');
    expect(test.loaded).not.toHaveBeenCalled();
    expect([...test.root.querySelectorAll('button')].map(b => b.textContent)).toEqual(['Retry','Back']);
    test.root.querySelectorAll('button')[1].click();
    expect(test.history.goBack).toHaveBeenCalledTimes(1);
  });
}
it('does not run a dependent search when loading its list metadata fails',async () => {
  const test=mount({get:() => Promise.resolve({name:'Owned'}),extra:{list:() => Promise.reject(denied(403))}});
  await settle();expect(test.loaded).not.toHaveBeenCalled();
  expect(test.root.textContent).toContain('Unable to load this page');
  expect(test.root.textContent).not.toContain('Owned');
});
it('recovers through the visible Retry button with fresh data and metadata',async () => {
  const get=jest.fn().mockImplementationOnce(() => Promise.reject(new Error('network failure'))).mockImplementation(() => Promise.resolve({name:'Recovered',route:'invalid'}));
  const test=mount({get,extra:{routes:() => Promise.resolve([{id:'valid'}])},extramerge:{route:'routes'}});
  await settle();expect(test.root.textContent).toContain('Please retry');
  test.root.querySelector('button').click();await settle();
  expect(test.root.textContent).toBe('Recovered');
  expect(test.loaded).toHaveBeenCalledTimes(1);
  expect(test.loaded.mock.calls[0][0].data.route).toBe('valid');
  expect(test.loaded.mock.calls[0][0].routes).toEqual([{id:'valid'}]);
});
it('keeps the successful initial load callback and update/save paths intact',async () => {
  const patch=jest.fn().mockImplementation(() => Promise.resolve({saved:true}));
  const test=mount({get:() => Promise.resolve({name:'Original'}),patch});
  await settle();expect(test.loaded).toHaveBeenCalledTimes(1);
  test.seen.props.update({name:{$set:'Edited'}});
  await test.instance.saveData();
  expect(patch).toHaveBeenCalledWith({id:'owned',data:{name:'Edited'}});
  expect(test.root.textContent).toBe('Edited');
});
it('supports new records without issuing a record GET',async () => {
  const get=jest.fn(),post=jest.fn().mockImplementation(() => Promise.resolve({id:'created'}));
  const test=mount({id:'new',get,post,initial:{name:'New draft'}});
  await settle();expect(get).not.toHaveBeenCalled();expect(test.loaded).toHaveBeenCalledTimes(1);
  await test.instance.saveData();
  expect(post).toHaveBeenCalledWith({id:'new',data:{name:'New draft'}});
});
it('keeps a failed or conflicting draft intact and reports a persistent safe error',async()=>{
 const patch=jest.fn().mockImplementation(()=>Promise.reject(denied(412)));
 const test=mount({get:()=>Promise.resolve({name:'Original'}),patch});await settle();
 test.seen.props.update({name:{$set:'Unsaved local copy'}});
 try{await test.instance.saveData();}catch(error){expect(error.response.status).toBe(412);}
 expect(test.root.textContent).toContain('not been saved');
 expect(test.root.textContent).toContain('Unsaved local copy');
 expect(test.root.textContent).not.toContain('private server detail');
 expect(test.seen.props.saveStatus).toBe('Save failed');
});
it('updates a revision only after acknowledgment and keeps edits made during the request dirty',async()=>{
 const data={name:'Original'};Object.defineProperty(data,'_editRevision',{value:'"revision-one"'});
 let resolve;const patch=jest.fn().mockImplementation(()=>new Promise(done=>{resolve=done;}));
 const test=mount({get:()=>Promise.resolve(data),patch});await settle();
 test.seen.props.update({name:{$set:'First edit'}});
 const pending=test.instance.saveData();
 expect(patch.mock.calls[0][0].revision).toBe('"revision-one"');
 test.seen.props.update({name:{$set:'Second edit while saving'}});
 resolve({headers:{etag:'"revision-two"'}});await pending;
 expect(test.seen.props.saveStatus).toBe('Unsaved changes');
 expect(test.seen.props.data.name).toBe('Second edit while saving');
 expect(test.instance._editRevision).toBe('"revision-two"');
});
it('preserves an already loaded editor and propagates reload failure to its caller',async () => {
  const get=jest.fn().mockImplementationOnce(() => Promise.resolve({name:'Previous record'})).mockImplementation(() => Promise.reject(denied(403)));
  const test=mount({get});await settle();expect(test.root.textContent).toBe('Previous record');
  let failure;
  try {await test.instance.reloadData();} catch(error) {failure=error;}
  await settle();
  expect(failure.response.status).toBe(403);
  expect(test.root.textContent).toBe('Previous record');
  expect(test.seen.props.isLoading).toBe(false);
  expect(test.loaded).toHaveBeenCalledTimes(1);
});
it('ignores a late failed load after the editor has closed',async()=>{
 let reject;
 const Wrapped=withLoadSave({extend:()=>null,initial:{},get:()=>new Promise((resolve,fail)=>{reject=fail;})});
 const page=new Wrapped({location:{search:'?id=owned'},history:{location:{search:'?id=owned'}},match:{params:{}}});
 page.setState=jest.fn();const pending=page.reloadData();page.componentWillUnmount();page.setState.mockClear();
 reject(new Error('late failure'));await pending;expect(page.setState).not.toHaveBeenCalled();
});

it('loads a route with additional query parameters when initial data is omitted',async()=>{
 const test=mount({initial:undefined,query:'&spacing_review=test',get:()=>Promise.resolve({name:'Owned form'})});
 await settle();expect(test.root.textContent).toBe('Owned form');expect(test.loaded).toHaveBeenCalledTimes(1);
});
it('keeps query-derived initial values scoped to each mounted form',async()=>{
 const initial={name:'Fresh'};
 const first=mount({id:'new',initial,query:'&source=first'});await settle();
 const second=mount({id:'new',initial});await settle();
 expect(first.seen.props.data.source).toBe('first');expect(second.seen.props.data.source).toBeUndefined();
 expect(initial).toEqual({name:'Fresh'});
});
