import React from 'react';
import ReactDOM from 'react-dom';
import axios from 'axios';
import Backups from './Backups';

jest.mock('axios', () => ({ get: jest.fn(), post: jest.fn() }));
jest.mock('../components/MenuNavbar', () => () => <div />);
jest.mock('../components/TitlePage', () => () => <div />);

const view = () => ({ environment: 'production', eligible: true, installation_id: 'fixture',
  inventory: { items: [], usage: {} }, jobs: [], notices: [], audit: [], readiness: {},
  connection: { connected: true, callback_url: 'https://example.test/callback' },
  settings: { budgets: { nightly: 50000000000, 'pre-update': 20000000000, manual: 1000000000 },
    retention: { daily: 7, weekly: 4, monthly: 3, pre_update: 3 }, calendar: '02:30 Europe/London',
    schedule_enabled: false, deletion_enabled: false, revision: 'revision' } });

describe('backup dashboard', () => {
  let div, instance;
  const flush = async () => { await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); };
  const mount = props => { instance = ReactDOM.render(<Backups user={{ admin: true }} loggedInUID="admin" loggedInCookie="cookie" {...props} />, div); };
  beforeEach(() => {
    div = document.createElement('div'); document.body.appendChild(div); jest.useFakeTimers();
    axios.get.mockReset(); axios.post.mockReset();
    axios.get.mockReturnValue(Promise.resolve({ data: view() }));
    Object.defineProperty(window, 'crypto', { configurable: true, value: { getRandomValues: bytes => bytes.fill(1) } });
  });
  afterEach(() => { ReactDOM.unmountComponentAtNode(div); div.remove(); jest.clearAllTimers(); });
  it('does not request backup data for a customer or impersonated admin', async () => {
    mount({ user: { admin: false } }); await flush(); expect(axios.get).not.toHaveBeenCalled();
    mount({ loggedInImpersonate: 'customer' }); await flush(); expect(axios.get).not.toHaveBeenCalled();
  });
  it('shows host setup status and prevents browser dev backup overrides', async () => {
    axios.get.mockReturnValue(Promise.resolve({ data: { ...view(), eligible: false, environment: 'development' } }));
    mount(); await flush();
    expect(div.textContent).toContain('Dev/test backups require');
    const button = Array.from(div.querySelectorAll('button')).find(b => b.textContent === 'Back up now');
    expect(button.disabled).toBe(true);
  });
  it('requires password confirmation and keeps the password out of job payloads', async () => {
    mount(); await flush(); await instance.action('backup', { kind: 'nightly', request_id: 'a'.repeat(32) });
    expect(axios.post).not.toHaveBeenCalled();
    axios.post.mockImplementation(url => Promise.resolve({ data: url.endsWith('/reauth') ? { grant: 'short-grant', expires_in: 300 } : { id: 'job' } }));
    instance.setState({ password: 'private-password' });
    await instance.confirmPassword({ preventDefault: () => {} }); await flush();
    expect(axios.post.mock.calls[1][1]).toEqual({ grant: 'short-grant', kind: 'nightly', request_id: 'a'.repeat(32) });
    expect(axios.post.mock.calls[1][2].headers['X-Backup-Action']).toBe('1');
    expect(instance.state.password).toBe(''); expect(instance.state.tab).toBe('jobs');
  });
  it('clears write-only app secrets after saving and on logout', async () => {
    mount(); await flush(); instance.grant = { token: 'grant', expires: Date.now() + 100000 };
    instance.setState({ appSecret: 'secret' }); axios.post.mockReturnValue(Promise.resolve({ data: { app_configured: true } }));
    await instance.action('app-credentials', { client_id: 'app', client_secret: 'secret' });
    expect(instance.state.appSecret).toBe('');
    mount({ loggedInCookie: 'different' }); await flush(); expect(instance.grant).toBe(null);
  });
  it('disables mutations when the host becomes unavailable', async () => {
    mount(); await flush(); axios.get.mockReturnValue(Promise.reject(new Error('offline')));
    await instance.load(); await instance.action('backup', {});
    expect(instance.state.unavailable).toBe(true); expect(axios.post).not.toHaveBeenCalled();
  });
  it('requires a matching completed settings preview before saving', async () => {
    mount(); await flush(); instance.setState({ tab: 'settings' });
    const apply = Array.from(div.querySelectorAll('button')).find(b => /Apply previewed settings/.test(b.textContent));
    expect(apply.disabled).toBe(true);
    instance.updateSetting('calendar', 'Mon 02:30 Europe/London');
    expect(instance.state.settingsPreview).toBe('');
  });
  it('does not submit twice while the first confirmed action is pending', async () => {
    mount(); await flush(); instance.grant = { token: 'grant', expires: Date.now() + 100000 };
    let finish; axios.post.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    const first = instance.action('backup', { kind: 'nightly' });
    await instance.action('backup', { kind: 'nightly' });
    expect(axios.post.mock.calls.length).toBe(1); finish({ data: { id: 'job' } }); await first;
  });
});
