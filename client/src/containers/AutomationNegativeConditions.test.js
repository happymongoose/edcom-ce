import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import $ from 'jquery';
import axios from 'axios';
import AutomationWorkflowEditor from './AutomationWorkflowEditor';
import withLoadSave from '../components/LoadSave';

require('select2')(window, $);
jest.mock('axios', () => ({get: jest.fn()}));
const tick = () => new Promise(resolve => setTimeout(resolve, 0));
const click = node => TestUtils.Simulate.click(node);
const button = (root, text) => Array.from(root.querySelectorAll('button')).find(node => node.textContent.trim() === text);
const dialog = () => document.querySelector('.modal[role="dialog"]');
const change = (id, value) => TestUtils.Simulate.change(dialog().querySelector(id==='type'?'[id^="condition-type-"]':'#' + id), {target: {id, value}});
const lists = [{id: 'list-a', name: 'Customers'}, {id: 'list-b', name: 'Paid'}];
const emails = [{id: 'email-a', name: 'Welcome'}, {id: 'email-b', name: 'Follow up'}];
let container, owner, stored;
beforeEach(() => {
  container = document.createElement('div'); document.body.appendChild(container);
  axios.get.mockReset();
  axios.get.mockImplementation(() => Promise.resolve({data: {links: []}}));
});
afterEach(() => {ReactDOM.unmountComponentAtNode(container); document.body.removeChild(container);});
async function mount(item) {
  stored = {draft: {nodes: [
    {id: 'condition', type: 'if_conditions', label: 'Check', condition: {mode: 'all', items: [item]}, yes_node_id: 'yes', no_node_id: 'no'},
    {id: 'yes', type: 'exit', label: 'Yes end'}, {id: 'no', type: 'exit', label: 'No end'},
  ]}};
  const Page = props => <AutomationWorkflowEditor automationId="automation-a" nodes={props.data.draft.nodes}
    emails={emails} lists={lists} tags={[]} update={props.update} renderNodeContactCount={() => '0 live contacts'} />;
  const Loaded = withLoadSave({extend: Page, initial: stored, get: async () => stored,
    patch: async ({data}) => {stored = JSON.parse(JSON.stringify(data)); return stored;}});
  owner = ReactDOM.render(<Loaded history={{location: {search: ''}}} match={{params: {id: 'automation-a'}}} />, container);
  await tick();
  click(container.querySelector('button.automation-condition-preview-node'));
}

['in_list', 'not_in_list'].forEach(type => it(type + ' selects multiple lists with no default, buffers, persists and shares the canonical condition', async () => {
  await mount({type, list_ids: []});
  const before = owner.state.data;
  expect(dialog().textContent).toContain(type === 'in_list' ? 'Is in any of these lists' : 'Not in any of these lists');
  expect(dialog().querySelector('#condition-list-picker').value).toBe('');
  expect(button(dialog(), 'Save step').disabled).toBe(true);
  change('condition-list-picker', 'list-a'); change('condition-list-picker', 'list-b');
  expect(owner.state.data).toBe(before);
  click(button(dialog(), 'Save step'));
  expect(owner.state.data.draft.nodes[0]).toEqual({...before.draft.nodes[0], condition: {mode: 'all', items: [{type, list_ids: ['list-a', 'list-b']}]}});
  expect(owner.state.data.draft.nodes.slice(1)).toEqual(before.draft.nodes.slice(1));
  expect(container.textContent).toContain('in any of these lists: Customers, Paid');
  await owner.saveData(); await owner.reloadData();
  click(button(container, 'Edit list'));
  expect(container.textContent).toContain('Customers, Paid');
}));

['cancel', 'close', 'escape'].forEach(method => it('preserves singular legacy selections on ' + method, async () => {
  await mount({type: 'not_in_list', list_id: 'list-a'});
  const before = owner.state.data;
  change('condition-list-picker', 'list-b');
  if (method === 'cancel') click(button(dialog(), 'Cancel'));
  if (method === 'close') click(dialog().querySelector('.close'));
  if (method === 'escape') document.dispatchEvent(new KeyboardEvent('keydown', {keyCode: 27, bubbles: true}));
  await new Promise(resolve => setTimeout(resolve, 350));
  expect(dialog()).toBe(null);
  expect(owner.state.data).toBe(before);
}));

['has_tag', 'missing_tag'].forEach(type => it(type + ' uses tag chips and existing normalization for multiple tags', async () => {
  await mount({type, tag: 'legacy'});
  const before = owner.state.data;
  const picker = $('#condition-tags-0-0');
  const tag = picker.data('select2').options.get('createTag')({term: ' New Tag '});
  picker.trigger({type: 'select2:select', params: {data: tag}});
  expect(owner.state.data).toBe(before);
  expect(dialog().querySelector('[aria-label="Remove tag new tag"]')).not.toBe(null);
  click(button(dialog(), 'Save step'));
  expect(owner.state.data.draft.nodes[0].condition.items[0]).toEqual({type, tags: ['legacy', 'new tag']});
}));

it('orders the condition choices alphabetically by their displayed labels', async () => {
  await mount({type: 'has_tag', tag: 'legacy'});
  const labels = Array.from(dialog().querySelector('[id^="condition-type-"]').options).map(option => option.textContent);
  expect(labels.length).toBe(15);
  expect(labels).toContain('Clicked any automation email');
  expect(labels).toContain('No automation email clicks');
  expect(labels).toEqual(labels.slice().sort((a, b) => a.localeCompare(b)));
});
['clicked_any_automation_email','not_clicked_any_automation_email'].forEach(type => it('edits and persists '+type+' without requiring one email',async()=>{
  await mount({type:'has_tag',tag:'old'});
  change('type',type);
  expect(dialog().textContent).toContain('current enrolment');
  expect(dialog().querySelector('#automation_email_id')).toBe(null);
  expect(button(dialog(),'Save step').disabled).toBe(false);
  click(button(dialog(),'Save step'));
  await owner.saveData();await owner.reloadData();
  expect(stored.draft.nodes[0].condition.items).toEqual([{type}]);
}));

['opened_email', 'not_opened_email', 'clicked_email', 'not_clicked_email'].forEach(type => {
  it('edits ' + type + ' through the shared email/link controls', async () => {
    await mount({type: 'has_tag', tag: 'old'});
    const before = owner.state.data;
    change('type', type);
    change('automation_email_id', 'email-b');
    if (type.includes('clicked')) {
      change('click_match', 'url_exact');
      expect(button(dialog(), 'Save step').disabled).toBe(true);
      change('link_url', 'https://example.com/offer');
      await tick();
      expect(axios.get).toHaveBeenCalled();
    }
    expect(dialog().textContent).toContain('current enrolment only');
    expect(owner.state.data).toBe(before);
    click(button(dialog(), 'Save step'));
    const item = owner.state.data.draft.nodes[0].condition.items[0];
    expect(item.type).toBe(type); expect(item.automation_email_id).toBe('email-b');
    expect(item.tag).toBe(undefined);
    expect(container.textContent).toContain('Follow up');
  });
});

it('keeps a stale email explicit and invalid until deliberately replaced', async () => {
  await mount({type: 'not_opened_email', automation_email_id: 'deleted'});
  const before = owner.state.data;
  expect(dialog().textContent).toContain('Selected email not found');
  expect(dialog().querySelector('#automation_email_id').value).toBe('deleted');
  expect(button(dialog(), 'Save step').disabled).toBe(true);
  expect(owner.state.data).toBe(before);
  change('automation_email_id', 'email-a'); click(button(dialog(), 'Save step'));
  expect(owner.state.data.draft.nodes[0].condition.items[0].automation_email_id).toBe('email-a');
});

it('requires removal or replacement of a stale list without coercing its ID', async () => {
  await mount({type: 'not_in_list', list_ids: ['missing', 1]});
  expect(dialog().textContent).toContain('Selected list not found');
  expect(button(dialog(), 'Save step').disabled).toBe(true);
  click(dialog().querySelector('[aria-label="Remove list missing"]'));
  click(dialog().querySelector('[aria-label="Remove list 1"]'));
  change('condition-list-picker', 'list-a'); click(button(dialog(), 'Save step'));
  expect(owner.state.data.draft.nodes[0].condition.items[0].list_ids).toEqual(['list-a']);
});


['clicked_any_marketing_email', 'not_clicked_any_marketing_email'].forEach(type => it('buffers, validates, saves and reloads all-email click history: ' + type, async () => {
  await mount({type: 'has_tag', tag: 'old'});
  const before = owner.state.data;
  change('type', type);
  expect(dialog().querySelector('#automation_email_id')).toBe(null);
  expect(dialog().textContent).toContain('Transactional emails are excluded');
  change('condition-history-0-0-period', '3-months');
  expect(owner.state.data).toBe(before);
  click(button(dialog(), 'Cancel')); expect(owner.state.data).toBe(before);
  click(container.querySelector('button.automation-condition-preview-node'));
  change('type', type); change('condition-history-0-0-period', 'custom');
  change('condition-history-0-0-amount', '0'); expect(button(dialog(), 'Save step').disabled).toBe(true);
  change('condition-history-0-0-amount', '7');
  // Typing a preset's first digits must not unmount the custom number field.
  expect(dialog().querySelector('#condition-history-0-0-amount')).not.toBe(null);
  change('condition-history-0-0-amount', '71'); change('condition-history-0-0-unit', 'months');
  change('condition-history-0-0-amount', '121'); expect(button(dialog(), 'Save step').disabled).toBe(true);
  change('condition-history-0-0-period', '28-days'); expect(button(dialog(), 'Save step').disabled).toBe(false);
  click(button(dialog(), 'Save step')); await owner.saveData(); await owner.reloadData();
  expect(stored.draft.nodes[0].condition.items).toEqual([{type, lookback: {amount: 28, unit: 'days'}}]);
  expect(container.textContent).toContain('in the last 28 days');
  click(container.querySelector('button.automation-condition-preview-node'));
  change('condition-history-0-0-period', 'any'); click(button(dialog(), 'Save step')); await owner.saveData();
  expect(stored.draft.nodes[0].condition.items).toEqual([{type}]);
}));

const journeySelect = label => dialog().querySelector('[aria-label="' + label + '"]');
const journeyChange = (label, value) => TestUtils.Simulate.change(journeySelect(label), {target: {value}});
function mockJourneys() {
  axios.get.mockImplementation(url => Promise.resolve({data: url.indexOf('/api/automations') === 0 ?
    [{id: 'other-automation', name: 'Onboarding journey'}] : url === '/api/funnels' ?
    [{id: 'legacy-funnel', name: 'Legacy welcome'}] : {links: []}}));
}
['automation', 'funnel'].forEach(scope => ['opened', 'not_opened', 'clicked', 'not_clicked'].forEach(action => {
  it('buffers, validates, summarizes and persists ' + scope + ' ' + action + ' history', async () => {
    mockJourneys();
    await mount({type: 'has_tag', tag: 'existing'});
    const before = owner.state.data;
    change('type', 'journey_engagement');
    await tick();
    expect(button(dialog(), 'Save step').disabled).toBe(true);
    journeyChange('Journey type', scope);
    journeyChange('Journey engagement condition', action);
    const target = scope === 'automation' ? 'other-automation' : 'legacy-funnel';
    journeyChange('Automation or legacy funnel', target);
    expect(owner.state.data).toBe(before);
    expect(button(dialog(), 'Save step').disabled).toBe(false);
    click(button(dialog(), 'Save step'));
    await tick();
    const item = {type: 'journey_engagement', scope, action, journey_id: target};
    expect(owner.state.data.draft.nodes[0].condition.items).toEqual([item]);
    expect(container.textContent).toContain(scope === 'automation' ? 'Onboarding journey' : 'Legacy welcome');
    expect(container.textContent).toContain('(all history)');
    expect(owner.state.data.draft.nodes.slice(1)).toEqual(before.draft.nodes.slice(1));
    await owner.saveData(); await owner.reloadData();
    click(container.querySelector('button.automation-condition-preview-node')); await tick();
    expect(journeySelect('Journey type').value).toBe(scope);
    expect(journeySelect('Journey engagement condition').value).toBe(action);
    expect(journeySelect('Automation or legacy funnel').value).toBe(target);
  });
}));
it('resets a journey target atomically on scope change and cancels without altering the saved condition', async () => {
  mockJourneys();
  await mount({type: 'journey_engagement', scope: 'automation', action: 'not_clicked', journey_id: 'other-automation'});
  await tick();
  const before = owner.state.data;
  journeyChange('Journey type', 'funnel');
  expect(journeySelect('Journey type').value).toBe('funnel');
  expect(journeySelect('Automation or legacy funnel').value).toBe('');
  expect(button(dialog(), 'Save step').disabled).toBe(true);
  journeyChange('Automation or legacy funnel', 'legacy-funnel');
  click(button(dialog(), 'Cancel'));
  expect(owner.state.data).toBe(before);
});
