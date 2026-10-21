import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import axios from 'axios';
import { ContactEdit } from './ContactEdit';
import notify from '../utils/notify';

jest.mock('axios', () => ({get: jest.fn(), delete: jest.fn()}));
jest.mock('../utils/notify', () => ({show: jest.fn()}));
jest.mock('../components/SaveNavbar', () => ({buttons, children}) => <div>{buttons}{children}</div>);
jest.mock('react-select2-wrapper', () => () => <span />);
jest.mock('./Automation', () => ({automationImpersonatedHref: href => href}));
const tick = () => new Promise(resolve => setTimeout(resolve, 0));
let container, props, editor;
const button = (parent, text) => Array.from(parent.querySelectorAll('button')).find(item => item.textContent === text);
const modal = () => document.querySelector('.modal');
const openDelete = () => TestUtils.Simulate.click(button(container, 'Delete contact'));
const render = () => {editor = ReactDOM.render(<ContactEdit {...props} />, container);};

beforeEach(async () => {
  container = document.createElement('div');document.body.appendChild(container);
  props = {
    id: 'alice+test@example.com', data: {email: 'alice+test@example.com', properties: {}, tags: []},
    tags: [], allfields: [], automations: [],
    isLoading: false, isSaving: false,
    history: {location: {search: '?id=alice%2Btest%40example.com'}, push: jest.fn()},
    formSubmit: jest.fn(), formClose: jest.fn(), update: jest.fn(), save: jest.fn(),
  };
  axios.get.mockImplementation(() => Promise.resolve({data: {}}));
  axios.delete.mockImplementation(() => Promise.resolve({data: {}}));
  render();await tick();
});
afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);document.body.removeChild(container);jest.clearAllMocks();
});

it('asks for confirmation for this contact and cancels without deleting or saving', async () => {
  openDelete();
  expect(modal().textContent).toContain('alice+test@example.com');
  expect(modal().textContent).toContain('This cannot be undone');
  expect(axios.delete).not.toHaveBeenCalled();
  TestUtils.Simulate.click(button(modal(), 'Cancel'));await tick();
  expect(editor.state.deletingContact).toBe(null);
  expect(axios.delete).not.toHaveBeenCalled();
  expect(props.save).not.toHaveBeenCalled();
  expect(props.history.push).not.toHaveBeenCalled();
});

it('deletes only the encoded contact after confirmation and returns to contacts', async () => {
  openDelete();TestUtils.Simulate.click(button(modal(), 'Delete contact'));await tick();
  expect(axios.delete).toHaveBeenCalledTimes(1);
  expect(axios.delete).toHaveBeenCalledWith('/api/contactdata/alice%2Btest%40example.com');
  expect(notify.show).toHaveBeenCalledWith('Contact deleted', 'success');
  expect(props.history.push).toHaveBeenCalledWith('/contacts');
  expect(props.save).not.toHaveBeenCalled();
});

it('returns to the originating list after deleting', async () => {
  props.history.location.search += '&listid=list-one';render();
  openDelete();TestUtils.Simulate.click(button(modal(), 'Delete contact'));await tick();
  expect(props.history.push).toHaveBeenCalledWith('/contacts/find?id=list-one');
});

it('blocks duplicate deletion and modal dismissal while the request is pending', async () => {
  let finish;
  axios.delete.mockImplementation(() => new Promise(resolve => {finish = resolve;}));
  openDelete();TestUtils.Simulate.click(button(modal(), 'Delete contact'));
  expect(button(modal(), 'Deleting...').disabled).toBe(true);
  expect(button(modal(), 'Cancel').disabled).toBe(true);
  await editor.deleteContact();editor.closeDeleteContact();
  expect(axios.delete).toHaveBeenCalledTimes(1);
  expect(editor.state.deletingContact).toBe(props.id);
  expect(props.history.push).not.toHaveBeenCalled();
  finish({});await tick();
  expect(props.history.push).toHaveBeenCalledWith('/contacts');
});

it('keeps the contact open on failure and allows retrying', async () => {
  axios.delete.mockImplementationOnce(() => Promise.reject({response: {data: {description: 'Deletion refused'}}}));
  openDelete();TestUtils.Simulate.click(button(modal(), 'Delete contact'));await tick();
  expect(notify.show).toHaveBeenCalledWith('Deletion refused', 'error');
  expect(props.history.push).not.toHaveBeenCalled();
  expect(button(modal(), 'Delete contact').disabled).toBe(false);
  TestUtils.Simulate.click(button(modal(), 'Delete contact'));await tick();
  expect(axios.delete).toHaveBeenCalledTimes(2);
  expect(props.history.push).toHaveBeenCalledWith('/contacts');
});

it('disables deletion while loading or saving', () => {
  props.isLoading = true;render();expect(button(container, 'Delete contact').disabled).toBe(true);
  props.isLoading = false;props.isSaving = true;render();
  expect(button(container, 'Delete contact').disabled).toBe(true);
});
