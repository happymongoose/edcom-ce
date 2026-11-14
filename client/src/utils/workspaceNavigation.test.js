import { visibleDestinations, activeDestination, customerNavigation, adminNavigation, storageRead } from './workspaceNavigation';
import { workspaceEnabled } from '../components/WorkspaceShell';

it('separates ordinary customer destinations from administration', () => {
  const customer = visibleDestinations({user:{admin:false}});
  expect(customer.some(item=>item[2]==='/broadcasts')).toBe(true);
  expect(customer.some(item=>item[2]==='/customers')).toBe(false);
  expect(customer.some(item=>item[2]==='/deliverability')).toBe(false);
  const admin=visibleDestinations({user:{admin:true}});
  expect(admin.some(item=>item[2]==='/customers')).toBe(true);
  expect(admin.some(item=>item[2]==='/broadcasts')).toBe(false);
});
it('changes destination scope during impersonation and honours data-export restrictions', () => {
  const entries=visibleDestinations({user:{admin:true,nodataexport:true},loggedInImpersonate:'owned-customer'});
  expect(entries.some(item=>item[2]==='/broadcasts')).toBe(true);
  expect(entries.some(item=>item[2]==='/customers')).toBe(false);
  expect(entries.some(item=>item[2]==='/exports')).toBe(false);
  expect(entries.some(item=>item[2]==='/debug-email-logs')).toBe(true);
});
it('does not advertise diagnostics to an ordinary customer without the setting', () => {
  expect(visibleDestinations({user:{}}).some(item=>item[3]==='diagnostic')).toBe(false);
  expect(visibleDestinations({user:{automation_diagnostics_visible:true}}).some(item=>item[3]==='diagnostic')).toBe(true);
});
it('selects the stable parent for old routes without matching unrelated prefixes', () => {
  expect(activeDestination('/transactional/templates/edit',customerNavigation)).toBe('/workspace/emails');
  expect(activeDestination('/funnels/message/edit',customerNavigation)).toBe('/automations');
  expect(activeDestination('/contacts/editcontact',customerNavigation)).toBe('/contacts/all');
  expect(activeDestination('/images',customerNavigation)).toBe('/images');
  expect(activeDestination('/images-other',customerNavigation)).toBe('/workspace/settings');
});
it('enables the approved workspace on local and deployed hosts and preserves the fallback', () => {
  const storage={getItem:()=>null};
  expect(workspaceEnabled('localhost',storage)).toBe(true);
  expect(workspaceEnabled('127.0.0.1',storage)).toBe(true);
  expect(workspaceEnabled('edcom.example',storage)).toBe(true);
  expect(workspaceEnabled('localhost',{getItem:()=> 'classic'})).toBe(false);
  expect(workspaceEnabled('edcom.example',{getItem:()=> 'classic'})).toBe(false);
});
it('works when browser storage is unavailable or throws', () => {
  const denied={getItem:()=>{throw new Error('blocked');}};
  expect(storageRead(denied,'key','fallback')).toBe('fallback');
  expect(workspaceEnabled('localhost',denied)).toBe(true);
  expect(workspaceEnabled('localhost',null)).toBe(true);
  expect(workspaceEnabled('edcom.example',denied)).toBe(true);
});
it('makes owned DMARC reports discoverable from the customer Reports area',()=>{
 const entries=visibleDestinations({user:{admin:false}});
 expect(entries.some(x=>x[0]==='Reports' && x[1]==='DMARC reports' && x[2]==='/dmarc-reporting')).toBe(true);
 expect(activeDestination('/dmarc-reporting',customerNavigation)).toBe('/workspace/reports');
});

it('keeps the administrator Domains destination active',()=>{expect(activeDestination('/dmarc-reporting',adminNavigation)).toBe('/dmarc-reporting');});
