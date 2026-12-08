// Navigation describes destinations, never grants access. APIs retain ownership checks.
export const customerNavigation = [
  ['Overview', '/', 'home'], ['Emails', '/workspace/emails', 'mail'],
  ['Automations', '/automations', 'flow'], ['People', '/contacts/all', 'people'],
  ['Images', '/images', 'image'], ['Reports', '/workspace/reports', 'chart'],
];
export const adminNavigation = [
  ['Customers', '/customers', 'people'], ['Sending health', '/deliverability', 'health'],
  ['Domain throttles', '/domainthrottles', 'flow'],
  ['Domains', '/dmarc-reporting', 'globe'], ['Backups', '/backups', 'archive'],
  ['Activity', '/adminlog', 'activity'], ['Settings', '/workspace/settings', 'settings'],
];
export const destinations = [
  ['Emails', 'Broadcasts', '/broadcasts', 'customer'],
  ['Emails', 'Transactional templates', '/transactional/templates', 'customer'],
  ['Emails', 'Transactional messages', '/transactional', 'customer'],
  ['Automations', 'Workflows', '/automations', 'customer'],
  ['Automations', 'Legacy sequences', '/funnels', 'customer'],
  ['People', 'All people', '/contacts/all', 'customer'],
  ['People', 'Lists', '/contacts', 'customer'],
  ['People', 'Tags', '/contacts/alltags', 'customer'],
  ['People', 'Segments', '/segments', 'customer'],
  ['People', 'Suppression', '/suppression', 'customer'],
  ['People', 'Exclusions', '/exclusion', 'customer'],
  ['Settings', 'Sending domains', '/customdomains', 'customer'],
  ['Settings', 'Domain throttles', '/domainthrottles', 'admin'],
  ['Settings', 'API connection', '/connect', 'customer'],
  ['Settings', 'SMTP connection', '/connect/smtp', 'customer'],
  ['Settings', 'Postmark and ntfy connections', '/settings/connections', 'customer'],
  ['Settings', 'Webhooks', '/webhooks', 'customer'],
  ['Settings', 'Zapier', '/zapier', 'customer'],
  ['Settings', 'Pabbly', '/pabbly', 'customer'],
  ['Settings', 'Signup forms and resources', '/forms', 'customer'],
  ['Settings', 'Data exports', '/exports', 'export'],
  ['Settings', 'Customer accounts', '/customers', 'admin'],
  ['Settings', 'Postal routes', '/routes', 'admin'],
  ['Settings', 'Sending servers', '/servers', 'admin'],
  ['Settings', 'Delivery policies', '/policies', 'admin'],
  ['Settings', 'Domain groups', '/domaingroups', 'admin'],
  ['Settings', 'DKIM keys', '/dkim', 'admin'],
  ['Settings', 'IP warmups', '/warmups', 'admin'],
  ['Settings', 'SMTP relays', '/smtprelays', 'admin'],
  ['Settings', 'Mailgun', '/mailgun', 'admin'],
  ['Settings', 'Amazon SES', '/ses', 'admin'],
  ['Settings', 'SparkPost', '/sparkpost', 'admin'],
  ['Settings', 'Easylink', '/easylink', 'admin'],
  ['Settings', 'Customer workspace branding', '/frontends', 'admin'],
  ['Settings', 'Signup settings', '/signupsettings', 'admin'],
  ['Settings', 'Gallery templates', '/gallerytemplates', 'admin'],
  ['Settings', 'Form templates', '/formtemplates', 'admin'],
  ['Settings', 'Beefree templates', '/beefreetemplates', 'admin'],
  ['Reports', 'Customer broadcasts', '/custbcs', 'admin'],
  ['Reports', 'Email delivery', '/emaildelivery', 'admin'],
  ['Reports', 'IP delivery', '/ipdelivery', 'admin'],
  ['Reports', 'Sending health', '/deliverability', 'admin'],
  ['Reports', 'Domain reporting', '/dmarc-reporting', 'admin'],
  ['Reports', 'DMARC reports', '/dmarc-reporting', 'customer'],
  ['Reports', 'Broadcast results', '/broadcasts?tab=1', 'customer'],
  ['Reports', 'Transactional delivery log', '/transactional/log', 'customer'],
  ['Reports', 'Broadcast delivery log', '/broadcasts/log', 'customer'],
  ['Reports', 'Automation delivery log', '/automations/log', 'customer'],
  ['Reports', 'Funnel delivery log', '/funnels/log', 'customer'],
  ['Activity', 'Automation processing', '/automation-processing-status', 'diagnostic'],
  ['Activity', 'Segment triggers', '/automation-segment-trigger-status', 'diagnostic'],
  ['Activity', 'Trigger events', '/automation-trigger-events', 'diagnostic'],
  ['Activity', 'Debug email log', '/debug-email-logs', 'diagnostic'],
  ['Settings', 'Change password', '/changepass', 'all'],
];

export function isAdministration(props) {
  return !!(props.user && props.user.admin === true && !props.loggedInImpersonate);
}
export function visibleDestinations(props) {
  const admin = isAdministration(props), user = props.user || {};
  return destinations.filter(item => item[3] === 'all' ||
    item[3] === (admin ? 'admin' : 'customer') ||
    (item[3] === 'export' && !admin && !user.nodataexport) ||
    (item[3] === 'diagnostic' && !admin && (props.loggedInImpersonate || user.automation_diagnostics_visible === true)));
}
export function activeDestination(path, items) {
  if(path==='/')return '/';
  if(path==='/dmarc-reporting' && items.some(item=>item[1]==='/workspace/reports'))return '/workspace/reports';
  if (path.indexOf('/transactional') === 0 || path.indexOf('/broadcasts') === 0) return '/workspace/emails';
  if (path.indexOf('/funnels') === 0) return '/automations';
  if (/^\/(contacts|segments|suppression|exclusion)(\/|$)/.test(path)) return '/contacts/all';
  const match = items.filter(item => item[1] === path || (item[1] !== '/' && path.indexOf(item[1] + '/') === 0));
  return match.length ? match[0][1] : path.indexOf('/workspace/') === 0 ? path : '/workspace/settings';
}
export function sectionDestinations(path, props) {
  if(isAdministration(props))return [];
  const parent=activeDestination(path,customerNavigation);
  const group={'/workspace/emails':'Emails','/automations':'Automations','/contacts/all':'People'}[parent];
  return group ? visibleDestinations(props).filter(item=>item[0]===group) : [];
}
export function storageRead(storage, key, fallback) {
  try { return storage.getItem(key) || fallback; } catch (e) { return fallback; }
}
