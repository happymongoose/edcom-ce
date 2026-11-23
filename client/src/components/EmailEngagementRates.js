import React from 'react';

const percentage = value => typeof value === 'number' && isFinite(value) ? (value * 100).toFixed(2) + '%' : '—';

export function showVelocityRates(email, data = {}) {
  const nodes = [].concat((data.draft || {}).nodes || [], (data.published || {}).nodes || [])
    .filter(node => node.automation_email_id === email.id && ['send_email', 'send_postmark'].includes(node.type));
  return !!((email.engagement || {}).deliveries) || !nodes.length ||
    nodes.some(node => node.type === 'send_email' && node.delivery_service !== 'postmark');
}

export default function EmailEngagementRates({stats, transactional = false}) {
  const values = stats || {};
  return <span className="email-engagement-rates" style={{display: 'block', fontSize: 12, fontWeight: 400, lineHeight: 1.7, whiteSpace: 'normal'}}
    title={'Velocity only · Recorded history · Each delivered message counts once. ' +
      'OR = opens / deliveries; CTR = clicks / deliveries; CTOR = clicks / opens. Clicks also count as opens. ' +
      '— means no denominator. Opens may include mail privacy activity.' +
      (transactional ? ' Only sends with a recorded template identity are included; older unattributed sends are excluded.' : '')}>
    <span title="Open rate">OR {percentage(values.or_rate)}</span>
    {' · '}<span title="Click-through rate">CTR {percentage(values.ctr)}</span>
    {' · '}<span title="Click-to-open rate">CTOR {percentage(values.ctor)}</span>
  </span>;
}
