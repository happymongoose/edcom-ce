import AlphabeticalSelect from './AlphabeticalSelect';
import React from "react";

export const initialSubjectTest = subject => ({
  enabled: true,
  variants: [{subject: subject || '', weight: 50}, {subject: '', weight: 50}],
  maximum_sends: 1000, hours: 24, metric: 'ctr'
});

export const subjectTestReview = (data) => {
  const test = data.subject_test;
  if (!test || !test.enabled) return '';
  const total = data.last_calc && (typeof data.last_calc.remaining === 'number' ? data.last_calc.remaining : data.last_calc.count);
  const sample = typeof total === 'number' ? Math.min(total, test.maximum_sends) : test.maximum_sends;
  const remainder = typeof total === 'number' ? Math.max(0, total - sample) : null;
  return `Subject A/B test: ${remainder === null ? 'up to ' : ''}${sample.toLocaleString()} sample recipients, ` +
    `${test.hours} hours of observation after sample handoffs settle. ` +
    (remainder === null ? 'The remaining recipients will wait for the winner.' :
      `${remainder.toLocaleString()} recipients will receive the winner${remainder === 0 ? ' (no rollout audience)' : ''}.`) +
    ' Sampling stops after 24 hours if it stalls. The sample and remainder do not send together.';
};

export default function BroadcastSubjectSettings({data, update, available, readOnly}) {
  const test = data.subject_test || {enabled: false};
  if (!available && !test.enabled) return null;
  const set = value => update({subject_test: {$set: value}});
  const field = (key, value) => set({...test, [key]: value});
  const variant = (index, key, value) => field('variants', test.variants.map((v, i) => i === index ? {...v, [key]: value} : v));
  return <div className="space-top">
    <label><input type="checkbox" checked={!!test.enabled} disabled={readOnly || !available}
      onChange={e => set(e.target.checked ? initialSubjectTest(data.subject) : {enabled: false})} /> Test different subject lines (optional)</label>
    {!test.enabled && <p>Off: send this broadcast with its usual subject line.</p>}
    {test.enabled && <div>
      {!available && <p className="text-warning">Subject testing is disabled for this account. Unreleased sends are held.</p>}
      <p>The body, preheader, sender and tracking settings are shared. Subjects and content freeze when sending starts. The first subject is the control.</p>
      {test.variants.map((v, i) => <div className="row" key={i}>
        <div className="col-sm-8 form-group"><label htmlFor={'broadcast-subject-'+i}>{i === 0 ? 'Control subject' : 'Subject '+(i+1)}</label>
          <input className="form-control" id={'broadcast-subject-'+i} value={v.subject} required maxLength={998} disabled={readOnly}
            onChange={e => variant(i, 'subject', e.target.value)} /></div>
        <div className="col-sm-2 form-group"><label htmlFor={'broadcast-weight-'+i}>Relative weight</label>
          <input className="form-control" id={'broadcast-weight-'+i} type="number" min="0" max="100" step="1" required
            value={v.weight} disabled={readOnly} onChange={e => variant(i, 'weight', Number(e.target.value))} /></div>
        {!readOnly && i > 1 && <div className="col-sm-2"><button type="button" className="btn btn-default"
          onClick={() => field('variants', test.variants.filter((_, n) => n !== i))}>Remove subject</button></div>}
      </div>)}
      {!readOnly && test.variants.length < 10 && <button type="button" className="btn btn-default" onClick={() => field('variants', [...test.variants, {subject: '', weight: 50}])}>Add subject</button>}
      <div className="row space-top">
        <div className="col-sm-4 form-group"><label htmlFor="broadcast-test-cap">Maximum sample recipients</label>
          <input id="broadcast-test-cap" className="form-control" type="number" min="2" max="10000000" step="1" required
            value={test.maximum_sends} disabled={readOnly} onChange={e => field('maximum_sends', Number(e.target.value))} /></div>
        <div className="col-sm-4 form-group"><label htmlFor="broadcast-test-hours">Testing duration (hours)</label>
          <input id="broadcast-test-hours" className="form-control" type="number" min="1" max="8760" step="any" required
            value={test.hours} disabled={readOnly} onChange={e => field('hours', Number(e.target.value))} /></div>
        <div className="col-sm-4 form-group"><label htmlFor="broadcast-test-metric">Choose winner using</label>
          <AlphabeticalSelect id="broadcast-test-metric" className="form-control" value={test.metric} disabled={readOnly} onChange={e => field('metric', e.target.value)}>
            <option value="ctr">Click-through rate</option><option value="or" disabled={data.disableopens}>Open rate</option></AlphabeticalSelect></div>
      </div>
      <p>{subjectTestReview(data)}</p>
      <p>The audience calculation is an estimate. Final route filters and suppression checks can reduce it before sending.</p>
      <p>Rates use confirmed deliveries. Ties or no positive engagement use the control. Logged test emails do not count as delivered. You can also choose a winner early from the report.</p>
    </div>}
  </div>;
}
