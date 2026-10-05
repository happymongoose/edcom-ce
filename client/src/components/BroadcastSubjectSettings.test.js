import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import BroadcastSubjectSettings, {initialSubjectTest, subjectTestReview} from './BroadcastSubjectSettings';

let root;
beforeEach(() => { root = document.createElement('div'); document.body.appendChild(root); });
afterEach(() => { ReactDOM.unmountComponentAtNode(root); root.remove(); });

test('ordinary broadcast starts off and opt-in initializes subjects', () => {
  const update = jest.fn();
  ReactDOM.render(<BroadcastSubjectSettings available data={{subject:'Original'}} update={update} />, root);
  const toggle = root.querySelector('input[type="checkbox"]');
  expect(toggle.checked).toBe(false);
  expect(root.querySelector('#broadcast-test-hours')).toBe(null);
  TestUtils.Simulate.change(toggle, {target:{checked:true}});
  expect(update.mock.calls[0][0].subject_test.$set).toEqual(initialSubjectTest('Original'));
});

test('duration is editable and turning off removes experiment configuration', () => {
  const update = jest.fn();
  const data = {subject_test:initialSubjectTest('Original')};
  ReactDOM.render(<BroadcastSubjectSettings available data={data} update={update} />, root);
  TestUtils.Simulate.change(root.querySelector('#broadcast-test-hours'), {target:{value:'6.5'}});
  expect(update.mock.calls[0][0].subject_test.$set.hours).toBe(6.5);
  TestUtils.Simulate.change(root.querySelector('input[type="checkbox"]'), {target:{checked:false}});
  expect(update.mock.calls[1][0].subject_test.$set).toEqual({enabled:false});
});

test('review distinguishes capped sample and held remainder, including full sample', () => {
  const data = {subject_test:initialSubjectTest('Original'),last_calc:{count:1250}};
  expect(subjectTestReview(data)).toContain('1,000 sample');
  expect(subjectTestReview(data)).toContain('250 recipients');
  expect(subjectTestReview(data)).toContain('24 hours');
  expect(subjectTestReview({...data,last_calc:{count:800}})).toContain('no rollout audience');
  expect(subjectTestReview({})).toBe('');
});

test('content freeze disables every control and account gate hides unused option', () => {
  ReactDOM.render(<BroadcastSubjectSettings available readOnly data={{subject_test:initialSubjectTest('A')}} update={jest.fn()} />, root);
  Array.from(root.querySelectorAll('input,select')).forEach(el => expect(el.disabled).toBe(true));
  ReactDOM.render(<BroadcastSubjectSettings available={false} data={{}} update={jest.fn()} />, root);
  expect(root.textContent).toBe('');
});
