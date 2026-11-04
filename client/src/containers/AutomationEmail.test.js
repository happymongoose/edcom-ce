import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import {MemoryRouter} from 'react-router-dom';
import axios from 'axios';
import notify from '../utils/notify';
import AutomationEmail from './AutomationEmail';
import TestButton from '../components/TestButton';
jest.mock('axios', () => ({get: jest.fn(), post: jest.fn(), patch: jest.fn()}));
jest.mock('../components/TemplateEditor', () => () => null);
jest.mock('../components/TemplateRawEditor', () => () => null);
jest.mock('../components/TemplateWYSIWYGEditor', () => () => null);
jest.mock('../components/TemplateBeefreeEditor', () => () => null);
jest.mock('../utils/notify', () => ({show: jest.fn()}));
const tick = () => new Promise(resolve => setTimeout(resolve, 0));
const button = (parent, name) => Array.from(parent.querySelectorAll('button')).find(b => b.textContent === name);
it('does not post a preview when email IDs are missing or saving fails', async () => {
  for (const missingId of [true, false]) {
    const root = document.createElement('div');document.body.appendChild(root);
    const base = '/api/automations/automation-owned/emails/email-owned';
    axios.get.mockImplementation(url => Promise.resolve({data: url === base ? {
      id: missingId ? undefined : 'email-owned', automation_id: 'automation-owned', name: 'Fixture', subject: 'Preview', type: 'raw'
    } : []}));
    axios.patch.mockImplementation(() => Promise.reject({response: {data: {description: 'Save refused'}}}));
    try {
      const page = ReactDOM.render(<MemoryRouter><AutomationEmail history={{location: {search: ''}, push: jest.fn()}} match={{params: {automation_id: 'automation-owned', email_id: 'email-owned'}}} user={{fullname: 'Fixture', username: 'fixture@example.invalid'}} /></MemoryRouter>, root);
      await tick();await tick();
      await TestUtils.findRenderedComponentWithType(page, TestButton).props.onConfirm('recipient@example.invalid', 'route-owned', '', false);
      expect(axios.post).not.toHaveBeenCalled();
      if (missingId) {
        expect(axios.patch).not.toHaveBeenCalled();
        expect(notify.show).toHaveBeenCalledWith('Automation email is still loading. Reload the page and try again.', 'error');
      } else {
        expect(axios.patch).toHaveBeenCalledWith(base, expect.any(Object));
        expect(notify.show).toHaveBeenCalledWith('Save refused', 'error');
      }
    } finally {ReactDOM.unmountComponentAtNode(root);document.body.removeChild(root);jest.resetAllMocks();}
  }
});
it('saves and sends a preview to the loaded email IDs through the real page wrapper', async () => {
  const root = document.createElement('div');document.body.appendChild(root);
  const base = '/api/automations/automation-owned/emails/email-owned';
  const reloadUser = jest.fn(() => Promise.resolve());
  axios.get.mockImplementation(url => Promise.resolve({data: url === base ? {
    id: 'email-owned', automation_id: 'automation-owned', name: 'Fixture', subject: 'Preview', type: 'raw', rawText: '<p>Fixture</p>'
  } : url === '/api/testemails' ? {to: 'recipient@example.invalid'} : url === '/api/userroutes' ? [{id: 'route-owned', name: 'Fixture route'}] : []}));
  axios.patch.mockImplementation(() => Promise.resolve({data: {}}));
  axios.post.mockImplementation(() => Promise.resolve({data: {}}));
  try {
    ReactDOM.render(<MemoryRouter><AutomationEmail history={{location: {search: ''}, push: jest.fn()}} match={{params: {automation_id: 'automation-owned', email_id: 'email-owned'}}} reloadUser={reloadUser} user={{fullname: 'Fixture', username: 'fixture@example.invalid'}} /></MemoryRouter>, root);
    await tick();await tick();
    TestUtils.Simulate.click(button(root, 'Send Test Email'));await tick();
    const modal = document.querySelector('#testmodal');
    TestUtils.Simulate.change(modal.querySelector('#includeInLog'), {target: {id: 'includeInLog', type: 'checkbox', checked: true}});
    TestUtils.Simulate.click(button(modal, 'Send'));await tick();await tick();
    expect(axios.patch.mock.calls[0][0]).toBe(base);
    expect(axios.post).toHaveBeenCalledWith(base + '/test', {to: 'recipient@example.invalid', route: 'route-owned', include_in_log: true});
    expect(axios.get.mock.calls.concat(axios.post.mock.calls).some(([url]) => url.indexOf('undefined') >= 0)).toBe(false);
    expect(reloadUser).toHaveBeenCalledTimes(1);
    expect(notify.show).toHaveBeenCalledWith('Test email submitted', 'success', 5000);
  } finally {ReactDOM.unmountComponentAtNode(root);document.body.removeChild(root);jest.resetAllMocks();}
});
it('loads and starts subject tests with IDs from the real LoadSave email page', async () => {
  const root = document.createElement('div'); document.body.appendChild(root);
  const base = '/api/automations/automation-owned/emails/email-owned';
  axios.get.mockImplementation(url => Promise.resolve({data: url === base ? {
    id: 'email-owned', automation_id: 'automation-owned', name: 'Fixture', subject: 'Baseline', type: 'raw', rawText: '<p>Fixture</p>'
  } : []}));
  axios.patch.mockImplementation(() => Promise.resolve({data: {}}));
  axios.post.mockImplementation(() => Promise.resolve({data: {}}));
  try {
    ReactDOM.render(<MemoryRouter><AutomationEmail history={{location: {search: ''}, push: jest.fn()}} match={{params: {automation_id: 'automation-owned', email_id: 'email-owned'}}} user={{fullname: "Fixture", username: "fixture@example.invalid"}} /></MemoryRouter>, root);
    await tick(); await tick();
    expect(axios.get).toHaveBeenCalledWith(base + '/subject-tests');
    expect(axios.get.mock.calls.some(([url]) => url.indexOf('undefined') >= 0)).toBe(false);
    ['Control', 'Challenger'].forEach((value, i) => TestUtils.Simulate.change(root.querySelector('[aria-label="Test subject ' + (i + 1) + '"]'), {target: {value}}));
    const start = Array.from(root.querySelectorAll('button')).find(b => b.textContent === 'Start experiment');
    TestUtils.Simulate.click(start); await tick();
    const confirm = Array.from(document.querySelectorAll('.modal button')).find(b => b.textContent === 'Confirm');
    TestUtils.Simulate.click(confirm); await tick(); await tick();
    expect(axios.patch.mock.calls[0][0]).toBe(base);
    expect(axios.post.mock.calls[0][0]).toBe(base + '/subject-tests');
  } finally {ReactDOM.unmountComponentAtNode(root); document.body.removeChild(root); jest.resetAllMocks();}
});
