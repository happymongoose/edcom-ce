import {loadBeefreeSDK} from './beefreeSDK';
beforeEach(()=>{jest.useFakeTimers();delete window.BeePlugin;});
afterEach(()=>{jest.clearAllTimers();jest.useRealTimers();Array.from(document.head.querySelectorAll('script')).forEach(script=>script.remove());delete window.BeePlugin;});
it('shares an SDK load, retains the official source, and permits a new attempt after failure',async()=>{
 const first=loadBeefreeSDK();expect(loadBeefreeSDK()).toBe(first);
 let script=document.head.querySelector('script');expect(script.src).toBe('https://app-rsrc.getbee.io/plugin/BeePlugin.js');
 const rejected=expect(first).rejects.toMatchObject({message:expect.stringContaining('could not be loaded')});script.onerror();await rejected;
 const retry=loadBeefreeSDK();script=document.head.querySelector('script');window.BeePlugin={create:jest.fn()};script.onload();await expect(retry).resolves.toBe(window.BeePlugin);
});
it('bounds an unresponsive SDK and recovers without requiring a stored credential',async()=>{
 const pending=loadBeefreeSDK();const rejected=expect(pending).rejects.toMatchObject({message:expect.stringContaining('retry')});jest.runTimersToTime(15000);await rejected;
 expect(document.head.querySelector('script')).toBe(null);
 window.BeePlugin={create:jest.fn()};await expect(loadBeefreeSDK()).resolves.toBe(window.BeePlugin);
});
