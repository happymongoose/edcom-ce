import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import axios from 'axios';
import update from 'immutability-helper';
import SegmentEditor from './SegmentEditor';
import checkSegment from '../utils/check-segment';

jest.mock('axios', () => ({get: jest.fn()}));
jest.mock('react-select2-wrapper', () => () => null);
let container;
const tick = () => new Promise(resolve => setTimeout(resolve, 0));
beforeEach(() => {
  container = document.createElement('div'); document.body.appendChild(container);
  axios.get.mockImplementation(url => Promise.resolve({data: url.indexOf('automations') >= 0 ? [{id: 'a', name: 'Automation A'}] : [{id: 'f', name: 'Funnel F'}]}));
});
afterEach(() => {ReactDOM.unmountComponentAtNode(container); document.body.removeChild(container);});
function mount() {
  class Page extends React.Component {
    state = {data: {operator: 'and', parts: [], subset: false}};
    render() {return <SegmentEditor ref={value => {this.editor = value;}} data={this.state.data}
      lists={[]} segments={[]} campaigns={[]} fields={[]}
      update={(spec, cb) => this.setState(previous => ({data: update(previous.data, spec)}), cb)}/>;}
  }
  return ReactDOM.render(<Page/>, container);
}
const select = label => container.querySelector('[aria-label="' + label + '"]');
const change = (label, value) => TestUtils.Simulate.change(select(label), {target: {value}});
it('offers all eight rules, requires a target, resets it on scope change, and preserves saved values', async () => {
  const owner = mount(); owner.editor.newRuleClick('JourneyEngagement'); await tick();
  expect(checkSegment(owner.state.data)).toBe(false);
  for (const scope of ['automation', 'funnel']) {
    change('Journey type', scope);
    expect(checkSegment(owner.state.data)).toBe(false);
    change('Automation or legacy funnel', scope === 'automation' ? 'a' : 'f');
    for (const action of ['opened', 'not_opened', 'clicked', 'not_clicked']) {
      change('Journey engagement condition', action);
      expect(checkSegment(owner.state.data)).toBe(true);
      const saved = JSON.parse(JSON.stringify(owner.state.data)); owner.setState({data: saved});
      expect(saved.parts[0]).toEqual({id: saved.parts[0].id, type: 'JourneyEngagement', action, scope, journey_id: scope === 'automation' ? 'a' : 'f', addl: []});
      expect(select('Journey engagement condition').value).toBe(action);
      expect(select('Automation or legacy funnel').value).toBe(scope === 'automation' ? 'a' : 'f');
    }
  }
});
it('shows failed target loading and allows a retry', async () => {
  axios.get.mockImplementation(() => Promise.reject(new Error('offline')));
  const owner = mount(); owner.editor.newRuleClick('JourneyEngagement'); await tick();
  expect(container.querySelector('[role="alert"]').textContent).toContain('Unable to load journeys');
  axios.get.mockImplementation(() => Promise.resolve({data: []}));
  TestUtils.Simulate.click(container.querySelector('[role="alert"] button')); await tick();
  expect(container.querySelector('[role="alert"]')).toBe(null);
});
