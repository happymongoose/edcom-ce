import React from 'react';
import ReactDOM from 'react-dom';
import { Simulate } from 'react-dom/test-utils';
import TransactionalLogMessages from './TransactionalLogMessages';

describe('compact transactional log and message details', () => {
  let host;
  const record = {id: 'owned-message', event: 'Injection', to: 'owned@example.test',
    fromemail: 'sender@example.test', subject: 'Your resource', ts: '2026-11-17T12:00:00Z', tag: 'resource',
    delivery: {state: 'deferred', reason: '451 <img src=x onerror=alert(1)>', attempt_count: 12,
      first_attempt_at: '2026-11-17T12:00:30Z', last_attempt_at: '2026-11-17T13:00:00Z'},
    event_count: 2, history: [
      {id: 'submitted', ts: '2026-11-17T12:00:00Z', event: 'Injection', status: 'Queued'},
      {id: 'deferred', ts: '2026-11-17T13:00:00Z', event: 'Deferred', status: '451 temporary failure'}]};

  beforeEach(() => { host = document.createElement('div'); document.body.appendChild(host); });
  afterEach(() => { ReactDOM.unmountComponentAtNode(host); host.remove(); });

  it('renders incomplete marketing history and hostile diagnostic text safely',()=>{
    ReactDOM.render(<TransactionalLogMessages title="Funnel message details" records={[{...record,ts:null,
      summary_status:'Historical send recorded',source_name:'Owned sequence',provider:'Velocity',
      history_note:'Repeated historical sends are combined <script>test</script>'}]} />,host);
    expect(host.textContent).toContain('Not recorded');
    Simulate.click(host.querySelector('tbody tr'));
    const modal=document.querySelector('.modal');
    expect(modal.textContent).toContain('Funnel message details');expect(modal.textContent).toContain('Repeated historical sends');
    expect(modal.querySelector('script')).toBe(null);
    Simulate.click(modal.querySelector('.modal-footer button'));
  });

  it('shows seven key columns and opens full escaped details on row click', () => {
    ReactDOM.render(<TransactionalLogMessages records={[record]} />, host);
    expect(Array.from(host.querySelectorAll('th')).map(x => x.textContent)).toEqual([
      'Status', 'From', 'To', 'Subject', 'Date and time', 'Opened', 'Clicked']);
    expect(host.querySelector('tbody').textContent).toContain('Deferred');
    expect(host.querySelector('tbody').textContent).not.toContain('451');
    const row = host.querySelector('tbody tr');
    Simulate.click(row);
    const modal = document.querySelector('.modal');
    expect(modal.textContent).toContain('Transactional message details');
    expect(modal.textContent).toContain('Dispatch attempts: 12');
    expect(modal.textContent).toContain('resource');
    expect(modal.textContent).toContain('451 <img');
    expect(modal.textContent).toContain('Recorded history');
    expect(modal.textContent).toContain('Queued');
    expect(modal.querySelector('img')).toBe(null);
    Simulate.click(modal.querySelector('.modal-footer button'));
    expect(document.querySelector('.modal')).toBe(null);
    expect(document.activeElement).toBe(row);
  });

  it('supports Enter and shows clicked as opened without fabricating an open event', () => {
    ReactDOM.render(<TransactionalLogMessages records={[{...record, delivery: null, click: true, open: false}]} />, host);
    const row = host.querySelector('tbody tr');
    expect(row.textContent).toContain('Clicked');
    expect(row.querySelector('[aria-label="Opened"]')).not.toBe(null);
    Simulate.keyDown(row, {key: 'Enter'});
    expect(document.querySelector('.modal').textContent).toContain('no separate open event recorded');
    Simulate.click(document.querySelector('.modal-header button'));
    expect(document.querySelector('.modal')).toBe(null);
  });
});
