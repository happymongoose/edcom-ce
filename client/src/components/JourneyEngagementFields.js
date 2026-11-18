import React, {Component} from 'react';
import axios from 'axios';
import AlphabeticalSelect from './AlphabeticalSelect';

export default class JourneyEngagementFields extends Component {
  state = {automations: [], funnels: [], loading: true, error: false};
  componentDidMount() {this.load();}
  componentWillUnmount() {this.disposed = true;}
  load = async () => {
    this.setState({loading: true, error: false});
    try {
      const [automations, funnels] = await Promise.all([
        axios.get('/api/automations?archived=all'), axios.get('/api/funnels'),
      ]);
      if (!this.disposed) this.setState({automations: automations.data, funnels: funnels.data, loading: false});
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
          this.props.onChange({target: {id: 'scope', value: event.target.value}}, () => this.change('journey_id', ''));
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
