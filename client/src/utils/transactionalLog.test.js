import { serializeDatetimeFilterValue, transactionalOpened, transactionalStatus } from './transactionalLog';

describe('serializeDatetimeFilterValue', () => {
  it('serializes a browser datetime-local value to an ISO timestamp', () => {
    const value = '2026-07-08T21:33';
    expect(serializeDatetimeFilterValue(value)).toBe(new Date(value).toISOString());
  });

  it('returns an empty string for blank input', () => {
    expect(serializeDatetimeFilterValue('')).toBe('');
  });
});

it('infers opened from clicked for display without changing recorded flags', () => {
  const record = {event: 'Injection', click: true, open: false};
  expect(transactionalStatus(record)).toBe('Clicked');
  expect(transactionalOpened(record)).toBe(true);
  expect(record.open).toBe(false);
});

it('keeps failures and deferrals visible ahead of engagement flags', () => {
  expect(transactionalStatus({event: 'Hard Bounce', click: true})).toBe('Bounced');
  expect(transactionalStatus({event: 'Injection', delivery: {state: 'deferred'}, click: true})).toBe('Deferred');
  expect(transactionalStatus({event: 'Error', error: 'provider failure'})).toBe('Error');
});

it('distinguishes injection, dispatch, delivery and engagement', () => {
  expect(transactionalStatus({event: 'Injection', status: 'Queued'})).toBe('Injected');
  expect(transactionalStatus({event: 'Injection', delivery: {state: 'awaiting_result'}})).toBe('Sending');
  expect(transactionalStatus({event: 'Injection', delivery: {state: 'delivered'}})).toBe('Delivered');
  expect(transactionalStatus({event: 'Delivery', open: true})).toBe('Opened');
  expect(transactionalStatus({event: 'Delivery', click: true})).toBe('Clicked');
});
