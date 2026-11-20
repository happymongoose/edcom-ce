import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import {MemoryRouter} from 'react-router-dom';
import axios from 'axios';
import notify from '../utils/notify';
import TransactionalTemplate from './TransactionalTemplate';
import TestButton from '../components/TestButton';
jest.mock('../components/AlphabeticalSelect2', () => () => null);
jest.mock('axios', () => ({get: jest.fn(), post: jest.fn(), patch: jest.fn()}));
jest.mock('../components/TemplateEditor', () => () => null);
jest.mock('../components/TemplateRawEditor', () => () => null);
jest.mock('../components/TemplateWYSIWYGEditor', () => () => null);
jest.mock('../components/TemplateBeefreeEditor', () => () => null);
jest.mock('../utils/notify', () => ({show: jest.fn()}));
const tick = () => new Promise(resolve => setTimeout(resolve, 0));
const button = (parent, name) => Array.from(parent.querySelectorAll('button')).find(b => b.textContent === name);
it('saves and sends a preview to the loaded email IDs through the real page wrapper', async () => {
  const root = document.createElement('div');document.body.appendChild(root);
  const base = '/api/transactional/templates/template-owned';
  const reloadUser = jest.fn(() => Promise.resolve());
  axios.get.mockImplementation(url => Promise.resolve({data: url === base ? {
    id: 'template-owned', name: 'Fixture', subject: 'Preview', type: 'raw', rawText: '<p>Fixture</p>'
  } : url === '/api/testemails' ? {to: 'recipient@example.invalid'} : url === '/api/userroutes' ? [{id: 'route-owned', name: 'Fixture route'}] : []}));
  axios.patch.mockImplementation(() => Promise.resolve({data: {}}));
  axios.post.mockImplementation(() => Promise.resolve({data: {}}));
  try {
    ReactDOM.render(<MemoryRouter><TransactionalTemplate history={{location: {search: ''}, push: jest.fn()}} match={{params: {id: 'template-owned'}}} reloadUser={reloadUser} user={{fullname: 'Fixture', username: 'fixture@example.invalid'}} /></MemoryRouter>, root);
    await tick();await tick();
    TestUtils.Simulate.click(button(root, 'Send Test Email'));await tick();
    const modal = document.querySelector('#testmodal');
    expect(modal.querySelector('#json')).not.toBe(null);
    TestUtils.Simulate.change(modal.querySelector('#json'), {target: {id: 'json', value: '{bad json'}});
    TestUtils.Simulate.click(button(modal, 'Send'));await tick();
    expect(axios.post).not.toHaveBeenCalled();
    expect(modal.textContent).toContain('Invalid JSON');
    TestUtils.Simulate.change(modal.querySelector('#json'), {target: {id: 'json', value: ''}});
    TestUtils.Simulate.change(modal.querySelector('#includeInLog'), {target: {id: 'includeInLog', type: 'checkbox', checked: true}});
    TestUtils.Simulate.click(button(modal, 'Send'));await tick();await tick();
    expect(axios.patch.mock.calls[0][0]).toBe(base);
    expect(axios.post).toHaveBeenCalledWith(base + '/test', {to: 'recipient@example.invalid', route: 'route-owned', json: '', include_in_log: true});
    expect(axios.get.mock.calls.concat(axios.post.mock.calls).some(([url]) => url.indexOf('undefined') >= 0)).toBe(false);
    expect(reloadUser).toHaveBeenCalledTimes(1);
    expect(notify.show).toHaveBeenCalledWith('Test email submitted', 'success', 5000);
  } finally {ReactDOM.unmountComponentAtNode(root);document.body.removeChild(root);jest.resetAllMocks();}
});
