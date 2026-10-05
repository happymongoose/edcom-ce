import React from 'react';
import ReactDOM from 'react-dom';
import {MemoryRouter} from 'react-router-dom';
import App from './App';

// The application shell smoke test does not load webpack-only SVG imports in route pages.
jest.mock('./Routes', () => () => null);

it('renders without crashing', () => {
  global.localStorage = {};
  global.sessionStorage = {};
  window.localStorage = global.localStorage;
  window.sessionStorage = global.sessionStorage;
  const div = document.createElement('div');
  ReactDOM.render(<MemoryRouter><App /></MemoryRouter>, div);
  expect(div.querySelector('.App')).not.toBe(null);
  ReactDOM.unmountComponentAtNode(div);
});
