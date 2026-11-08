import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
jest.mock('../components/MenuNavbar', () => () => <div />);
jest.mock('../components/TitlePage', () => props => <h1>{props.title}</h1>);
import {TransactionalDelays,NativeQueueClasses,NativeConnectionWaits,RecommendedActions,waitAge,findingCopy} from './Deliverability';
test('transaction waits show independently expected stage counts and uncertainty',()=>{
 const part={count:2,oldest_age_seconds:600,over_five_minutes:1,unknown_age:0};
 const html=renderToStaticMarkup(<TransactionalDelays value={{checked_at:'2026-11-08',complete:false,application_queue:part,awaiting_recorded_result:{count:1,oldest_age_seconds:null,over_five_minutes:0,unknown_age:1}}}/>);
 expect(html).toContain('Waiting inside EDCOM');expect(html).toContain('10 min');expect(html).toContain('Not available');expect(html).toContain('incomplete');expect(html).toContain('does not resend');
 expect(waitAge(null,0)).toBe('No waiting work');expect(waitAge(59,1)).toBe('Less than a minute');
 expect(renderToStaticMarkup(<TransactionalDelays value={{}}/>)).toContain('unavailable');
});
test('native job classes distinguish missing support from verified empty jobs',()=>{
 expect(renderToStaticMarkup(<NativeQueueClasses value={{}}/>)).toContain('does not report separate');
 const html=renderToStaticMarkup(<NativeQueueClasses value={{classes:{transactional:{spools:2,oldest_age_seconds:300,unknown_age:0},bulk:{spools:0,oldest_age_seconds:null,unknown_age:0},unclassified:{spools:1,oldest_age_seconds:null,unknown_age:1}}}}/>);
 expect(html).toContain('5 min');expect(html).toContain('No waiting work');expect(html).toContain('Not available');expect(html).toContain('many recipients');
});
test('recommendations prioritise current failures and preserve acknowledgement without copying hostile markup',()=>{
 const rows=[{key:'host:edcom',asset:'<script>bad</script>',status:'failure',evidence:{}},
 {key:'feedback',asset:'Acknowledged feedback',status:'warning',evidence:{}},
 {key:'provider-feedback',asset:'Unconfigured provider',status:'not configured',evidence:{}}];
 const html=renderToStaticMarkup(<RecommendedActions rows={rows} incidents={[{key:'feedback',acknowledgement:{reason:'known test'}}]} onSelect={()=>{}}/>);
 expect(html).toContain('&lt;script&gt;');expect(html).not.toContain('<script>');expect(html).not.toContain('Acknowledged feedback');expect(html).not.toContain('Unconfigured provider');expect(html).toContain('Show finding');
});

test('published key readiness and real check keys give the correct plain-language next step',()=>{
 expect(findingCopy({key:'dkim-rotation',status:'warning',evidence:{all_published:true}}).action).toContain('verify and switch');
 expect(findingCopy({key:'https-tls:links.example',status:'pass'}).title).toBe('Tracking link security');
 expect(findingCopy({key:'monitor-execution',status:'pass'}).title).toBe('Monitoring completed');
});

test('actual connection waits distinguish unknown counts from observed empty work',()=>{
 const html=renderToStaticMarkup(<NativeConnectionWaits value={{complete:false,transactional:{waiting:null,oldest_age_seconds:null,unknown_age:0},bulk:{waiting:0,oldest_age_seconds:null,unknown_age:0}}}/>);
 expect(html).toContain('Not available');expect(html).toContain('No waiting work');expect(html).toContain('incomplete');expect(html).toContain('reset on retry or restart');
});

['failure','unknown','unavailable','stale'].forEach(status=>test('acknowledging a warning never hides an escalated '+status+' result',()=>{
 const html=renderToStaticMarkup(<RecommendedActions rows={[{key:'feedback',asset:'Escalated sender finding',status,evidence:{}}]} incidents={[{key:'feedback',acknowledgement:{reason:'Earlier warning understood'}}]} onSelect={()=>{}}/>);
 expect(html).toContain('Escalated sender finding');expect(html).toContain('Show finding');
}));
