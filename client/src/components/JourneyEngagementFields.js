import React, {Component} from 'react';
import axios from 'axios';
import AlphabeticalSelect from './AlphabeticalSelect';

export async function loadJourneyEngagementTargets() {
  const [automations, funnels] = await Promise.all([
    axios.get('/api/automations?archived=all'), axios.get('/api/funnels'),
  ]);
  return {automations: automations.data, funnels: funnels.data};
}

export function journeyEngagementError(rule) {
  return !['opened', 'not_opened', 'clicked', 'not_clicked'].includes(rule.action) ||
    !['automation', 'funnel'].includes(rule.scope) || typeof rule.journey_id !== 'string' ||
    !rule.journey_id.trim() || rule.journey_id.length > 64 ? 'Choose an engagement condition and an automation or legacy funnel.' : '';
}

export function journeyEngagementSummary(rule, targets) {
  const choices = (targets && (rule.scope === 'funnel' ? targets.funnels : targets.automations)) || [];
  const target = choices.find(item => item.id === rule.journey_id);
  const action = {opened: 'Has opened', not_opened: 'Has not opened', clicked: 'Has clicked', not_clicked: 'Has not clicked'}[rule.action] || 'Check';
  return action + ' any email in ' + (rule.scope === 'funnel' ? 'legacy funnel' : 'automation') + ': ' +
    (target ? target.name || target.id : rule.journey_id ? 'Selected journey unavailable' : 'No journey selected') + ' (all history)';
}

export default class JourneyEngagementFields extends Component {
  state = {automations: [], funnels: [], loading: true, error: false};
  componentDidMount() {this.load();}
  componentWillUnmount() {this.disposed = true;}
  load = async () => {
    this.setState({loading: true, error: false});
    try {
      const targets = await loadJourneyEngagementTargets();
      if (!this.disposed) this.setState({...targets, loading: false});
    } catch (error) {
      if (!this.disposed) this.setState({error: true, loading: false});
    }
  }
  change = (id, value) => this.props.onChange({target: {id, value}});
  render() {
    const {part} = this.props;
    const targets = part.scope === 'funnel' ? this.state.funnels : this.state.automations;
    return <div className="form-inline">
      <label>Pass if contact </label>{' '}
      <select className="form-control" aria-label="Journey engagement condition" value={part.action}
        onChange={event => this.change('action', event.target.value)}>
        <option value="opened">Has opened any email</option>
        <option value="not_opened">Has not opened any email</option>
        <option value="clicked">Has clicked any email</option>
        <option value="not_clicked">Has not clicked any email</option>
      </select>{' in '}
      <select className="form-control" aria-label="Journey type" value={part.scope}
        onChange={event => {
          if (this.props.onScopeChange) this.props.onScopeChange(event.target.value);
          else this.props.onChange({target: {id: 'scope', value: event.target.value}}, () => this.change('journey_id', ''));
        }}>
        <option value="automation">automation</option>
        <option value="funnel">legacy funnel</option>
      </select>{' '}
      <AlphabeticalSelect className="form-control" aria-label="Automation or legacy funnel" value={part.journey_id}
        required disabled={this.state.loading || this.state.error}
        onChange={event => this.change('journey_id', event.target.value)}>
        <option value="">{this.state.loading ? 'Loading…' : 'Choose…'}</option>
        {part.journey_id && !targets.some(item => item.id === part.journey_id) &&
          <option value={part.journey_id}>Unavailable ({part.journey_id})</option>}
        {targets.map(item => <option key={item.id} value={item.id}>{item.name || item.id}{item.archived_at ? ' (archived)' : ''}</option>)}
      </AlphabeticalSelect>
      {this.state.error && <span role="alert"> Unable to load journeys. <button type="button" onClick={this.load}>Retry</button></span>}
      <p className="help-block">Uses recorded activity at any time. “Has not” includes contacts with no matching activity.</p>
    </div>;
  }
}
