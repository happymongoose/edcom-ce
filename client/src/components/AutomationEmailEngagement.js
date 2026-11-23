import React from 'react';
import Rates, {showVelocityRates} from './EmailEngagementRates';

export default function AutomationEmailEngagement({email, data}) {
  const visible = showVelocityRates(email, data);
  const test = visible && (email.engagement || {}).subject_test;
  if (!test) return <div>
    <p><span className="sr-only">Subject: </span>{email.subject}</p>
    {visible && <Rates stats={email.engagement} />}
  </div>;
  const complete = test.status === 'selected';
  const variants = complete ? test.variants.filter(v => v.id === test.winner_id) : test.variants;
  return <div aria-label="Subject test results">
    <span className="text-muted" style={{fontSize: 12}}>{complete ? 'Winning subject' : 'Subject test in progress'}</span>
    {variants.map(variant => <div key={variant.id} style={{marginTop: 4}}>
      <span>{variant.subject}</span>
      <Rates stats={variant} />
    </div>)}
  </div>;
}
