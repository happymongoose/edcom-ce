import {App} from './App';
import axios from 'axios';
jest.mock('./Routes',()=>()=>null);
jest.mock('./components/WorkspaceShell',()=>({__esModule:true,default:()=>null,workspaceEnabled:()=>true}));
jest.mock('axios',()=>({get:jest.fn(),interceptors:{request:{eject:jest.fn()},response:{eject:jest.fn()}}}));
const properties={location:{pathname:'/',search:''},history:{location:{pathname:'/',search:''},replace:jest.fn()}};
function memoryStorage(values={}){return {getItem:key=>values[key] || null,setItem:(key,value)=>{values[key]=value;},removeItem:key=>{delete values[key];}};}
beforeEach(()=>{
 Object.defineProperty(window,'localStorage',{configurable:true,value:memoryStorage()});
 Object.defineProperty(window,'sessionStorage',{configurable:true,value:memoryStorage()});
});
it('boots safely with denied browser storage rather than crashing before login',()=>{
 Object.defineProperty(window,'localStorage',{configurable:true,get:()=>{throw new Error('denied');}});
 Object.defineProperty(window,'sessionStorage',{configurable:true,get:()=>{throw new Error('denied');}});
 const app=new App(properties);expect(app.state.loggedInUID).toBe('');expect(app.state.loggedInCookie).toBe('');
});
it('does not restore a partial credential pair',()=>{
 Object.defineProperty(window,'localStorage',{configurable:true,value:memoryStorage({uid:'partial'})});
 expect(new App(properties).state.loggedInUID).toBe('');
});
it('does not apply a previous account response after logout or impersonation changes',async()=>{
 let resolve;axios.get.mockReturnValue(new Promise(done=>{resolve=done;}));
 const app=new App(properties);app.state={loggedInUID:'admin',loggedInImpersonate:'first'};app.setState=jest.fn();
 const pending=app.reloadUser();app.state.loggedInImpersonate='second';
 resolve({data:{fullname:'Previous customer'}});await pending;expect(app.setState.mock.calls).toEqual([[{sessionError:false}]]);
});
it('removes its HTTP interceptors when unmounted',()=>{
 const app=new App(properties);app.requestInterceptor=4;app.responseInterceptor=7;app.componentWillUnmount();
 expect(axios.interceptors.request.eject).toHaveBeenCalledWith(4);
 expect(axios.interceptors.response.eject).toHaveBeenCalledWith(7);
});
it('offers recovery after a failed session lookup rather than leaving a permanent loader',async()=>{
 axios.get.mockReturnValue(Promise.reject(new Error('Offline')));
 const app=new App(properties);app.state={loggedInUID:'owned',loggedInImpersonate:''};
 app.setState=patch=>{app.state={...app.state,...patch};};
 await app.reloadUser();expect(app.state.sessionError).toBe(true);
 axios.get.mockReturnValue(Promise.resolve({data:{fullname:'Recovered'}}));app.setFaviconAndCSS=jest.fn();
 await app.reloadUser();expect(app.state.sessionError).toBe(false);expect(app.state.user.fullname).toBe('Recovered');
});
it('ignores authentication errors from a previous impersonation or credential receipt',()=>{
 const {sessionRequestIsCurrent}=require('./App');
 const state={loggedInUID:'owned-admin',loggedInCookie:'current',loggedInImpersonate:''};
 const request={url:'/api/contacts',headers:{'X-Auth-UID':'owned-admin','X-Auth-Cookie':'current','X-Auth-Impersonate':'previous-customer'}};
 expect(sessionRequestIsCurrent(request,state)).toBe(false);
 delete request.headers['X-Auth-Impersonate'];expect(sessionRequestIsCurrent(request,state)).toBe(true);
 request.headers['X-Auth-Cookie']='old';expect(sessionRequestIsCurrent(request,state)).toBe(false);
 expect(sessionRequestIsCurrent({url:'/api/loginfrontend'},state)).toBe(true);
});
it('leaves the customer route before reloading the administrator identity on exit',async()=>{
 const events=[];const app=new App({...properties,history:{...properties.history,replace:path=>events.push(path)}});
 app.state={loggedInUID:'owned-admin',loggedInImpersonate:'owned-customer',user:{admin:true}};
 app.setState=(patch,done)=>{app.state={...app.state,...patch};return done();};
 app.reloadUser=async()=>{events.push('reload');expect(app.state.loggedInImpersonate).toBe('');expect(app.state.user).toBe(null);};
 window.sessionStorage.setItem('impersonateid','owned-customer');
 app.exitImpersonation();await Promise.resolve();
 expect(events).toEqual(['/customers','reload']);expect(window.sessionStorage.getItem('impersonateid')).toBe(null);
});
