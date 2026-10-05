import React, {Component} from "react";
import axios from "axios";

export const rate = value => value === null || value === undefined ? 'Unavailable' : (value * 100).toFixed(2)+'%';

export default class BroadcastSubjectReport extends Component {
  state = {test: null, error: '', busy: false};
  componentDidMount() { this.refresh(); this.timer = setInterval(this.refresh, 15000); }
  componentWillUnmount() { clearInterval(this.timer); this.unmounted = true; }
  refresh = async () => {
    try {
      const test = (await axios.get('/api/broadcasts/'+this.props.id+'/subject-tests')).data;
      if (!this.unmounted) this.setState({test, error: ''});
    } catch (e) {
      if (!this.unmounted) this.setState({error: (e.response && e.response.data && e.response.data.description) || 'Could not refresh subject test. Try Refresh.'});
    }
  }
  choose = async v => {
    if (!window.confirm('Use “'+v.subject+'” for all recipients whose send has not been committed? This winner decision cannot be changed.')) return;
    this.setState({busy: true});
    try {
      await axios.post('/api/broadcasts/'+this.props.id+'/subject-tests', {action: 'winner', version: this.state.test.version, variant_id: v.id});
      await this.refresh();
    } catch(e) {
      this.setState({error: (e.response && e.response.data && (e.response.data.description || e.response.data.title)) || 'Selection failed. Refresh and try again.'});
    } finally { if (!this.unmounted) this.setState({busy: false}); }
  }
  retry = async batch => {
    if (!window.confirm('Retry this batch that failed before any provider handoff? It will keep its assigned subject.')) return;
    this.setState({busy: true});
    try {
      await axios.post('/api/broadcasts/'+this.props.id+'/subject-tests', {action: 'retry', version: this.state.test.version, batch_id: batch});
      await this.refresh();
    } catch(e) {
      this.setState({error: (e.response && e.response.data && (e.response.data.description || e.response.data.title)) || 'Retry failed. Refresh and try again.'});
    } finally { if (!this.unmounted) this.setState({busy: false}); }
  }
  table = (rows, manual) => <div className="table-responsive"><table className="table table-striped">
    <thead><tr><th>Subject</th><th>Assigned</th><th>Handed off</th><th>Logged</th><th>Delivered</th><th>Unique opens</th><th>Unique clicks</th><th>OR</th><th>CTR</th><th>Uncertain</th><th>Not sent</th><th>Skipped</th>{manual && <th>Winner</th>}</tr></thead>
    <tbody>{rows.map(v => <tr key={v.id}><td>{v.subject}{v.id === this.state.test.winner_id ? ' (winner)' : ''}</td>
      <td>{v.assigned}</td><td>{v.accepted}</td><td>{v.logged}</td><td>{v.deliveries}</td><td>{v.opens}</td><td>{v.clicks}</td>
      <td>{rate(v.or_rate)}</td><td>{rate(v.ctr)}</td><td>{v.uncertain}</td><td>{v.not_sent}</td><td>{v.skipped}</td>
      {manual && <td><button type="button" className="btn btn-default" disabled={this.state.busy || !this.props.available} onClick={() => this.choose(v)}>Choose</button></td>}</tr>)}</tbody>
  </table></div>
  render() {
    const test = this.state.test;
    if (!test && !this.state.error) return null;
    return <div className="space50"><h3>Subject A/B test</h3>
      {this.state.error && <p className="text-danger" role="alert">{this.state.error}</p>}
      <button type="button" className="btn btn-default" onClick={this.refresh} disabled={this.state.busy}>Refresh</button>
      {test && <div><p>Status: {test.status.replace(/_/g, ' ')}.{typeof test.sample === 'number' ? ` Sample: ${test.sample}. Original remainder: ${test.remainder}.` : ' Preparing the eligible audience; all sends are held.'}</p>
        {!this.props.available && <p>Subject testing is disabled for this account. Unreleased sends are held.</p>}
        {test.deadline && <p>Observation ends: {new Date(test.deadline).toLocaleString()} ({test.hours} hours).</p>}
        {test.status === 'sampling' && <p>The remainder is held while sample sends settle. Sampling cutoff: {new Date(test.sampling_deadline).toLocaleString()}.</p>}
        {test.underfilled && <p>The sample reached its cutoff before every sample send settled. Unattempted recipients moved to the winner rollout.</p>}
        {test.status === 'failed_preparation' && <p>The audience could not be prepared. No experiment batches were handed off. Duplicate this broadcast to revise its settings and retry.</p>}
        <h4>Sample results</h4>{this.table(test.statistics, ['sampling', 'observing'].indexOf(test.status) >= 0)}
        {test.winner_id && <div><h4>Winner rollout</h4>{this.table(test.rollout_statistics, false)}</div>}
        {test.decision && <p>Decision: {test.decision.reason.replace(/_/g, ' ')} at {new Date(test.decision.at).toLocaleString()}. Decision evidence is fixed; later events update these live results.</p>}
        {test.retryable_batches && test.retryable_batches.map((batch, i) => <p key={batch}>Batch {i+1} failed before provider handoff. <button type="button" className="btn btn-default" disabled={this.state.busy || !this.props.available || test.status === 'canceled'} onClick={() => this.retry(batch)}>Retry assigned subject</button></p>)}
        <p>Handed off means accepted for dispatch, not confirmed delivery. Logged messages have no delivery denominator. Rates are observed outcomes, not statistical significance; privacy features and scanners can affect opens and clicks. Uncertain handoffs are never automatically resent.</p>
      </div>}
    </div>;
  }
}
