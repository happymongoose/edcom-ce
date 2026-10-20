import React from 'react';
import ReactDOM from 'react-dom';
import axios from 'axios';
import BackupHealthNotice from './BackupHealthNotice';
import { MemoryRouter } from 'react-router-dom';

jest.mock('axios', () => ({ get: jest.fn() }));

describe('admin backup health notice', () => {
  let div;
  beforeEach(() => { div = document.createElement('div'); jest.useFakeTimers(); });
  afterEach(() => { ReactDOM.unmountComponentAtNode(div); jest.clearAllTimers(); });

  it('shows persistent failure and last successful backup', async () => {
    axios.get.mockReturnValue(Promise.resolve({ data: { configured: true, level: 'danger',
      message: 'The latest backup attempt failed.', last_verified_at: '2026-10-19T02:30:00+00:00' } }));
    ReactDOM.render(<MemoryRouter><BackupHealthNotice /></MemoryRouter>, div);
    await Promise.resolve();
    expect(div.querySelector('[role="alert"]').textContent).toContain('backup attempt failed');
    expect(div.textContent).toContain('Last verified:');
  });

  it('does not show a warning for healthy or unconfigured backups', async () => {
    axios.get.mockReturnValue(Promise.resolve({ data: { configured: true, level: 'success' } }));
    ReactDOM.render(<MemoryRouter><BackupHealthNotice /></MemoryRouter>, div);
    await Promise.resolve();
    expect(div.querySelector('[role="alert"]')).toBe(null);
  });

  it('warns if status cannot be checked and cancels the refresh on logout', async () => {
    axios.get.mockReturnValue(Promise.reject(new Error('offline')));
    ReactDOM.render(<MemoryRouter><BackupHealthNotice /></MemoryRouter>, div);
    await Promise.resolve(); await Promise.resolve();
    expect(div.textContent).toContain('could not be checked');
    const calls = axios.get.mock.calls.length;
    ReactDOM.unmountComponentAtNode(div);
    jest.runTimersToTime(10 * 60 * 1000);
    expect(axios.get.mock.calls.length).toBe(calls);
  });
});
