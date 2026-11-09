import Editor from './TemplateBeefreeEditor';
import axios from 'axios';
import {loadBeefreeSDK} from '../utils/beefreeSDK';
jest.mock('axios',()=>({get:jest.fn()}));
jest.mock('../utils/beefreeSDK',()=>({loadBeefreeSDK:jest.fn()}));
function setup(){
 let config;
 const sdk={start:jest.fn(),save:jest.fn()};
 const props={fields:[],user:{id:'owned'},data:{rawText:JSON.stringify({html:'<p>Original</p>',json:{page:{rows:[]}}})},setSaveCB:jest.fn(),update:jest.fn(),onChange:jest.fn()};
 const x=new Editor(props);x.setState=patch=>{x.state={...x.state,...patch};};
 loadBeefreeSDK.mockReturnValue(Promise.resolve({create:(token,value,callback)=>{config=value;callback(sdk);}}));
 axios.get.mockReturnValue(Promise.resolve({data:{owned:'fixture-token'}}));
 return {x,props,sdk,config:()=>config};
}
beforeEach(()=>{jest.clearAllMocks();jest.useFakeTimers();});
afterEach(()=>jest.useRealTimers());
it('resolves exported content only after the parent applies it, retaining exact HTML and JSON',async()=>{
 const {x,props,sdk,config}=setup();await x.create(props);
 const save=props.setSaveCB.mock.calls[0][0];let done=false;
 const pending=save().then(()=>{done=true;});expect(sdk.save).toHaveBeenCalledTimes(1);
 config().onSave('{"page":{"rows":[{"id":"owned-row"}]}}','<p>Latest café &amp; image</p>');
 await Promise.resolve();expect(done).toBe(false);
 expect(JSON.parse(props.update.mock.calls[0][0].rawText.$set)).toEqual({html:'<p>Latest café &amp; image</p>',json:{page:{rows:[{id:'owned-row'}]}}});
 props.update.mock.calls[0][1]();await pending;expect(done).toBe(true);
 config().onChange();expect(props.onChange).toHaveBeenCalledTimes(1);x.componentWillUnmount();
});
it('makes SDK/auth failure retryable without replacing customer content',async()=>{
 const {x,props}=setup();loadBeefreeSDK.mockReturnValueOnce(Promise.reject(new Error('offline')));
 await x.create(props);expect(x.state.loadError).toContain('stored content is unchanged');expect(props.update).not.toHaveBeenCalled();
 await x.create(props);expect(x.state.loadError).toBe(null);expect(x.state.loading).toBe(false);x.componentWillUnmount();
});
it('bounds save waits, prevents overlapping exports and rejects malformed SDK content',async()=>{
 const {x,props,config}=setup();await x.create(props);const save=props.setSaveCB.mock.calls[0][0];
 const pending=save();const rejection=expect(pending).rejects.toMatchObject({message:expect.stringContaining('has not confirmed')});jest.runTimersToTime(20000);await rejection;
 await expect(save()).rejects.toMatchObject({message:expect.stringContaining('previous editor export')});
 config().onSave('{invalid','untrusted result');expect(props.update).not.toHaveBeenCalled();
 const retry=save();const invalid=expect(retry).rejects.toMatchObject({message:expect.stringContaining('invalid content')});config().onSave('{invalid','bad');await invalid;x.componentWillUnmount();
});
it('discards authentication and SDK completion after unmount',async()=>{
 const {x,props}=setup();let resolve;loadBeefreeSDK.mockReturnValue(new Promise(done=>{resolve=done;}));
 const pending=x.create(props);x.componentWillUnmount();x.setState=jest.fn();resolve({create:jest.fn()});await pending;
 expect(props.setSaveCB).not.toHaveBeenCalled();expect(x.setState).not.toHaveBeenCalled();
});
