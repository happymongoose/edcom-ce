import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import {MemoryRouter} from 'react-router-dom';
import axios from 'axios';
import DomainThrottles from './DomainThrottles';
import DomainThrottle from './DomainThrottle';
import {visibleDestinations, adminNavigation, activeDestination} from '../utils/workspaceNavigation';

jest.mock('axios', () => ({get: jest.fn(), post: jest.fn(), patch: jest.fn(), delete: jest.fn()}));
jest.mock('../components/MenuNavbar', () => ({children}) => <div>{children}</div>);
const tick = () => new Promise(resolve => setTimeout(resolve, 0));
let container;
const props = extra => ({user: {admin: true}, history: {location: {search: '?id=new'}, push: jest.fn()}, ...extra});
const render = (Component, data) => ReactDOM.render(<MemoryRouter><Component {...data}/></MemoryRouter>, container);
beforeEach(() => {
  container = document.createElement('div'); document.body.appendChild(container);
  axios.get.mockReset(); axios.post.mockReset(); axios.patch.mockReset(); axios.delete.mockReset();
  axios.get.mockImplementation(() => Promise.resolve({data: []}));
  axios.post.mockImplementation(() => Promise.resolve({data: {id: 'owned-rule'}}));
});
afterEach(() => {ReactDOM.unmountComponentAtNode(container); document.body.removeChild(container);});

it('advertises global throttles only to administrators, including a dashboard navigation destination', () => {
  expect(visibleDestinations({user: {admin: true}}).some(item => item[2] === '/domainthrottles')).toBe(true);
  [{user: {admin: false}}, {user: {admin: true}, loggedInImpersonate: 'owned-customer'}].forEach(identity => {
    expect(visibleDestinations(identity).some(item => item[2] === '/domainthrottles')).toBe(false);
  });
  expect(activeDestination('/domainthrottles/edit', adminNavigation)).toBe('/domainthrottles');
});
it('blocks direct list/edit routes for customers and impersonated administrators without loading data', async () => {
  for (const Component of [DomainThrottles, DomainThrottle]) {
    for (const identity of [{user: {admin: false}}, {user: {admin: true}, loggedInImpersonate: 'owned-customer'}]) {
      render(Component, props(identity)); await tick();
      expect(container.textContent).toContain('Administrator access required');
      expect(container.querySelector('[role="alert"]')).not.toBe(null);
      expect(axios.get).not.toHaveBeenCalled();
      expect(axios.post).not.toHaveBeenCalled();
    }
  }
});
it('shows minute/hour/day limits across all customers, with zero distinct from unlimited and no route selector', async () => {
  axios.get.mockImplementation(() => Promise.resolve({data: [{id: 'rule', domains: 'example.invalid', minlimit: 0, hourlimit: 12, daylimit: null, active: true}]}));
  const page = props(); page.history.location.search = '';
  render(DomainThrottles, page); await tick();
  expect(container.textContent).toContain('all customers and all sending routes');
  expect(container.textContent).toContain('Minute Limit');
  expect(container.textContent).toContain('Unlimited');
  expect(container.querySelector('select#route')).toBe(null);
  expect(axios.get.mock.calls.map(call => call[0])).toEqual(['/api/domainthrottles']);
});
it('creates a global rule with zero and blank limits, and returns to the admin list', async () => {
  const page = props(); render(DomainThrottle, page); await tick();
  expect(container.textContent).toContain('every customer and every sending route');
  expect(container.textContent).toContain('07:00 UTC');
  expect(container.querySelector('#route')).toBe(null);
  const change = (id, value) => {
    const input = container.querySelector('#' + id);
    TestUtils.Simulate.change(input, {target: {id, value, type: input.type}});
  };
  change('domains', 'example.invalid'); change('minlimit', '0'); change('hourlimit', '12'); change('hourlimit', '');
  const button = Array.from(container.querySelectorAll('button')).find(item => item.textContent === 'Save and Close');
  TestUtils.Simulate.click(button); await tick();
  expect(axios.post).toHaveBeenCalledWith('/api/domainthrottles', {domains: 'example.invalid', minlimit: 0, hourlimit: null, daylimit: null, active: true});
  expect(page.history.push).toHaveBeenCalledWith('/domainthrottles');
});
it('unmounts the controls on role revocation without retaining an editable form', async () => {
  const admin = props(); render(DomainThrottle, admin); await tick();
  expect(container.querySelector('#domains')).not.toBe(null);
  render(DomainThrottle, {...admin, user: {admin: false}}); await tick();
  expect(container.querySelector('#domains')).toBe(null);
  expect(container.textContent).toContain('Administrator access required');
});
