import React from 'react';
import DmarcSourceLookup from './DmarcSourceLookup';
const number=value=>Number(value).toLocaleString('en-GB');
const date=value=>new Date(value*1000).toLocaleString('en-GB',{timeZone:'Europe/London'});
export default function DmarcInsights({summary,collectorStale,lookupHeaders}) {
  if(!summary)return null;
  const source=(item,index)=><details className="deliverability-finding" key={item.domain+':'+item.ip} open={item.failed>0 && index<3}>
    <summary>{item.known_edcom?'Your EDCOM server':'Unidentified sending server'} {item.ip}: {item.failed?`${number(item.failed)} could not be verified`:'identity checks passed'}</summary>
    <p>{item.domain}: {item.failed ? `${number(item.failed)} of ${number(item.messages)} reported emails from this server could not be verified as coming from your domain.` : `All ${number(item.messages)} reported emails from this server passed the domain identity checks.`}</p>
    {item.failed>0 && <p>{item.known_edcom?'This server is assigned to your EDCOM account. Ask the operator to check its signing and domain authentication configuration.':'If this is a service you use, check its domain authentication setup. If you do not recognise it, investigate before changing anything: it may be another service, forwarded mail or impersonation.'}</p>}
    <p>The receiving providers reported rejecting {number(item.rejected)} and quarantining {number(item.quarantined)}. Other emails had neither action reported; that does not establish delivery or Inbox placement.</p>
    <DmarcSourceLookup ip={item.ip} headers={lookupHeaders}/>
  </details>;
  return <section className="deliverability-finding dmarc-insights" aria-label="What your reports mean">
    <h2>What your reports mean</h2>
    {collectorStale && <p role="status"><strong>Report collection is overdue.</strong> These saved results may be out of date; check the collection status below.</p>}
    <p>Reports with a period ending in the last {summary.days} days. These counts come from receiving providers; overlapping reports can describe the same emails.</p>
    {!summary.reports?<p>There are no recent reports to interpret yet. If you have been sending email, check the reporting address and collection status below.</p>:<div>
      <p><strong>{number(summary.passed)} of {number(summary.messages)} reported emails passed the domain identity checks.</strong>
        {' '}{summary.failed?`${number(summary.failed)} could not be verified and need review.`:'No authentication failures were reported in this period.'}</p>
      <p>Passing either an aligned email-signature check (DKIM) or sending-permission check (SPF) is enough. A failure in only one check does not mean DMARC failed. Passing these checks does not prove Inbox placement.</p>
      {summary.domains.map(item=><div className="deliverability-finding" key={item.domain}>
        <h3>{item.domain}</h3>
        <p>{item.reports} {item.reports===1?'report':'reports'} from {item.reporters} reporting {item.reporters===1?'organisation':'organisations'}: {number(item.passed)} passed, {number(item.failed)} could not be verified. Latest reported period ended {date(item.end)}.</p>
      </div>)}
      <h3>{summary.failed?'Sending sources to review first':'Reported sending sources'}</h3>
      <p>EDCOM recognises servers assigned to this account. Other sources still need identification; an unfamiliar address is not proof of impersonation. Do not automatically authorise it.</p>
      {summary.sources_truncated && <p>The first 100 sources are available below, with authentication failures first. Totals above include all matching saved reports.</p>}
      {summary.sources.slice(0,10).map(source)}
      {summary.sources.length>10 && <details><summary>Show {summary.sources.length-10} more sources</summary>{summary.sources.slice(10).map((item,i)=>source(item,i+10))}</details>}
    </div>}
    <p>EDCOM explains these reports. It does not change DNS, approve senders or unsubscribe contacts based on them.</p>
  </section>;
}
