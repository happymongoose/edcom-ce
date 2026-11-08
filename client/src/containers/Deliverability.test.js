import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import axios from 'axios';
import Deliverability, { londonDate, findingCopy } from './Deliverability';

jest.mock('axios', () => ({ get: jest.fn(), post: jest.fn() }));
jest.mock('../components/MenuNavbar', () => () => <div />);
jest.mock('../components/TitlePage', () => props => <h1>{props.title}</h1>);
const finding = (extra = {}) => ({ key: 'suppression', asset: 'Owned fixture', category: 'operations',
  status: 'failure', title: 'Suppression mismatch', evidence: { profile_mismatches: 2, active_blocked_enrolments: 1 },
  responsible_party: 'EDCOM operator', recommendation: 'Investigate fixture records.', observed_at: '2026-11-06T20:00:00Z', ...extra });
const view = (extra = {}) => ({ configured: true, enabled: true, attention_required: true,
  assets: { ips: ['8.8.8.8'], senders: [{ from_domain: 'sender.example', mailfrom_domain: 'bounce.sender.example' }] },
  state: { last_tick_at: '2026-11-06T20:00:00Z', last_attempt_at: '2026-11-06T20:00:00Z', scheduler_stale: false },
  observations: [finding(), finding({ key: 'spf', asset: 'bounce.sender.example', category: 'dns', status: 'pass', title: 'SPF authorisation: pass' })],
  incidents: [{ key: 'suppression', first_observed: '2026-11-06T19:00:00Z', last_observed: '2026-11-06T20:00:00Z', episode_count: 1 }],
  history: [{ id: 'a'.repeat(32), requested_at: '2026-11-06T20:00:00Z', status: 'partial', source: 'schedule', observation_count: 2 }],
  ...extra });
describe('deliverability administrator journey', () => {
  let div, instance;
  const flush = async () => { await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); };
  const mount = props => { instance = ReactDOM.render(<Deliverability user={{ admin: true }} loggedInUID="admin" loggedInCookie="cookie" {...props} />, div); };
  const button = text => Array.from(div.querySelectorAll('button')).find(x => x.textContent === text);
  beforeEach(() => {
    div = document.createElement('div'); document.body.appendChild(div); jest.useFakeTimers();
    axios.get.mockReset(); axios.post.mockReset();
    axios.get.mockReturnValue(Promise.resolve({ data: view() })); axios.post.mockReturnValue(Promise.resolve({ data: { id: 'b'.repeat(32) } }));
  });
  afterEach(() => { ReactDOM.unmountComponentAtNode(div); div.remove(); jest.clearAllTimers(); });
  it('shows independently expected evidence, source, history and exact assets', async () => {
    mount(); await flush();
    expect(div.textContent).toContain('8.8.8.8');
    expect(div.textContent).toContain('sender.example via bounce.sender.example');
    expect(div.textContent).toContain('Suppression mismatch');
    expect(div.textContent).toContain('"profile_mismatches": 2');
    expect(div.textContent).toContain('"active_blocked_enrolments": 1');
    expect(div.textContent).toContain('partial');
    expect(div.textContent).toContain('A completed check can still find a problem');
    expect(div.textContent).toContain('Europe/London');
  });
  it('does not fetch reports for customers or impersonated administrators', async () => {
    mount({ user: { admin: false } }); await flush();
    expect(axios.get).not.toHaveBeenCalled(); expect(button('Run checks now')).toBeUndefined();
    mount({ loggedInImpersonate: 'customer' }); await flush();
    expect(axios.get).not.toHaveBeenCalled();
  });
  it('queues using the guarded action and prevents duplicate clicks', async () => {
    mount(); await flush(); let finish;
    axios.post.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    TestUtils.Simulate.click(button('Run checks now')); TestUtils.Simulate.click(button('Run checks now'));
    expect(axios.post.mock.calls.length).toBe(1);
    expect(axios.post.mock.calls[0]).toEqual(['/api/admin/deliverability/actions/run', {}, { headers: { 'X-Deliverability-Action': '1' } }]);
    finish({ data: { id: 'b'.repeat(32) } }); await flush();
    expect(div.textContent).toContain('within five minutes');
  });
  it('acknowledges an actual finding without removing its failed evidence', async () => {
    mount(); await flush();
    const input = div.querySelector('input');
    TestUtils.Simulate.change(input, { target: { value: 'Investigating owner fixture' } });
    TestUtils.Simulate.click(button('Acknowledge')); await flush();
    expect(axios.post.mock.calls[0][1]).toEqual({ key: 'suppression', reason: 'Investigating owner fixture' });
    expect(div.textContent).toContain('Suppression mismatch');
    expect(div.textContent).toContain('"profile_mismatches": 2');
    expect(div.textContent).toContain('Continuing findings remain visible');
  });
  it('loads the selected run and its independently expected historical observations', async () => {
    mount(); await flush();
    axios.get.mockReturnValue(Promise.resolve({ data: { id: 'a'.repeat(32), status: 'completed', observations: [finding({ title: 'Historical fixture count', evidence: { count: 7 } })] } }));
    TestUtils.Simulate.click(button('View run')); await flush();
    expect(axios.get.mock.calls[1][0]).toContain('/runs/' + 'a'.repeat(32));
    expect(div.textContent).toContain('Historical fixture count'); expect(div.textContent).toContain('"count": 7');
  });
  it('keeps stale and unavailable evidence explicit and disables unavailable actions', async () => {
    axios.get.mockReturnValue(Promise.resolve({ data: view({ state: { scheduler_stale: true }, observations: [
      finding({ status: 'stale', stale: true, last_observed_status: 'pass' })] }) }));
    mount(); await flush();
    expect(div.textContent).toContain('heartbeat is missing or stale');
    expect(div.textContent).toContain('Last observed result: pass');
    axios.get.mockReturnValue(Promise.reject(new Error('offline'))); await instance.load(); await flush();
    expect(button('Run checks now').disabled).toBe(true);
    expect(div.textContent).toContain('Displayed evidence may be stale');
  });
  it('never renders provider text as HTML or accepts an invented guidance URL', async () => {
    axios.get.mockReturnValue(Promise.resolve({ data: view({ observations: [finding({
      title: '<script>bad()</script>', guidance_url: 'https://evil.example/remove',
      evidence: { untrusted: '<img src=x onerror=bad()>' } })] }) }));
    mount(); await flush();
    expect(div.querySelector('script')).toBe(null); expect(div.querySelector('img')).toBe(null);
    expect(div.querySelector('a[href="https://evil.example/remove"]')).toBe(null);
    expect(div.textContent).toContain('<script>bad()</script>');
  });
  it('clears old account data and ignores late responses after a permission change', async () => {
    let finish; axios.get.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    mount(); mount({ user: { admin: false }, loggedInUID: 'customer' });
    finish({ data: view() }); await flush();
    expect(div.textContent).not.toContain('Suppression mismatch');
    expect(instance.state.view).toBe(null);
  });
  it('shows not configured without offering an ineffective run action', async () => {
    axios.get.mockReturnValue(Promise.resolve({ data: { configured: false, message: 'No verified assets configured.' } }));
    mount(); await flush(); expect(div.textContent).toContain('No verified assets configured.');
    expect(button('Run checks now')).toBeUndefined();
  });
  it('shows the acknowledgement actor and timestamp while keeping the incident unresolved', async () => {
    axios.get.mockReturnValue(Promise.resolve({ data: view({ incidents: [{ key: 'suppression', acknowledgement:
      { actor: 'fixture-admin', at: '2026-11-06T20:01:00Z', reason: 'Fixture reviewed' } }] }) }));
    mount(); await flush();
    expect(div.textContent).toContain('Acknowledged by fixture-admin');
    expect(div.textContent).toContain('20:01');
    expect(div.textContent).toContain('Fixture reviewed. Still unresolved.');
  });
  it('does not let a late old-session action unlock a new pending action', async () => {
    mount(); await flush(); let finishOld, finishNew;
    axios.post.mockReturnValueOnce(new Promise(resolve => { finishOld = resolve; }));
    const old = instance.action('run');
    mount({ loggedInCookie: 'new-cookie' }); await flush();
    await instance.load(); await flush();
    expect(instance.state.busy).toBe(false);
    axios.post.mockReturnValueOnce(new Promise(resolve => { finishNew = resolve; }));
    const current = instance.action('run');
    finishOld({ data: { id: 'old' } }); await old; await flush();
    expect(instance.posting).toBe(true);
    await instance.action('run');
    expect(axios.post.mock.calls.length).toBe(2);
    finishNew({ data: { id: 'new' } }); await current; await flush();
    expect(instance.state.busy).toBe(false);
  });
  it('formats UK summer and winter dates explicitly in Europe/London', () => {
    expect(londonDate('2026-07-01T12:00:00Z')).toContain('13:00');
    expect(londonDate('2026-11-06T12:00:00Z')).toContain('12:00');
  });
});


describe('plain-language monitoring results',()=>{
  it('keeps missing checks and failures distinct from a pass',()=>{
    const wanted={pass:'Looks good',warning:'Needs review',failure:'Needs attention',unavailable:'Could not check',unknown:'Could not check',stale:'Check overdue','not configured':'Needs setup'};
    Object.keys(wanted).forEach(status=>expect(findingCopy(finding({status})).status).toBe(wanted[status]));
  });
  it('explains a weak signing key and a deferred provider without pretending either is healthy',()=>{
    expect(findingCopy(finding({key:'dkim:domain',status:'warning',evidence:{key_bits:1024}})).action).toContain('Upgrade the security key');
    const deferred=findingCopy(finding({key:'spamhaus:zen:1.2.3.4',status:'not configured'}));
    expect(deferred.status).toBe('Needs setup');
    expect(deferred.action).toContain('deferred');
    expect(findingCopy(finding({key:'spamhaus:zen:1.2.3.4',status:'failure'})).action).not.toContain('deferred');
  });
  it('maps the live host key to plain language and uses singular report wording',()=>{
    const host=findingCopy(finding({key:'host:edcom',title:'Scheduled host health',recommendation:'Do not replay queued work.'}));
    expect(host.title).toBe('Server health');
    expect(host.why).toContain('disk space');
    expect(host.action).not.toContain('replay');
    const key='managed-dmarc-receiver';
    expect(findingCopy(finding({key,evidence:{spool:{quarantine:{messages:1}}}})).title).toBe('1 incoming report message is held for review');
    expect(findingCopy(finding({key,evidence:{spool:{quarantine:{messages:2}}}})).title).toBe('2 incoming report messages are held for review');
  });

});
