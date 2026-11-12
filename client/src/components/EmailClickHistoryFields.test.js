import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import update from 'immutability-helper';
import EmailClickHistoryFields, {clickHistoryWindowError, clickHistoryWindowSummary} from './EmailClickHistoryFields';
import SegmentEditor from './SegmentEditor';
import checkSegment from '../utils/check-segment';

jest.mock('react-select2-wrapper', () => () => null);
let container;
beforeEach(() => {container = document.createElement('div'); document.body.appendChild(container);});
afterEach(() => {ReactDOM.unmountComponentAtNode(container); document.body.removeChild(container);});
it('validates rolling day/month windows and renders invalid loaded data without crashing', () => {
  [null, {amount: 0, unit: 'days'}, {amount: true, unit: 'days'}, {amount: 1.5, unit: 'days'}, {amount: 121, unit: 'months'}, {amount: 28, unit: 'years'}, {amount: 28, unit: 'days', extra: 1}]
    .forEach(value => expect(clickHistoryWindowError(value)).not.toBe(''));
  expect(clickHistoryWindowError(undefined)).toBe('');
  expect(clickHistoryWindowSummary({amount: 3, unit: 'months'})).toBe('in the last 3 months');
  ReactDOM.render(<EmailClickHistoryFields id="test" value={null} onChange={() => {}}/>, container);
  expect(container.querySelector('[role="alert"]')).not.toBe(null);
});
it('adds the same click-history rule to segments and keeps its exact save/reload representation', () => {
  class Page extends React.Component {
    state = {data: {operator: 'and', parts: [], subset: false}};
    render() {return <SegmentEditor ref={value => {this.editor = value;}} data={this.state.data}
      lists={[]} segments={[]} campaigns={[]} properties={[]}
      update={spec => this.setState({data: update(this.state.data, spec)})}/>;}
  }
  const owner = ReactDOM.render(<Page/>, container);
  owner.editor.newRuleClick('MarketingClicks');
  const id = owner.state.data.parts[0].id;
  const change = (selector, value) => TestUtils.Simulate.change(container.querySelector(selector), {target: {value}});
  change('#marketing-click-action-' + id, 'not_clicked');
  change('#segment-history-' + id + '-period', '3-months');
  expect(owner.state.data.parts[0]).toEqual({id, type: 'MarketingClicks', action: 'not_clicked', lookback: {amount: 3, unit: 'months'}, addl: []});
  expect(checkSegment(owner.state.data)).toBe(true);
  const saved = JSON.parse(JSON.stringify(owner.state.data));
  owner.setState({data: saved});
  expect(container.querySelector('#segment-history-' + id + '-period').value).toBe('3-months');
  change('#segment-history-' + id + '-period', 'custom'); change('#segment-history-' + id + '-amount', '0');
  expect(checkSegment(owner.state.data)).toBe(false);
  change('#segment-history-' + id + '-period', 'any');
  expect(checkSegment(owner.state.data)).toBe(true);
  expect(JSON.parse(JSON.stringify(owner.state.data)).parts[0].lookback).toBeUndefined();
});
