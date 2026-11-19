import React, { Component } from 'react';
import { Link } from 'react-router-dom';
import axios from 'axios';
import { isAdministration } from '../utils/workspaceNavigation';

export default class WorkspaceOverview extends Component {
  state = {loading: true, data: null, error: false};
  componentDidMount() { this.alive = true; this.load(); }
  componentWillUnmount() { this.alive = false; this.generation++; }
  componentWillReceiveProps(next) {
    if (next.loggedInImpersonate !== this.props.loggedInImpersonate) this.load();
  }
  generation = 0;
  load = async () => {
    const generation = ++this.generation;
    this.setState({loading:true, error:false, data:null});
    try {
      const data = (await axios.get('/api/workspace/overview')).data;
      if (this.alive && generation === this.generation) this.setState({data, loading:false});
    } catch (e) {
      if (this.alive && generation === this.generation) this.setState({error:true, loading:false});
    }
  };
  render() {
    const {loading, error, data} = this.state, admin = isAdministration(this.props);
    const setup=data && (data.setup || {domain_verified:false,audience_added:!!data.list_count,email_created:!!(data.emails || []).length});
    const steps=setup?[['Verify a sending domain','/customdomains',setup.domain_verified],['Add your first audience','/contacts',setup.audience_added],['Create an email','/broadcasts/settings?id=new',setup.email_created]]:[];
    return <div className="ed-page">
      <div className="ed-page-heading"><div><h1>{admin ? 'Administration' : 'Overview'}</h1><p>{admin ? 'Manage customers and inspect delivery evidence.' : 'Pick up where you left off, or start something new.'}</p></div><Link className="btn btn-primary" to={admin ? '/customers' : '/broadcasts/settings?id=new'}>{admin ? 'View customers' : 'Create email'}</Link></div>
      {loading && <p role="status">Loading your workspace…</p>}
      {error && <section className="ed-surface" role="alert"><h2>Your workspace could not be loaded</h2><p>Please retry. An unavailable result does not mean your records are empty.</p><button className="btn btn-default" onClick={this.load}>Retry</button></section>}
      {data && admin && <div className="ed-card-grid"><section className="ed-surface"><h2>Customers</h2><p>{data.customers} customer accounts in your administration workspace.</p><Link to="/customers">Manage customers →</Link></section><section className="ed-surface"><h2>Sending health</h2><p>Inspect current findings, the time they were checked and the evidence behind them.</p><Link to="/deliverability">View sending health →</Link></section><section className="ed-surface"><h2>Domain throttles</h2><p>Set receiving-domain limits shared by all customers and sending routes.</p><Link to="/domainthrottles">Manage domain throttles →</Link></section><section className="ed-surface"><h2>Recovery</h2><p>Backup completion, independent restore and full host recovery are separate checks.</p><Link to="/backups">Review backups and recovery →</Link></section></div>}
      {data && !admin && <div>
        {data.sending_summary && <section className="ed-surface"><h2>Sending summary</h2><p>{data.sending_summary.period} · {data.sending_summary.broadcasts_started} broadcasts started. Delivery and engagement details are available in Reports.</p></section>}
        <section className="ed-surface"><h2>Recent emails</h2>{!data.emails.length ? <p>No emails yet. Create your first draft when you are ready.</p> : data.emails.map(email => <Link className="ed-directory-link" key={email.id} to={(email.status === 'Sent' ? '/broadcasts/summary?id=' : '/broadcasts/template?id=') + encodeURIComponent(email.id)}><span>{email.name}</span><span>{email.status}</span></Link>)}<Link className="ed-directory-link" to="/workspace/emails">View all emails →</Link></section>
        <div className="ed-card-grid"><section className="ed-surface"><h2>Automations</h2>{!data.automations.length ? <p>No journeys yet. Start with a draft; publication is a separate action.</p> : data.automations.map(item=><Link className="ed-directory-link" key={item.id} to={'/automations/'+encodeURIComponent(item.id)}><span>{item.name}</span><span>{item.status}</span></Link>)}<Link className="ed-directory-link" to="/automations">View automations →</Link></section><section className="ed-surface"><h2>Set up your workspace</h2><p>Complete the essentials at your own pace. Advanced setup does not block ordinary work.</p>{steps.filter(step=>!step[2]).map(step=><Link key={step[0]} className="ed-directory-link" to={step[1]}>{step[0]} →</Link>)}{steps.some(step=>step[2]) && <details><summary title="Expand or collapse this section">Completed setup ({steps.filter(step=>step[2]).length})</summary>{steps.filter(step=>step[2]).map(step=><p key={step[0]}>✓ {step[0]}</p>)}</details>}<Link className="ed-directory-link" to="/workspace/settings">Workspace settings →</Link></section></div>
      </div>}
    </div>;
  }
}
