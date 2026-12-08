import React from 'react';
import TransactionalLog from './TransactionalLog';

export default function MarketingLog(props) {
  const root=props.location.pathname.split('/')[1];
  const kind={broadcasts:'broadcast',automations:'automation',funnels:'funnel'}[root];
  return <TransactionalLog {...props} key={kind} logKind={kind}/>;
}
