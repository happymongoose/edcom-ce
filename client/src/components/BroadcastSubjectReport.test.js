import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import axios from 'axios';
import BroadcastSubjectReport, {rate} from './BroadcastSubjectReport';
jest.mock('axios', () => ({get:jest.fn(),post:jest.fn()}));

let root, report;
const stats = [{id:'a',subject:'First',assigned:2,accepted:0,logged:2,deliveries:0,opens:0,clicks:0,or_rate:null,ctr:null,uncertain:0,not_sent:0,skipped:0}];
const testData = {status:'observing',sample:2,remainder:3,hours:6,version:2,deadline:'2030-01-01T00:00:00Z',statistics:stats,rollout_statistics:stats,retryable_batches:[]};
const flush = () => new Promise(resolve => setTimeout(resolve, 0));
beforeEach(async () => {
  root = document.createElement('div'); document.body.appendChild(root);
  axios.get.mockImplementation(() => Promise.resolve({data:testData}));
  axios.post.mockImplementation(() => Promise.resolve({data:{result:'ok'}}));
  axios.post.mockClear();
  report = ReactDOM.render(<BroadcastSubjectReport id="test" available />, root);
  await flush();
});
afterEach(() => { ReactDOM.unmountComponentAtNode(root); root.remove(); });

test('logged messages have unavailable rates and observation duration is visible', () => {
  expect(root.textContent).toContain('(6 hours)');
  expect(root.textContent).toContain('Unavailable');
  expect(root.textContent).toContain('not confirmed delivery');
  expect(rate(null)).toBe('Unavailable');
  expect(rate(0.25)).toBe('25.00%');
});

test('manual winner requires confirmation and sends optimistic version', async () => {
  window.confirm = jest.fn(() => false);
  await report.choose(stats[0]);
  expect(axios.post).not.toHaveBeenCalled();
  window.confirm = jest.fn(() => true);
  await report.choose(stats[0]);
  expect(axios.post).toHaveBeenCalledWith('/api/broadcasts/test/subject-tests', {action:'winner',version:2,variant_id:'a'});
});

test('stale decision failure is visible and does not leave controls busy', async () => {
  window.confirm = jest.fn(() => true);
  axios.post.mockImplementation(() => Promise.reject({response:{data:{title:'Experiment changed; refresh'}}}));
  await report.choose(stats[0]);
  expect(root.querySelector('[role="alert"]').textContent).toContain('Experiment changed');
  expect(report.state.busy).toBe(false);
});

test('account pause disables winner controls while report remains readable', () => {
  ReactDOM.render(<BroadcastSubjectReport id="test" available={false} />, root);
  expect(root.textContent).toContain('Unreleased sends are held');
  const choose = Array.from(root.querySelectorAll('button')).find(b => b.textContent === 'Choose');
  expect(choose.disabled).toBe(true);
});
