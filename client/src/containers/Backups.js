import AlphabeticalSelect from '../components/AlphabeticalSelect';
import React, { Component } from 'react';
import axios from 'axios';
import { Button, Modal, Nav, NavItem, Table, FormGroup, ControlLabel, FormControl, Checkbox, Alert } from 'react-bootstrap';
import MenuNavbar from '../components/MenuNavbar';
import TitlePage from '../components/TitlePage';
import './Backups.css';

export function requestId() {
  const bytes = new Uint8Array(16);
  window.crypto.getRandomValues(bytes);
  return Array.from(bytes).map(n => ('0' + n.toString(16)).slice(-2)).join('');
}
const date = value => value ? new Date(value).toLocaleString() : 'None recorded';
const gb = value => value === undefined || value === null ? 'Unknown' : (value / 1000000000).toFixed(2) + ' GB';
const label = value => (value || '').replace(/-/g, ' ');
const initialSettings = settings => settings && ({ budgets_gb: Object.keys(settings.budgets).reduce((a, k) => ({ ...a, [k]: String(settings.budgets[k] / 1000000000) }), {}),
  retention: { daily: settings.retention.daily, weekly: settings.retention.weekly, monthly: settings.retention.monthly, pre_update: settings.retention.pre_update },
  calendar: settings.calendar, schedule_enabled: settings.schedule_enabled, deletion_enabled: settings.deletion_enabled });

export default class Backups extends Component {
  state = { tab: 'overview', view: null, unavailable: false, busy: false, error: '', message: '', password: '',
    confirm: null, settings: null, modified: false, settingsPreview: '', clientId: '', appSecret: '', account: '',
    selected: null, selectedJob: null, installation: '', manifest: '', filter: 'all', search: '', fromDate: '', toDate: '', deleting: null, deleteConfirmation: '' };
  allowed = (props = this.props) => !!(props.user && props.user.admin === true && !props.loggedInImpersonate);
  componentDidMount() {
    this.alive = true;
    if (this.allowed()) this.load();
    this.timer = setInterval(() => { if (document.visibilityState!=='hidden' && this.allowed()) this.load(); }, 5000);
  }
  componentWillReceiveProps(next) {
    if (next.loggedInUID !== this.props.loggedInUID || next.loggedInCookie !== this.props.loggedInCookie || next.loggedInImpersonate !== this.props.loggedInImpersonate) {
      this.grant = null; this.generation = (this.generation || 0) + 1;
      this.setState({ view: null, confirm: null, password: '', appSecret: '' });
    }
  }
  componentWillUnmount() { this.alive = false; clearInterval(this.timer); this.grant = null; }
  load = async () => {
    if (this.loading || !this.allowed()) return;
    this.loading = true; const generation = this.generation || 0;
    try {
      const { data } = await axios.get('/api/admin/backups?disablenotify=true');
      if (this.alive && generation === (this.generation || 0)) this.setState(state => ({ view: data, unavailable: false,
        settings: state.modified ? state.settings : initialSettings(data.settings) }));
    } catch (error) { if (this.alive) this.setState({ unavailable: true }); }
    finally { this.loading = false; }
  }
  post = (action, payload) => axios.post('/api/admin/backups/actions/' + action, payload,
    { headers: { 'X-Backup-Action': '1' } });
  action = async (action, payload = {}) => {
    if (!this.allowed() || this.state.busy || this.state.unavailable) return;
    if (!this.grant || this.grant.expires < Date.now()) {
      this.setState({ confirm: { action, payload }, password: '', error: '' }); return;
    }
    this.setState({ busy: true, error: '', message: '' });
    try {
      const { data } = await this.post(action, { ...payload, grant: this.grant.token });
      if (!this.alive) return;
      if (action === 'oauth-begin') {
        if (!data.url.startsWith('https://my.pcloud.com/oauth2/authorize?')) throw new Error('Unexpected pCloud approval address');
        window.location.assign(data.url); return;
      }
      const update = { message: data.id ? 'Job queued. Follow its progress in Jobs & history.' : 'Saved.', selectedJob: data.id || this.state.selectedJob };
      if (action === 'settings-preview') update.settingsPreview = data.id;
      if (action === 'settings-save') update.modified = false;
      if (action === 'delete-backup') { update.deleting = null; update.deleteConfirmation = ''; }
      if (action === 'app-credentials') { update.appSecret = ''; update.message = 'App credentials saved privately on the host.'; }
      if (data.id) update.tab = 'jobs';
      this.setState(update); await this.load();
    } catch (error) {
      if (error.response && error.response.data && /password|session|expired/i.test(error.response.data.description || '')) this.grant = null;
      if (this.alive) this.setState({ error: (error.response && error.response.data && (error.response.data.description || error.response.data.title)) || error.message || 'Backup action failed.' });
    } finally { if (this.alive) this.setState({ busy: false, appSecret: action === 'app-credentials' ? '' : this.state.appSecret }); }
  }
  confirmPassword = async event => {
    event.preventDefault();
    const pending = this.state.confirm;
    this.setState({ busy: true, error: '' });
    try {
      const { data } = await this.post('reauth', { password: this.state.password });
      this.grant = { token: data.grant, expires: Date.now() + data.expires_in * 1000 - 1000 };
      this.setState({ confirm: null, password: '', busy: false }, () => this.action(pending.action, pending.payload));
    } catch (error) {
      this.setState({ password: '', busy: false, error: (error.response && error.response.data && error.response.data.description) || 'Password confirmation failed.' });
    }
  }
  job = (operation, payload = {}) => this.action(operation, { ...payload, request_id: requestId() });
  updateSetting = (key, value) => this.setState(state => ({ settings: { ...state.settings, [key]: value }, modified: true, settingsPreview: '' }));
  settingField = (group, key, value) => this.setState(state => ({ settings: { ...state.settings,
    [group]: { ...state.settings[group], [key]: value } }, modified: true, settingsPreview: '' }));
  button(text, action, payload, job = false, extraDisabled = false) {
    const view = this.state.view;
    return <Button disabled={this.state.busy || this.state.unavailable || !view || !view.eligible || extraDisabled}
      onClick={() => job ? this.job(action, payload) : this.action(action, payload)}>{text}</Button>;
  }
  overview(view) {
    return <div>
      <h3>Backup health</h3>
      <p>Environment: <strong>{view.environment}</strong>. Last verified: {date(view.health && view.health.last_verified_at)}.</p>
      <p>Backup schedule: <strong>{view.settings && view.settings.schedule_enabled ? view.settings.calendar : 'Disabled'}</strong>. Next run: {view.next_run || 'Not scheduled'}. Local free space: {gb(view.local_free_bytes)}.</p>
      <p>{view.eligible ? 'Production backup actions are managed by the host service.' : 'Browser backup controls are unavailable here. Dev/test backups require an explicit interactive terminal command; no dev schedule is installed.'}</p>
      {Object.keys(view.inventory.usage || {}).map(kind => <p key={kind}>{label(kind)} storage: {gb(view.inventory.usage[kind])} / {gb(view.settings && view.settings.budgets[kind])}.</p>)}
      <div className="backup-actions">
        {this.button('Back up now', 'backup', { kind: 'nightly' }, true, !view.settings)}
        {this.button('Refresh pCloud inventory', 'inventory-refresh', {}, true, !view.connection.connected)}
        {this.button('Create recovery kit', 'recovery-kit', {}, true, !view.settings)}
        {this.button('Pause scheduled backups', 'pause-schedule', {}, false, !view.settings || !view.settings.schedule_enabled)}
      </div>
      <h4>Activation checks</h4>
      <ul>{Object.keys(view.readiness).map(key => <li key={key}>{label(key.replace(/_/g, '-'))}: {view.readiness[key] ? 'Passed' : 'Pending operator review'}</li>)}</ul>
      <p>The recovery key must also be held independently of this server. A server outage requires the separate recovery kit and CLI.</p>
      <h3>Notifications</h3>
      {view.notices.length ? view.notices.map(notice => <Alert key={notice.id} bsStyle={notice.level}>
        {notice.message} {notice.acknowledged ? <small>Acknowledged; still unresolved.</small> :
          <Button bsSize="xsmall" onClick={async () => { await this.post('acknowledge', { notice_id: notice.id }); this.load(); }}>Acknowledge</Button>}
      </Alert>) : <p>No unresolved notifications reported. Inventory refreshed: {date(view.inventory.refreshed_at)}.</p>}
    </div>;
  }
  connection(view) {
    const connection = view.connection;
    return <div><h3>pCloud connection</h3>
      <p>{connection.connected ? 'Configured account ' + connection.uid + ' (' + connection.hostname + ').' : 'Not connected.'}</p>
      <p>Last connection check: {connection.last_test ? (connection.last_test.ok ? 'Passed — ' : 'Failed — ') + date(connection.last_test.tested_at) : 'Not checked by this dashboard yet'}.</p>
      <p>Saved secrets are held by the host service. They are never returned to this page. Dev and production must use separate app credentials.</p>
      <FormGroup><ControlLabel>pCloud app ID</ControlLabel><FormControl value={this.state.clientId} autoComplete="off" onChange={e => this.setState({ clientId: e.target.value })} /></FormGroup>
      <FormGroup><ControlLabel>App secret — write only</ControlLabel><FormControl type="password" value={this.state.appSecret} autoComplete="new-password" onChange={e => this.setState({ appSecret: e.target.value })} /></FormGroup>
      {this.button('Save app credentials', 'app-credentials', { client_id: this.state.clientId, client_secret: this.state.appSecret }, false, !this.state.clientId || !this.state.appSecret)}
      <p>Register this exact HTTPS callback in your pCloud app: <code>{connection.callback_url || 'Available after production enrolment'}</code></p>
      <div className="backup-actions">{this.button(connection.connected ? 'Reconnect to pCloud' : 'Connect to pCloud', 'oauth-begin', {}, false, !connection.app_configured)}
        {this.button('Test connection', 'connection-test', {}, true, !connection.connected)}
        {this.button('Disconnect', 'disconnect', { confirm: this.state.account }, false, this.state.account !== 'DISCONNECT' || !connection.connected)}</div>
      {connection.pending && <Alert bsStyle="info"><p>Approval received for account <strong>{connection.pending.uid}</strong> ({connection.pending.hostname}). Confirm the account before changing the active connection.</p>
        <FormControl value={this.state.account} placeholder="Type the account number" onChange={e => this.setState({ account: e.target.value })} />
        {this.button('Confirm approved connection', 'oauth-confirm', { pending_id: connection.pending.pending_id, confirm_account: this.state.account }, false, this.state.account !== String(connection.pending.uid))}</Alert>}
      {!connection.pending && <FormGroup><ControlLabel>Type DISCONNECT to confirm a local disconnection</ControlLabel><FormControl value={this.state.account} onChange={e => this.setState({ account: e.target.value })} /></FormGroup>}
      <p>Disconnecting pauses nightly backups and removes the active host credential. It does not delete cloud backups or revoke the app at pCloud; app access can also be revoked in your pCloud account.</p>
      {this.button('Set up encrypted backup repositories', 'initialise', {}, true, !connection.connected || !!(view.settings && Object.keys(view.readiness).every(k => view.readiness[k])))}
      <p>Remove old project .env app credentials only after this replacement connection has passed its upload/readback check.</p>
    </div>;
  }
  inventory(view) {
    return <div><h3>pCloud recovery points</h3><p>Last refreshed: {date(view.inventory.refreshed_at)}. Refresh explicitly to check current provider contents.</p>
      <FormControl componentClass={AlphabeticalSelect} value={this.state.filter} onChange={e => this.setState({ filter: e.target.value })}>
        {['all','nightly','pre-update','legacy'].map(k => <option key={k} value={k}>{label(k)}</option>)}</FormControl>
      <FormGroup><ControlLabel>Search name, snapshot or application commit</ControlLabel><FormControl value={this.state.search} onChange={e => this.setState({ search: e.target.value })} /></FormGroup>
      <FormGroup><ControlLabel>Captured on or after (UTC)</ControlLabel><FormControl type="date" value={this.state.fromDate} onChange={e => this.setState({ fromDate: e.target.value })} /></FormGroup>
      <FormGroup><ControlLabel>Captured on or before (UTC)</ControlLabel><FormControl type="date" value={this.state.toDate} onChange={e => this.setState({ toDate: e.target.value })} /></FormGroup>
      <Table responsive striped><thead><tr><th>Type / captured</th><th>Recovery point</th><th>Verification</th><th>Logical size</th><th>Actions</th></tr></thead><tbody>
        {view.inventory.items.filter(x => (this.state.filter === 'all' || x.kind === this.state.filter) &&
          JSON.stringify([x.name,x.snapshot,x.commit]).toLowerCase().includes(this.state.search.toLowerCase()) &&
          (!this.state.fromDate || (x.time && x.time.slice(0,10) >= this.state.fromDate)) &&
          (!this.state.toDate || (x.time && x.time.slice(0,10) <= this.state.toDate))).map(item => <tr key={item.kind + item.snapshot}>
          <td>{label(item.kind)}<br />{date(item.time)}</td><td><code>{item.snapshot}</code><br />{item.name}<br />{item.commit && 'Commit ' + item.commit.slice(0, 12)}</td>
          <td>{item.verified ? 'Upload/integrity verified' : 'Not verified by this service'}<br />{item.protected && 'Protected'}</td><td>{gb(item.logical_bytes)}</td>
          <td><div className="backup-actions">{this.button('Verify', 'verify', { kind: item.kind, snapshot: item.snapshot }, true)}
            {this.button('Test restore', 'test-restore', { kind: item.kind, snapshot: item.snapshot }, true)}
            {item.kind !== 'legacy' && this.button(item.manual_protected ? 'Remove protection' : 'Protect', item.manual_protected ? 'unpin' : 'pin', { kind: item.kind, snapshot: item.snapshot })}
            {item.release_protected && <span>Protected by an active release</span>}</div></td>
        </tr>)}
      </tbody></Table><p>Logical sizes are not additive physical storage usage. Shared backup objects are removed only through verified retention cleanup.</p>
      <FormControl componentClass="select" value={this.state.deleting ? this.state.deleting.snapshot : ''} onChange={e => this.setState({ deleting: view.inventory.items.find(x => x.snapshot === e.target.value) || null, deleteConfirmation: '' })}>
        <option value="">Select an encrypted recovery point for deletion review</option>
        {view.inventory.items.filter(x => x.kind !== 'legacy').map(x => <option key={x.snapshot} value={x.snapshot}>{label(x.kind)} — {date(x.time)} — {x.snapshot.slice(0,12)}</option>)}
      </FormControl>
      {this.state.deleting && <Alert bsStyle="warning"><p>Only policy-eligible, unprotected snapshots can be deleted. Type the full snapshot identity: <code>{this.state.deleting.snapshot}</code></p>
        <FormControl value={this.state.deleteConfirmation} onChange={e => this.setState({ deleteConfirmation: e.target.value })} />
        {this.button('Delete eligible recovery point', 'delete-backup', { kind: this.state.deleting.kind, snapshot: this.state.deleting.snapshot, confirm_snapshot: this.state.deleteConfirmation }, true,
          this.state.deleteConfirmation !== this.state.deleting.snapshot || !view.settings || !view.settings.deletion_enabled)}</Alert>}
      <div className="backup-actions">{this.button('Refresh inventory', 'inventory-refresh', {}, true)}
        {this.button('Preview nightly cleanup', 'cleanup-preview', { kind: 'nightly' }, true, !view.settings)}
        {this.button('Preview pre-update cleanup', 'cleanup-preview', { kind: 'pre-update' }, true, !view.settings)}</div>
    </div>;
  }
  settings(view) {
    const settings = this.state.settings;
    if (!settings) return <p>Connect pCloud and set up the encrypted repositories first.</p>;
    const preview = view.jobs.find(j => j.id === this.state.settingsPreview && j.phase === 'complete');
    return <div><h3>Schedule and storage</h3>
      <FormGroup><ControlLabel>Schedule — daily HH:MM Timezone, or weekly e.g. Mon HH:MM Timezone</ControlLabel>
        <FormControl value={settings.calendar} onChange={e => this.updateSetting('calendar', e.target.value)} /></FormGroup>
      <Checkbox checked={settings.schedule_enabled} onChange={e => this.updateSetting('schedule_enabled', e.target.checked)}>Enable scheduled production backups</Checkbox>
      {Object.keys(settings.budgets_gb).map(kind => <FormGroup key={kind}><ControlLabel>{label(kind)} allowance — GB (decimal)</ControlLabel>
        <FormControl type="number" min="0.001" step="0.001" value={settings.budgets_gb[kind]} onChange={e => this.settingField('budgets_gb', kind, e.target.value)} /></FormGroup>)}
      {Object.keys(settings.retention).map(key => <FormGroup key={key}><ControlLabel>{key === 'pre_update' ? 'Pre-update copies to keep' : 'Nightly ' + key + ' recovery points'}</ControlLabel>
        <FormControl type="number" min="0" value={settings.retention[key]} onChange={e => this.settingField('retention', key, parseInt(e.target.value, 10))} /></FormGroup>)}
      <Checkbox checked={settings.deletion_enabled} onChange={e => this.updateSetting('deletion_enabled', e.target.checked)}>Enable reviewed retention cleanup after verified backups</Checkbox>
      <p>Lowering a budget never silently deletes backups. Protected recovery points and minimum safe retention take priority; capacity conflicts need review.</p>
      <div className="backup-actions">{this.button('Preview these settings', 'settings-preview', { revision: view.settings.revision, settings }, true)}
        {this.button('Apply previewed settings', 'settings-save', { revision: view.settings.revision, settings, preview_job: this.state.settingsPreview }, false, !preview)}</div>
      {preview && <pre className="backup-result">{JSON.stringify(preview.result, null, 2)}</pre>}
    </div>;
  }
  history(view) {
    return <div><h3>Jobs & history</h3><p>Confirmed jobs run on the host and survive closing this page. Do not resubmit an interrupted restore blindly.</p>
      <Table responsive striped><thead><tr><th>Started</th><th>Operation</th><th>State</th><th>Result / actions</th></tr></thead><tbody>
        {view.jobs.map(job => <tr key={job.id}><td>{date(job.created_at)}</td><td>{label(job.operation)}<br /><code>{job.id}</code></td><td>{label(job.phase)}</td><td>
          {job.message && <Alert bsStyle="warning">{job.message}</Alert>}
          {job.result && <details><summary title="Expand or collapse this section">Details</summary><pre className="backup-result">{JSON.stringify(job.result, null, 2)}</pre></details>}
          {['queued','waiting_for_lock','waiting_for_maintenance'].includes(job.phase) && this.button('Cancel waiting job', 'cancel-job', { job_id: job.id })}
          {job.phase === 'complete' && job.operation === 'test-restore' && this.button('Prepare production recovery plan', 'restore-plan', { test_job: job.id }, true)}
          {job.phase === 'complete' && job.operation === 'cleanup-preview' && this.button('Apply this cleanup plan', 'cleanup-apply', { preview_job: job.id, approval: job.result.approval_sha256 }, true, !view.settings || !view.settings.deletion_enabled)}
          {job.phase === 'complete' && job.operation === 'restore-plan' && <Button onClick={() => this.setState({ selected: job, tab: 'restore', installation: '', manifest: '' })}>Review production recovery</Button>}
        </td></tr>)}
      </tbody></Table><h4>Administrator audit</h4><Table responsive><thead><tr><th>Time</th><th>Administrator</th><th>Action</th><th>Outcome</th></tr></thead><tbody>
        {(view.audit || []).slice().reverse().map((entry, index) => <tr key={index}><td>{date(entry.at)}</td><td>{entry.actor}</td><td>{label(entry.action)}</td><td>{entry.outcome}</td></tr>)}
      </tbody></Table></div>;
  }
  restore(view) {
    const job = this.state.selected;
    return <div><h3>Production recovery</h3><Alert bsStyle="warning">Restoring can lose changes made after the selected backup. Email already delivered cannot be undone. Test a recovery point first from the Backups tab.</Alert>
      <p>The host service restores into new private storage. Public access, senders, schedulers and Redis replay remain disabled until separately reviewed. Retain the recovery-kit/SSH route before starting; the web application may become unavailable during maintenance.</p>
      {!job ? <p>After a successful test restore, select “Prepare production recovery plan” in Jobs & history.</p> : <div>
        <pre className="backup-result">{JSON.stringify(job.result, null, 2)}</pre>
        <p>Queue the recovery job first, then follow the reviewed SSH maintenance instructions to close writes and stop the existing runtime. The job waits up to an hour for that handoff and never force-stops services. Private storage recovery does not switch the live application to the restored data.</p>
        <FormGroup><ControlLabel>Type target installation: {view.installation_id}</ControlLabel><FormControl value={this.state.installation} onChange={e => this.setState({ installation: e.target.value })} /></FormGroup>
        <FormGroup><ControlLabel>Type selected manifest: {job.result.manifest_sha256}</ControlLabel><FormControl value={this.state.manifest} onChange={e => this.setState({ manifest: e.target.value })} /></FormGroup>
        {this.button('Confirm private storage recovery', 'restore-storage', { plan_job: job.id, confirm_installation: this.state.installation, confirm_manifest: this.state.manifest }, true,
          this.state.installation !== view.installation_id || this.state.manifest !== job.result.manifest_sha256)}
      </div>}
    </div>;
  }
  render() {
    if (!this.allowed()) return <Alert bsStyle="danger">Platform administrator access is required.</Alert>;
    const view = this.state.view;
    const tabs = { overview: 'Overview & notifications', backups: 'Backups', connection: 'pCloud connection', settings: 'Schedule & limits', jobs: 'Jobs & history', restore: 'Restore' };
    return <div><MenuNavbar {...this.props} isAdmin={true} /><TitlePage title="Backups & Restore" />
      <main className="backup-dashboard">
        {this.state.unavailable && <Alert bsStyle="warning">The host backup service could not be reached. Displayed information may be stale; controls are disabled. Check host setup or its private journal.</Alert>}
        {this.state.error && <Alert bsStyle="danger">{this.state.error}</Alert>}{this.state.message && <Alert bsStyle="success">{this.state.message}</Alert>}
        <Nav bsStyle="tabs" activeKey={this.state.tab} onSelect={tab => this.setState({ tab })}>{Object.keys(tabs).map(tab => <NavItem key={tab} eventKey={tab}>{tabs[tab]}</NavItem>)}</Nav>
        {!view ? <p>{this.state.unavailable ? 'Backup management is unavailable until the host broker is installed and connected.' : 'Loading backup service…'}</p> :
          <section className="backup-panel">{({ overview: () => this.overview(view), backups: () => this.inventory(view), connection: () => this.connection(view), settings: () => this.settings(view), jobs: () => this.history(view), restore: () => this.restore(view) })[this.state.tab]()}</section>}
      </main>
      <Modal show={!!this.state.confirm} onHide={() => !this.state.busy && this.setState({ confirm: null, password: '' })}>
        <Modal.Header closeButton><Modal.Title>Confirm administrator access</Modal.Title></Modal.Header>
        <form onSubmit={this.confirmPassword}><Modal.Body><p>Enter your current admin password to authorise backup-management actions for five minutes.</p>
          {this.state.error && <Alert bsStyle="danger">{this.state.error}</Alert>}
          <FormControl type="password" autoComplete="current-password" value={this.state.password} onChange={e => this.setState({ password: e.target.value })} /></Modal.Body>
          <Modal.Footer><Button disabled={this.state.busy || !this.state.password} type="submit">Confirm</Button></Modal.Footer></form>
      </Modal>
    </div>;
  }
}
