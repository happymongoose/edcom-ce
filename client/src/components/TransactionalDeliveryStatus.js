import React from 'react';
import moment from 'moment';

export default function TransactionalDeliveryStatus({ delivery: d }) {
  const state = d.state === 'deferred' ? 'Deferred by recipient server' :
    d.state === 'delivered' ? 'Accepted by recipient server' : 'Awaiting delivery result';
  return <details>
    <summary>
      <strong>{state}</strong>
      <div>Dispatch attempts: {d.attempt_count}</div>
    </summary>
    {d.reason && <div>{d.reason}</div>}
    <div>First recorded attempt: {moment(d.first_attempt_at).format('l LTS')}</div>
    <div>Latest recorded attempt: {moment(d.last_attempt_at).format('l LTS')}</div>
    {d.state === 'deferred' && <div>Retry timing is managed by the sender; the next attempt time is unavailable.</div>}
  </details>;
}
