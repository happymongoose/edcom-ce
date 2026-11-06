import React, { Component } from 'react';
import axios from 'axios';
import { Alert, Button, FormControl, Nav, NavItem, Table } from 'react-bootstrap';
import MenuNavbar from '../components/MenuNavbar';
import TitlePage from '../components/TitlePage';
import './Deliverability.css';

export const londonDate = value => value ? new Date(value).toLocaleString('en-GB', { timeZone: 'Europe/London' }) : 'None recorded';
const groups = { all: 'All findings', dns: 'Authentication & infrastructure', blocklists: 'Blocklists', operations: 'Delivery & suppression' };
const safeGuidance = value => typeof value === 'string' && /^(https:\/\/(www\.rfc-editor\.org|support\.google\.com|check\.spamhaus\.org|docs\.spamhaus\.com)\/)/.test(value);
export default class Deliverability extends Component {
  state = { view: null, unavailable: false, busy: false, error: '', message: '', group: 'all', reasons: {}, detail: null };
  allowed = (props = this.props) => !!(props.user && props.user.admin === true && !props.loggedInImpersonate);
  componentDidMount() {
    this.alive = true; this.generation = 0;
    if (this.allowed()) this.load();
    this.timer = setInterval(() => { if (this.allowed()) this.load(); }, 10000);
  }
  componentWillReceiveProps(next) {
    if (next.loggedInUID !== this.props.loggedInUID || next.loggedInCookie !== this.props.loggedInCookie ||
        next.loggedInImpersonate !== this.props.loggedInImpersonate || this.allowed(next) !== this.allowed()) {
      this.generation += 1; this.loading = false; this.posting = false; this.selectedRun = null;
      this.setState({ view: null, detail: null, reasons: {}, message: '', error: '', busy: false });
    }
  }
  componentWillUnmount() { this.alive = false; this.generation += 1; clearInterval(this.timer); }
  load = async () => {
    if (this.loading || !this.allowed()) return;
    this.loading = true; const generation = this.generation;
    try {
      const { data } = await axios.get('/api/admin/deliverability?disablenotify=true');
      if (this.alive && generation === this.generation) this.setState({ view: data, unavailable: false });
    } catch (error) {
      if (this.alive && generation === this.generation) this.setState({ unavailable: true });
    } finally { if (generation === this.generation) this.loading = false; }
  }
  action = async (action, payload = {}) => {
    if (!this.allowed() || this.posting || this.state.unavailable || !this.state.view || !this.state.view.configured) return;
    this.posting = true; const generation = this.generation;
    this.setState({ busy: true, error: '', message: '' });
    try {
      const { data } = await axios.post('/api/admin/deliverability/actions/' + action, payload,
        { headers: { 'X-Deliverability-Action': '1' } });
      if (!this.alive || generation !== this.generation) return;
      this.setState({ message: action === 'run' ? 'Checks queued for the next monitoring tick (within five minutes). Sending continues normally.' :
        'Acknowledged. Continuing findings remain visible until fresh evidence resolves them.' });
      if (action === 'run' && data.id) this.setState({ detail: null });
      await this.load();
    } catch (error) {
      if (this.alive && generation === this.generation) this.setState({ error:
        (error.response && error.response.data && (error.response.data.description || error.response.data.title)) || 'Monitoring action failed.' });
    } finally {
      if (generation === this.generation) {
        this.posting = false;
        if (this.alive) this.setState({ busy: false });
      }
    }
  }
  showRun = async id => {
    const generation = this.generation; this.selectedRun = id;
    try {
      const { data } = await axios.get('/api/admin/deliverability/runs/' + id + '?disablenotify=true');
      if (this.alive && generation === this.generation && this.selectedRun === id) this.setState({ detail: data });
    } catch (error) {
      if (this.alive && generation === this.generation) this.setState({ error: 'Run detail could not be loaded.' });
    }
  }
  findings(rows, incidents = [], historical = false) {
    return <div className="deliverability-findings">{rows.length ? rows.map(row => {
      const incident = incidents.find(x => x.key === row.key && !x.resolved_at);
      return <article key={row.key} className={'deliverability-finding status-' + row.status.replace(/ /g, '-')}>
        <div className="deliverability-finding-heading"><h3>{row.title}</h3><span className="deliverability-status">{row.status}</span></div>
        <p><strong>{row.asset}</strong> · {groups[row.category] || row.category} · Observed {londonDate(row.observed_at)}</p>
        {row.stale && <Alert bsStyle="warning">This observation is stale. Last observed result: {row.last_observed_status}. Request a fresh check.</Alert>}
        {row.recommendation && <p><strong>Recommended action:</strong> {row.recommendation}</p>}
        <p>Responsible: {row.responsible_party}</p>
        {safeGuidance(row.guidance_url) && <p><a href={row.guidance_url} target="_blank" rel="noopener noreferrer">Official guidance / provider review</a></p>}
        <details><summary>Evidence</summary><pre>{JSON.stringify(row.evidence, null, 2)}</pre></details>
        {incident && <p>First observed {londonDate(incident.first_observed)} · Last observed {londonDate(incident.last_observed)} · Occurrences: {incident.episode_count}</p>}
        {!historical && incident && (incident.acknowledgement ? <p className="text-muted">Acknowledged by {incident.acknowledgement.actor} at {londonDate(incident.acknowledgement.at)}: {incident.acknowledgement.reason}. Still unresolved.</p> :
          <div className="deliverability-ack">
            <FormControl aria-label={'Acknowledgement reason for ' + row.asset + ' ' + row.key} maxLength={500}
              value={this.state.reasons[row.key] || ''} placeholder="Short operational reason; do not enter credentials or recipient data"
              onChange={e => this.setState({ reasons: { ...this.state.reasons, [row.key]: e.target.value } })} />
            <Button disabled={this.state.busy || this.state.unavailable || !(this.state.reasons[row.key] || '').trim()}
              onClick={() => this.action('acknowledge', { key: row.key, reason: this.state.reasons[row.key] })}>Acknowledge</Button>
          </div>)}
      </article>;
    }) : <p>No observations have been recorded for this section yet. This does not establish healthy delivery.</p>}</div>;
  }
  render() {
    if (!this.allowed()) return <div><MenuNavbar {...this.props} /><main className="container"><Alert bsStyle="warning">Deliverability is available to system administrators outside customer impersonation.</Alert></main></div>;
    const view = this.state.view, state = (view && view.state) || {};
    const rows = (view && view.observations) || [];
    return <div><MenuNavbar {...this.props} /><main className="container deliverability-page">
      <TitlePage title="Deliverability" />
      <p>Read-only monitoring and recommendations for EDCOM and native Velocity. Times shown in Europe/London.</p>
      {this.state.unavailable && <Alert bsStyle="warning">Monitoring could not be refreshed. Displayed evidence may be stale; actions are disabled.</Alert>}
      {this.state.error && <Alert bsStyle="danger">{this.state.error}</Alert>}
      {this.state.message && <Alert bsStyle="info">{this.state.message}</Alert>}
      {!view ? <p>Loading monitoring…</p> : !view.configured ? <Alert bsStyle="warning">{view.message}</Alert> : <div>
        <Alert bsStyle={view.attention_required ? 'warning' : 'success'}>{view.attention_required ? 'Attention or additional evidence required.' : 'Current configured checks have passed.'} No inbox-placement guarantee is implied.</Alert>
        {!view.enabled && <Alert bsStyle="warning">Scheduled monitoring is disabled in server configuration.</Alert>}
        {state.scheduler_stale && <Alert bsStyle="danger">Monitoring heartbeat is missing or stale. Check the scheduler; a lack of findings does not mean healthy delivery.</Alert>}
        <dl className="deliverability-timing">
          <dt>Last scheduler heartbeat</dt><dd>{londonDate(state.last_tick_at)}</dd>
          <dt>Last attempted run</dt><dd>{londonDate(state.last_attempt_at)}</dd>
          <dt>Last successfully completed collection</dt><dd>{londonDate(state.last_successful_run_at)}</dd>
          <dt>Next work due</dt><dd>{londonDate(view.next_expected_at)}; picked up by the five-minute scheduler</dd>
        </dl>
        <p>Collection completion is separate from asset health. Partial runs retain available observations; missing checks remain explicit.</p>
        <p>Verified outbound IPs: <strong>{view.assets.ips.join(', ')}</strong>. Sender domains: {view.assets.senders.map(s => s.from_domain + ' via ' + s.mailfrom_domain).join('; ')}.</p>
        <Button bsStyle="primary" disabled={this.state.busy || this.state.unavailable || !view.enabled || !!view.pending_run}
          onClick={() => this.action('run')}>{view.pending_run ? 'Checks ' + view.pending_run.status : 'Run checks now'}</Button>
        <span className="deliverability-run-note"> Requests are deduplicated and limited to one new run per five minutes. Fresh checks resolve incidents.</span>
        <Nav bsStyle="tabs" activeKey={this.state.group} onSelect={group => this.setState({ group })}>
          {Object.keys(groups).map(group => <NavItem key={group} eventKey={group}>{groups[group]}</NavItem>)}
        </Nav>
        {this.findings(rows.filter(x => this.state.group === 'all' || x.category === this.state.group), view.incidents)}
        <h2>Check history</h2>
        <div className="table-responsive"><Table striped condensed><thead><tr><th>Requested</th><th>Started</th><th>Finished</th><th>Source</th><th>Status</th><th>Checks</th><th>Detail</th></tr></thead>
          <tbody>{view.history.map(run => <tr key={run.id}><td>{londonDate(run.requested_at)}</td><td>{londonDate(run.started_at)}</td>
            <td>{londonDate(run.finished_at)}</td><td>{run.source}</td><td>{run.status}</td><td>{run.observation_count === undefined ? 'Pending' : run.observation_count}</td>
            <td><Button bsSize="xsmall" onClick={() => this.showRun(run.id)}>View run</Button></td></tr>)}</tbody></Table></div>
        {this.state.detail && <section aria-label="Selected monitoring run"><h3>Run detail: {this.state.detail.status}</h3>
          <p>Requested {londonDate(this.state.detail.requested_at)} · Finished {londonDate(this.state.detail.finished_at)}</p>
          {this.findings(this.state.detail.observations, [], true)}</section>}
        <p className="text-muted">No automatic test sends, delisting, DNS edits, campaign changes or consent changes. Blocklist and provider coverage is limited to explicitly configured access.</p>
      </div>}
    </main></div>;
  }
}
