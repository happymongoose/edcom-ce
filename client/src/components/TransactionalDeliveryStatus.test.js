import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import TransactionalDeliveryStatus from './TransactionalDeliveryStatus';

const delivery = {
  state: 'deferred', reason: '451 <img src=x onerror=alert(1)>', attempt_count: 12,
  first_attempt_at: '2026-11-16T17:56:16Z', last_attempt_at: '2026-11-17T16:14:18Z'
};

it('shows the SMTP deferral and attempt evidence as escaped text', () => {
  const html = renderToStaticMarkup(<TransactionalDeliveryStatus delivery={delivery} />);
  expect(html).toContain('Deferred by recipient server');
  expect(html).toContain('Dispatch attempts: 12');
  expect(html).toContain('First recorded attempt:');
  expect(html).toContain('Latest recorded attempt:');
  expect(html).toContain('next attempt time is unavailable');
  expect(html).toContain('&lt;img');
  expect(html).not.toContain('<img');
  expect(html).toContain('<details>');
  expect(html).not.toContain('<details open');
});

it('does not promise a retry or Inbox placement after recipient acceptance', () => {
  const html = renderToStaticMarkup(<TransactionalDeliveryStatus delivery={{...delivery, state: 'delivered', reason: null}} />);
  expect(html).toContain('Accepted by recipient server');
  expect(html).not.toContain('next attempt');
  expect(html).not.toContain('451');
});
