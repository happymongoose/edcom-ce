import React, { Component } from 'react';
import axios from 'axios';
import { Alert, Button, FormControl, Nav, NavItem, Table } from 'react-bootstrap';
import MenuNavbar from '../components/MenuNavbar';
import TitlePage from '../components/TitlePage';
import './Deliverability.css';

export const londonDate = value => value ? new Date(value).toLocaleString('en-GB', { timeZone: 'Europe/London' }) : 'None recorded';
const groups = { all: 'All findings', dns: 'Sending setup', blocklists: 'Blocklists', operations: 'Server and delivery health' };
const safeGuidance = value => typeof value === 'string' && /^(https:\/\/(www\.rfc-editor\.org|support\.google\.com|check\.spamhaus\.org|docs\.spamhaus\.com|www\.spamcop\.net)\/)/.test(value);
const labels={pass:'Looks good',warning:'Needs review',failure:'Needs attention',unavailable:'Could not check',unknown:'Could not check',stale:'Check overdue','not configured':'Needs setup'};
export const findingCopy=row=>{
  const kind=(row.key || '').split(':')[0], e=row.evidence || {};
  const definitions={
    inventory:['Sending server addresses','Checks that EDCOM is using the sending servers you expect.','Ask the server administrator to compare the configured sending addresses with this list.'],
    'signing-inventory':['Sending domain coverage','Checks that email signing is covered for each configured domain.','Ask the server administrator to review the extra or missing domains before changing the monitored list.'],
    feedback:['Delivery and complaint updates','Delivery and complaint updates must reach EDCOM so contact records stay accurate.','Ask the server administrator to review the held updates. Check what happened before retrying anything.'],
    admissions:['Delivery results','Checks whether EDCOM has a clear result for messages handed to the sending server.','Ask the server administrator to check the uncertain results before sending those messages again.'],
    suppression:['Unsubscribe and complaint protection','Checks that blocked contacts stay out of marketing sends and automations.','Ask the server administrator to investigate the affected contacts and automations. Do not clear their unsubscribe or complaint status.'],
    'sender-queue':['Sending queue and delivery updates','Checks for waiting campaigns and delivery updates on the sending server. This does not measure every individual message.','Ask the server administrator to check the sending queue and its connection to EDCOM.'],
    'provider-feedback':['Complaint reports are not connected','Email providers can tell EDCOM when someone marks a message as spam. These connections still need setting up.','Ask the server administrator which provider complaint-report services are available for your sending domains.'],
    'received-authentication':['Latest received test email','Shows whether one test email passed the receiving provider’s identity checks. Other providers may give different results.','Ask the server administrator to review the received test result and repeat an authorised test after any fixes.'],
    'host-health':['Server health','Checks available disk space, memory and the services needed to keep email running.','Ask the server administrator to review the server measurements and affected services.'],
    'managed-dmarc-receiver':['Report receiving service','Checks that EDCOM can receive reports and keep them safely until they are processed.','Ask the server administrator to check the receiving service and any reports waiting or held for review. Held messages expire after seven days; messages waiting to be processed are retained.'],
    'operations-health':['Monitoring service','Checks that the monitoring process completed. Each finding below still needs its own result.','Ask the server administrator to check the monitoring process.'],
    'monitor-health':['Monitoring service','Checks that the monitoring process completed within its allowed time.','Ask the server administrator to check the monitoring process.'],
    ptr:['Sending server identity','Checks that the server address and its public name agree. Email providers use this to help recognise your server.','Ask the server hosting provider to check the server’s forward and reverse DNS records.'],
    dmarc:['Domain email protection (DMARC)','Checks the published instructions for mail that uses your domain but fails its identity checks.','Ask whoever manages DNS to review this record against your legitimate sending services before changing the policy.'],
    spf:['Allowed sending services (SPF)','Checks whether this server is allowed to send email for your domain.','Ask whoever manages DNS to check the authorised sending services. Keep every approved sending service included.'],
    'spf-baseline':['Saved sending permissions','Compares the published sending permissions with the approved record.','Ask whoever manages DNS to compare the published record with the approved sending permissions.'],
    'dkim-rotation':['Prepared signing-key upgrade','Shows the new public DNS records prepared for stronger email signatures. Existing signing keys remain active.','Add the prepared records alongside the old records. The server administrator must verify publication before switching signing.'],
    dkim:['Email signing key (DKIM)','Checks the public key providers use to verify your email signature. A received test email is needed to check the complete signature.','Ask whoever manages DNS and the sending server to check the signing key.'],
    'smtp-tls':['Incoming mail encryption','Checks whether the sending server’s incoming SMTP listener offers encryption. This does not check encryption for every outgoing email.','Ask the server administrator to review encryption on this incoming mail listener.'],
    https:['Tracking link security','Checks that email tracking links have a valid HTTPS security certificate.','Ask the server administrator to check or renew the tracking link certificate.'],
    'tracking-tls':['Tracking link security','Checks that email tracking links have a valid HTTPS security certificate.','Ask the server administrator to check or renew the tracking link certificate.'],
    'monitor-execution':['Monitoring completed','Checks whether the monitoring process finished within its time and work limits. Each delivery finding still has its own result.','Ask the server administrator to check the monitoring process.'],
    'spf-helo':['Sending server permissions','Checks whether this server is allowed to use its public name when contacting other mail servers.','Ask the DNS owner to review the sending permissions for this server name.'],
    'transactional-delays':['Transactional waiting times','Checks for messages waiting inside EDCOM and injections without a recorded result.','Check workers, sending limits and provider delays. Reconcile delivery updates before considering any retry.'],
    'delivery-trends':['Recorded delivery trends','Compares the last complete 24 hours of recorded feedback with the previous 24 hours.','Review the affected traffic and delivery errors. Missing feedback does not establish success.'],
    spamcop:['SpamCop blocklist check','Checks the configured sending address against SpamCop. This does not check Spamhaus or Inbox placement.','Review the official provider result. Failed control checks leave the listing status unknown.'],
    spamhaus:['Blocklist checks need setup','Checks are not active until access to the blocklist provider is configured.','This provider connection is deferred. The server administrator can set it up when suitable access is available.']
  };
  const item=definitions[row.key==='dkim-rotation'?'dkim-rotation':kind==='host'?'host-health':kind==='https-tls'?'https':kind];
  const copy=item?{title:item[0],why:item[1],action:row.status==='pass'?'':item[2]}:
    {title:row.title,why:'This check reports on one part of email delivery. Open the details for its exact scope.',action:row.recommendation};
  if(row.key==='dkim-rotation' && e.all_published)copy.action='The new records are published. The server administrator can now verify and switch signing using the prepared keys.';
  if(row.key==='dkim-rotation' && e.source_current===false)copy.action='The active signing settings changed after these keys were prepared. Ask the server administrator to review the plan before editing DNS.';
  if(kind==='dkim' && row.status==='warning' && e.key_bits && e.key_bits<2048)
    copy.action='Upgrade the security key used to sign your emails. The server administrator and DNS owner need to coordinate this change.';
  if((kind==='spf' || kind==='spf-baseline') && (e.all_authoritative_correct || e.evaluation_result==='pass') && row.status!=='pass')
    copy.action='The published permissions are correct, but some DNS caches still have an older copy. Allow those caches to expire before editing the record again.';
  if(kind==='managed-dmarc-receiver' && e.spool && e.spool.quarantine && e.spool.quarantine.messages)
    copy.title=e.spool.quarantine.messages+(e.spool.quarantine.messages===1?' incoming report message is':' incoming report messages are')+' held for review';
  if(kind==='spamhaus' && row.status!=='not configured') {
    copy.title='Blocklist check';
    copy.why='Checks whether the configured provider reports this server address or domain on a blocklist.';
    copy.action=row.status==='pass'?'':'Ask the server administrator to review the provider result and its official guidance. A failed lookup does not prove that the address is listed.';
  }
  if(kind==='sender-queue' && row.status==='unknown' && e.connection_waits && (e.connection_waits.issues || []).indexOf('runtime_busy')!==-1)copy.action='The sending service was busy during this check. EDCOM will try again automatically. Review it if this keeps happening.';
  copy.status=labels[row.status] || (row.status==='not applicable'?'Not applicable':'Could not check');
  if(kind==='delivery-trends' && row.status==='pass')copy.status='Data available';
  return copy;
};

export const ManualBlocklistChecks = ({ assets }) => {
  const items=[...(assets.ips || []).map(value=>({value,type:'ip'})),
    ...Array.from(new Set([...(assets.owned_domains || []),...(assets.tracking || []),
      ...(assets.senders || []).reduce((all,s)=>all.concat([s.from_domain,s.mailfrom_domain,s.helo]),[])]))
      .filter(Boolean).map(value=>({value,type:'domain'}))];
  return <section aria-label="Manual Spamhaus checks"><h3>Manual Spamhaus checks</h3>
    <p>Open Spamhaus’s own checker for an address or domain. Opening a checker does not update EDCOM’s result. Automatic Spamhaus checks need suitable provider access.</p>
    <ul>{items.map(item=><li key={item.type+item.value}><a href={'https://check.spamhaus.org/query/'+item.type+'/'+encodeURIComponent(item.value)}
      target="_blank" rel="noopener noreferrer">Check {item.value} at Spamhaus</a></li>)}</ul>
  </section>;
};

export const DeliveryTrends = ({ value }) => !value.checked_at ? <p>Delivery trends are not available. Other monitoring checks remain independent.</p> : <section aria-label="Recorded delivery trends">
  <p>Latest complete window: {londonDate(value.current_start)} to {londonDate(value.end)}. Compared with the preceding 24 hours.</p>
  <p>These are recorded feedback events. One email can have several temporary failures or deferrals. These counts do not measure Inbox placement or prove the result of messages with missing feedback.</p>
  {!value.complete && <Alert bsStyle="warning">Some data could not be included within the monitoring limits. These figures are incomplete.</Alert>}
  {(value.rows || []).length ? <div className="table-responsive"><Table striped condensed>
    <thead><tr><th>Traffic</th><th>Recipient domain / group</th><th>Sending IP</th><th>Successful events</th><th>Temporary failures</th><th>Permanent failures</th><th>Deferrals</th><th>Previous successful</th><th>Previous permanent failures</th></tr></thead>
    <tbody>{value.rows.map((row,i)=><tr key={i}><td>{row.channel}</td><td>{row.destination}<br /><small>{row.destination_kind}</small></td>
      <td>{row.sending_ip || 'Not recorded'}</td><td>{row.current.accepted}</td><td>{row.current.temporary}</td><td>{row.current.permanent}</td><td>{row.current.deferred}</td>
      <td>{row.previous.accepted}</td><td>{row.previous.permanent}</td></tr>)}</tbody>
  </Table></div> : <p>No recorded feedback in these windows. This does not establish successful delivery.</p>}
  <h4>Delivery errors mentioning blocklists</h4>
  <p>An official blocklist address appeared in a recorded delivery error. Use the provider’s checker to establish the current listing; the mention alone does not confirm one.</p>
  {(value.blocklist_references || []).length ? <Table striped condensed><thead><tr><th>Provider</th><th>Traffic</th><th>Recent events</th><th>Previous events</th></tr></thead>
    <tbody>{value.blocklist_references.map((row,i)=><tr key={i}><td>{row.provider}</td><td>{row.channel}</td><td>{row.current}</td><td>{row.previous}</td></tr>)}</tbody></Table>
    : <p>No matching references recorded. This does not establish that every blocklist is clear.</p>}
</section>;

export const waitAge = (value,count) => value===null || value===undefined ? (count?'Not available':'No waiting work') :
  value<60?'Less than a minute':Math.floor(value/60)+' min';

export const TransactionalDelays = ({value}) => !value.checked_at ? <p>Delay evidence is unavailable. This does not establish an empty queue.</p> : <section aria-label="Transactional waiting times">
  <p>Checks run automatically about every five minutes with server monitoring. Messages waiting for a recorded result may be delayed by a worker, the receiving provider or missing delivery updates.</p>
  {!value.complete && <Alert bsStyle="warning">Some ages or records could not be verified. These counts may be incomplete.</Alert>}
  <Table striped condensed><thead><tr><th>Stage</th><th>Messages</th><th>Oldest wait</th><th>Waiting at least five minutes</th><th>Age not known</th></tr></thead>
    <tbody>{[['application_queue','Waiting inside EDCOM'],['awaiting_recorded_result','No result recorded yet']].map(([key,label])=>{
      const part=value[key] || {};return <tr key={key}><td>{label}</td><td>{part.count}</td><td>{waitAge(part.oldest_age_seconds,part.count)}</td><td>{part.over_five_minutes}</td><td>{part.unknown_age}</td></tr>;
    })}</tbody></Table>
  <p>Result history covers the last seven days. These figures do not prove inbox delivery. Check what happened before retrying a message; EDCOM does not resend it from this screen.</p>
</section>;

export const NativeQueueClasses = ({value}) => !value.classes ? <p>This sender version does not report separate transactional and bulk job ages.</p> : <section aria-label="Sending server waiting jobs">
  <p>Retained send jobs, counted separately by traffic type. A job can contain many recipients; its age starts after its audience has downloaded. This does not measure every recipient's waiting time.</p>
  <Table striped condensed><thead><tr><th>Traffic</th><th>Send jobs</th><th>Oldest job</th><th>Age not known</th></tr></thead>
    <tbody>{[['transactional','Transactional'],['bulk','Bulk'],['unclassified','Type not known']].map(([key,label])=>{
      const part=value.classes[key] || {};return <tr key={key}><td>{label}</td><td>{part.spools}</td><td>{waitAge(part.oldest_age_seconds,part.spools)}</td><td>{part.unknown_age}</td></tr>;
    })}</tbody></Table>
</section>;

export const NativeConnectionWaits = ({value}) => !value ? <p>Recipient connection-wait information is not available from this sender.</p> : <section aria-label="Recipient connection waits">
  <p>Current requests waiting for a sending connection. Ages start at each connection request and reset on retry or restart; they do not show total delivery time.</p>
  {!value.complete && <Alert bsStyle="warning">Connection-wait information is incomplete or the sending service is busy. Missing counts do not mean no waiting work.</Alert>}
  <Table striped condensed><thead><tr><th>Traffic</th><th>Observed waiting requests</th><th>Oldest current wait</th><th>Age not known</th></tr></thead>
  <tbody>{[['transactional','Transactional'],['bulk','Bulk and previews']].map(([key,label])=>{const part=value[key] || {};return <tr key={key}><td>{label}</td><td>{part.waiting===null || part.waiting===undefined?'Not available':part.waiting}</td><td>{part.waiting===null || part.waiting===undefined?'Not available':waitAge(part.oldest_age_seconds,part.waiting)}</td><td>{part.unknown_age}</td></tr>;})}</tbody></Table>
</section>;

export const RecommendedActions = ({rows,incidents,onSelect}) => {
  const order={failure:0,unknown:1,unavailable:1,stale:1,warning:2};
  const pending=rows.filter(row=>order[row.status]!==undefined && findingCopy(row).action &&
    !(row.status==='warning' && incidents.some(x=>x.key===row.key && !x.resolved_at && x.acknowledgement)))
    .sort((a,b)=>order[a.status]-order[b.status] || a.key.localeCompare(b.key));
  return <section aria-label="Recommended actions"><h3>Recommended actions</h3>
    <p>Checks and this list update automatically. EDCOM leaves email settings and contact permissions unchanged.</p>
    {pending.length?<ol>{pending.slice(0,6).map(row=><li key={row.key}><strong>{row.asset}: </strong>{findingCopy(row).action}
      {' '}<Button bsSize="xsmall" onClick={()=>onSelect(row.key)}>Show finding</Button></li>)}</ol>:<p>No new action from the available findings. Acknowledged issues and services that need setup remain listed below.</p>}
    {pending.length>6 && <p>{pending.length-6} more findings need review below.</p>}
  </section>;
};

export default class Deliverability extends Component {
  state = { view: null, unavailable: false, busy: false, error: '', message: '', group: 'all', reasons: {}, detail: null };
  allowed = (props = this.props) => !!(props.user && props.user.admin === true && !props.loggedInImpersonate);
  componentDidMount() {
    this.alive = true; this.generation = 0;
    if (this.allowed()) this.load();
    this.timer = setInterval(() => { if (document.visibilityState!=='hidden' && this.allowed()) this.load(); }, 10000);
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
      const copy=findingCopy(row);
      const incident = incidents.find(x => x.key === row.key && !x.resolved_at);
      return <article key={row.key} id={(historical?'history-':'finding-')+encodeURIComponent(row.key)} tabIndex={-1} className={'deliverability-finding status-' + row.status.replace(/ /g, '-')}>
        <div className="deliverability-finding-heading"><h3>{copy.title}</h3><span className="deliverability-status">{copy.status}</span></div>
        <p><strong>{row.asset}</strong> · {groups[row.category] || row.category} · Observed {londonDate(row.observed_at)}</p>
        {row.stale && <Alert bsStyle="warning">This observation is stale. Last observed result: {row.last_observed_status}. Request a fresh check.</Alert>}
        <p>{copy.why}</p>
        {row.key==='delivery-trends' && <DeliveryTrends value={row.evidence || {}} />}
        {row.key==='transactional-delays' && <TransactionalDelays value={row.evidence || {}} />}
        {row.key==='dkim-rotation' && row.evidence && row.evidence.source_current===false && <Alert bsStyle="warning">The prepared records need review because the active signing settings have changed. No keys were switched.</Alert>}
        {row.key==='dkim-rotation' && row.evidence && row.evidence.source_current!==false && row.evidence.records && <section aria-label="Prepared DNS records"><p>{row.evidence.all_published?'The new records were found in DNS. Keep the old signing records until the changeover has been verified.':'Add each as a new TXT record. Keep the existing records.'}</p>{row.evidence.records.map(record=><div key={record.name}><h4>{record.name}</h4><pre>{record.value}</pre><p>{record.published?'Found in DNS; activation is still pending.':'Not verified in DNS yet.'}</p></div>)}</section>}
        {row.key.indexOf('sender-queue:')===0 && <NativeQueueClasses value={(row.evidence || {}).campaigns || {}} />}
        {row.key.indexOf('sender-queue:')===0 && <NativeConnectionWaits value={(row.evidence || {}).connection_waits} />}
        {copy.action && <p><strong>What to do next:</strong> {copy.action}</p>}
        <p>Responsible: {row.responsible_party}</p>
        {safeGuidance(row.guidance_url) && <p><a href={row.guidance_url} target="_blank" rel="noopener noreferrer">Official guidance / provider review</a></p>}
        <details><summary title="Expand or collapse this section">Technical details</summary><p>{row.title} · Result: {row.status}</p>{row.recommendation && <p>{row.recommendation}</p>}<pre>{JSON.stringify(row.evidence, null, 2)}</pre></details>
        {incident && <p>First observed {londonDate(incident.first_observed)} · Last observed {londonDate(incident.last_observed)} · Occurrences: {incident.episode_count}</p>}
        {!historical && incident && (incident.acknowledgement ? <p className="text-muted">Acknowledged by {incident.acknowledgement.actor} at {londonDate(incident.acknowledgement.at)}: {incident.acknowledgement.reason}. Still unresolved.</p> :
          <div className="deliverability-ack">
            <FormControl id={'deliverability-note-'+encodeURIComponent(row.key)} name={'deliverability-note-'+encodeURIComponent(row.key)} aria-label={'Acknowledgement reason for ' + row.asset + ' ' + row.key} maxLength={500}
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
      <p>Check your sending setup, server health and delivery reports. These checks suggest what needs attention; they do not change your email settings. Times shown in Europe/London.</p>
      {this.state.unavailable && <Alert bsStyle="warning">Monitoring could not be refreshed. Displayed evidence may be stale; actions are disabled.</Alert>}
      {this.state.error && <Alert bsStyle="danger">{this.state.error}</Alert>}
      {this.state.message && <Alert bsStyle="info">{this.state.message}</Alert>}
      {!view ? <p>Loading monitoring…</p> : !view.configured ? <Alert bsStyle="warning">{view.message}</Alert> : <div>
        <Alert bsStyle={view.attention_required ? 'warning' : 'success'}>{view.attention_required ? 'Some checks need attention or have not been set up yet.' : 'Current configured checks have passed.'} Passing these checks cannot guarantee that every email reaches the inbox.</Alert>
        {!view.enabled && <Alert bsStyle="warning">Scheduled monitoring is disabled in server configuration.</Alert>}
        {state.scheduler_stale && <Alert bsStyle="danger">Monitoring heartbeat is missing or stale. Check the scheduler; a lack of findings does not mean healthy delivery.</Alert>}
        <dl className="deliverability-timing">
          <dt>Monitoring last checked in</dt><dd>{londonDate(state.last_tick_at)}</dd>
          <dt>Last check started</dt><dd>{londonDate(state.last_attempt_at)}</dd>
          <dt>Last check completed</dt><dd>{londonDate(state.last_successful_run_at)}</dd>
          <dt>Next checks due</dt><dd>{londonDate(view.next_expected_at)}; picked up by the five-minute scheduler</dd>
        </dl>
        <RecommendedActions rows={rows} incidents={view.incidents || []} onSelect={key=>this.setState({group:'all'},()=>{const node=document.getElementById('finding-'+encodeURIComponent(key));if(node)node.focus();})} />
        <p>A completed check can still find a problem. If a check could not run, its result is shown as unavailable rather than healthy.</p>
        <p>Sending server addresses: <strong>{view.assets.ips.join(', ')}</strong>. Sender domains: {view.assets.senders.map(s => s.from_domain + ' via ' + s.mailfrom_domain).join('; ')}.</p>
        <Button bsStyle="primary" disabled={this.state.busy || this.state.unavailable || !view.enabled || !!view.pending_run}
          onClick={() => this.action('run')}>{view.pending_run ? 'Checks ' + view.pending_run.status : 'Run checks now'}</Button>
        <span className="deliverability-run-note"> You can request one new set of checks every five minutes. Problems stay visible until a fresh check confirms they are resolved.</span>
        <Nav bsStyle="tabs" activeKey={this.state.group} onSelect={group => this.setState({ group })}>
          {Object.keys(groups).map(group => <NavItem key={group} eventKey={group}>{groups[group]}</NavItem>)}
        </Nav>
        {(this.state.group==='all' || this.state.group==='blocklists') && <ManualBlocklistChecks assets={view.assets} />}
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
