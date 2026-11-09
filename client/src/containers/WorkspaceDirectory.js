import React from 'react';
import { Link } from 'react-router-dom';
import { visibleDestinations, isAdministration } from '../utils/workspaceNavigation';

export default function WorkspaceDirectory(props) {
  const path = props.location.pathname;
  const search = path === '/workspace/search';
  const report = path === '/workspace/reports';
  const help = path === '/workspace/help';
  if(!['/workspace/search','/workspace/reports','/workspace/help','/workspace/settings'].includes(path))return <div className="ed-page"><h1>Page not found</h1><p>This workspace destination does not exist.</p><Link to="/">Return to overview</Link></div>;
  const raw = (props.location.search || '').match(/[?&]q=([^&]*)/);
  let query = '';
  try { query = raw ? decodeURIComponent(raw[1].replace(/\+/g, ' ')).slice(0,160) : ''; } catch (e) { /* malformed URLs remain usable */ }
  const entries = visibleDestinations(props).filter(item => report ? item[0] === 'Reports' : search ?
    (item[0] + ' ' + item[1]).toLowerCase().indexOf(query.toLowerCase()) !== -1 : true);
  const groups = entries.reduce((result, item) => { (result[item[0]] = result[item[0]] || []).push(item); return result; }, {});
  return <div className="ed-page"><div className="ed-page-heading"><div><h1>{help ? 'Help' : search ? 'Search this workspace' : report ? 'Reports' : 'Settings'}</h1><p>{help ? 'Find the right place to complete your task.' : search ? 'Find a destination. Use the search on each list to find individual records.' : report ? 'Choose a report to inspect message results and delivery evidence.' : 'Manage ' + (isAdministration(props) ? 'administration and delivery services.' : 'your sending, audience and account.')}</p></div></div>
    {help && <section className="ed-surface"><h2>A few useful distinctions</h2><p>Draft changes are separate from a live automation. Review and publish deliberately.</p><p>Sending status combines consent and delivery restrictions. An imported address does not establish new consent.</p><p>Accepted by the receiving server describes transport. Inbox placement requires separate evidence.</p><p>Archiving an image keeps existing email links working.</p><a href="https://docs.emaildelivery.com/" target="_blank" rel="noopener noreferrer">Open product documentation</a></section>}
    {search && <p role="status">{query ? 'Results for “' + query + '”' : 'All available destinations'} · {entries.length} destinations</p>}
    {!entries.length && <div className="ed-surface"><h2>No matching destinations</h2><p>Try another search or return to the overview.</p><Link to="/">Go to overview</Link></div>}
    <div className="ed-card-grid">{Object.keys(groups).map(group => <section className="ed-surface" key={group}><h2>{group}</h2>{groups[group].map(item => <Link className="ed-directory-link" key={item[2]} to={item[2]}><span>{item[1]}</span><span aria-hidden="true">→</span></Link>)}</section>)}</div>
  </div>;
}
