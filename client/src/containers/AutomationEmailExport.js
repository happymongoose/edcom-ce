import React, {Component} from 'react';
import {Button} from 'react-bootstrap';
import axios from 'axios';
import download from 'js-file-download';
import {convertFromRaw} from 'draft-js';
import {stateToHTML} from 'draft-js-export-html';

const text = value => String(value === undefined || value === null || value === '' ? 'Not set' : value).replace(/[\r\n]+/g, ' ');
const escape = value => String(value || '').split(/(\{\{[\s\S]*?\}\})/g).map(part => part.startsWith('{{') ? part : part.replace(/([\\`*_[\]<>#])/g, '\\$1')).join('');
export function fenced(value, language = '') {
  const source = String(value || '');
  const runs = source.match(/`+/g) || [];
  const fence = '`'.repeat(runs.reduce((longest, run) => Math.max(longest, run.length + 1), 3));
  return fence + language + '\n' + source + '\n' + fence;
}
const field = (label, value) => '- ' + label + ': ' + escape(text(value));
const link = (label, url, image = false) => {
  if (!url) return label;
  const target = String(url);
  if (!/^(https?:|mailto:|tel:|\/|#|\{\{)/i.test(target)) return label + ' (' + escape(target) + ')';
  return (image ? '!' : '') + '[' + label + '](<' + target.replace(/[<>\r\n]/g, char => encodeURIComponent(char)) + '>)';
};

// Template contents are inert and never inserted into the live document.
export function htmlMarkdown(html) {
  const template = document.createElement('template');
  template.innerHTML = String(html || '');
  const render = node => {
    if (node.nodeType === 3) return escape(node.textContent.replace(/\s+/g, ' '));
    if (node.nodeType !== 1 && node.nodeType !== 11) return '';
    const tag = (node.tagName || '').toLowerCase();
    if (['script', 'style', 'head', 'noscript', 'iframe', 'object'].includes(tag)) return '';
    const content = Array.from(node.childNodes).map(render).join('');
    if (tag === 'br') return '\n';
    if (tag === 'a') return link(content.trim() || escape(node.getAttribute('href')), node.getAttribute('href'));
    if (tag === 'img') return link(escape(node.getAttribute('alt') || 'Image'), node.getAttribute('src'), true);
    if (tag === 'strong' || tag === 'b') return '**' + content + '**';
    if (tag === 'em' || tag === 'i') return '*' + content + '*';
    if (/^h[1-6]$/.test(tag)) return '\n\n' + '#'.repeat(Math.min(6, 4 + Number(tag[1]))) + ' ' + content.trim() + '\n\n';
    if (tag === 'li') return '\n' + ((node.parentNode.tagName || '').toLowerCase() === 'ol' ? '1. ' : '- ') + content.trim();
    if (tag === 'pre') return '\n\n' + fenced(node.textContent) + '\n\n';
    if (['p', 'div', 'section', 'article', 'tr', 'table', 'ul', 'ol', 'blockquote'].includes(tag)) return '\n\n' + content.trim() + '\n\n';
    if (tag === 'td' || tag === 'th') return content + ' ';
    if (tag === 'hr') return '\n\n---\n\n';
    return content;
  };
  return render(template.content).replace(/\n[ \t]+/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
}

function partBody(part) {
  if (!part || typeof part !== 'object') return '';
  if (Array.isArray(part)) return part.map(partBody).join('\n\n');
  if (part.content && Array.isArray(part.content.blocks)) {
    try {return htmlMarkdown(stateToHTML(convertFromRaw(part.content)));}
    catch (error) {return 'Rich text could not be converted; see the saved source below.';}
  }
  if (part.customHtml || part.html) return htmlMarkdown(part.customHtml || part.html);
  if (part.type === 'Image') return link(escape(part.alt || 'Image'), part.src, true);
  if (part.type === 'Button') return link(escape(part.text || part.buttonText || 'Button'), part.link || part.buttonLink);
  if (part.parts || part.columns) return partBody(part.parts || part.columns);
  if (part.type === 'Divider') return '---';
  if (part.type === 'Spacer' || part.type === 'Invisible') return '';
  if (typeof part.content === 'string' || part.text) return htmlMarkdown(part.content || part.text);
  return 'Block ' + escape(part.type || 'unknown') + ': see saved source below.';
}

const legacyEmail = email => !email.type && (email.type === '' || Array.isArray(email.parts));
function body(email) {
  if (legacyEmail(email)) return partBody(email.parts || []);
  if (email.type === 'beefree') {
    try {return htmlMarkdown(JSON.parse(email.rawText).html);}
    catch (error) {return 'BeeFree content could not be converted; see the saved source below.';}
  }
  return email.rawText ? htmlMarkdown(email.rawText) : partBody(email.parts || []);
}
function references(automation) {
  const refs = new Map();
  ['draft', 'published'].forEach(version => ((automation[version] || {}).nodes || []).forEach((node, index) => {
    const ids = [node.automation_email_id, node.email_id].concat(node.type === 'if_conditions' ? ((node.condition || {}).items || []).map(item => item.automation_email_id) : []);
    Array.from(new Set(ids.filter(Boolean))).forEach(id => {
      if (!refs.has(id)) refs.set(id, []);
      refs.get(id).push(version + ' step ' + (index + 1) + ' (' + text(node.label || node.id) + ')');
    });
  }));
  return refs;
}
function savedSource(email) {
  return !legacyEmail(email) && email.rawText ? fenced(email.rawText, email.type === 'beefree' ? 'json' : 'html') : fenced(JSON.stringify({parts: email.parts || [], bodyStyle: email.bodyStyle || {}}, null, 2), 'json');
}

export function exportMarkdown(automation, emails, liveEmails = [], experiments = {}, now = new Date()) {
  const refs = references(automation);
  const byId = new Map(emails.map(email => [email.id, email]));
  const used = Array.from(refs.keys()).filter(id => byId.has(id)).map(id => byId.get(id));
  const unused = emails.filter(email => !refs.has(email.id)).sort((a, b) => (a.name || '').localeCompare(b.name || '', undefined, {sensitivity: 'base'}) || a.id.localeCompare(b.id));
  const lines = ['# Automation: ' + escape(text(automation.name)), '', field('Automation ID', automation.id), field('Exported at', now.toISOString()), field('Saved email draft revision', automation.email_draft_revision), field('Published revision', automation.published_revision), field('Published at', automation.published_at), '',
    'Saved email drafts are exported below. Unsaved edits are excluded. Workflow references include the saved draft and published workflow; step numbers follow each saved workflow list. Branch references may share an email. Template variables are preserved without personalisation. Source sections preserve formatting that Markdown cannot reproduce.', ''];
  [['Used emails', used], ['Not used emails', unused]].forEach(([label, group]) => {
    lines.push('## ' + label, '');
    if (!group.length) lines.push('No emails in this section.', '');
    group.forEach(email => {
      lines.push('### Email: ' + escape(text(email.name)), '', field('Email ID', email.id), field('Referenced by', (refs.get(email.id) || []).join('; ') || 'Not used'), field('Delivery service', Array.from(new Set(['draft', 'published'].reduce((out, version) => out.concat(((automation[version] || {}).nodes || []).filter(node => (node.automation_email_id || node.email_id) === email.id && ['send_email', 'send_postmark'].includes(node.type)).map(node => node.type === 'send_postmark' ? 'Postmark' : 'EDCOM account route')), []))).join(', ') || 'Not used by a send step'), field('From name', email.fromname), field('From address', email.fromemail), field('Sender address', email.returnpath), field('Reply-To', email.replyto), field('Delivery route', email.route || automation.route || 'Account configured route'), field('Preheader', email.preheader), field('Track replies on this email', email.track_replies ? 'Yes' : 'No'), field('Automation stop-on-reply setting', automation.stop_on_reply ? 'Yes' : 'No'), field('Reply tags', (email.reply_tags || []).join(', ')), '', '#### Subject lines', '', field('Saved subject', email.subject));
      (experiments[email.id] || []).forEach(test => {
        lines.push('', field('Subject test', text(test.id) + ' / ' + text(test.status)), field('Maximum test sends', test.maximum_sends), field('Test hours', test.hours), field('Selected winner', test.winner_id));
        (test.variants || []).forEach((variant, index) => lines.push(field('Variant ' + (index + 1) + ' (' + text(variant.id) + ')', variant.subject)));
      });
      lines.push('', '#### Body', '', body(email) || 'No body content.', '', '#### Saved source', '', savedSource(email), '');
      const plain = email.plainText || email.plaintext || email.text_body;
      if (plain) lines.push('#### Plain-text alternative', '', fenced(plain), '');
      const live = liveEmails.find(item => item.id === email.id);
      if (live && savedSource(live) !== savedSource(email)) {
        const published = automation.published_at && ((automation.published || {}).nodes || []).some(node => ['send_email', 'send_postmark'].includes(node.type) && (node.automation_email_id || node.email_id) === email.id);
        lines.push('#### ' + (published ? 'Published' : 'Earlier saved') + ' body (differs from saved draft)', '', body(live) || 'No body content.', '', '#### Other saved body source', '', savedSource(live), '');
      }
    });
  });
  const missing = Array.from(refs.keys()).filter(id => !byId.has(id));
  if (missing.length) lines.push('## Unavailable referenced emails', '', ...missing.map(id => field('Email ID', id)), '');
  return lines.join('\n');
}
export function exportFilename(automation) {
  return ((automation.name || 'automation').replace(/[^a-zA-Z0-9_-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 90) || 'automation') + '-' + String(automation.id).replace(/[^a-zA-Z0-9_-]/g, '') + '.md';
}
export async function loadExport(id) {
  const url = '/api/automations/' + encodeURIComponent(id);
  const [automation, emails, live] = await Promise.all([axios.get(url), axios.get('/api/studio/automations/' + encodeURIComponent(id) + '/emails'), axios.get(url + '/emails')]);
  const experiments = {};
  for (let index = 0; index < emails.data.length; index += 4) {
    await Promise.all(emails.data.slice(index, index + 4).map(async email => {experiments[email.id] = (await axios.get(url + '/emails/' + encodeURIComponent(email.id) + '/subject-tests')).data;}));
  }
  return {automation: automation.data, emails: emails.data, liveEmails: live.data, experiments};
}
export default class AutomationEmailExport extends Component {
  state = {loading: false, error: ''};
  unmounted = false;
  componentWillUnmount() {this.unmounted = true;}
  export = async () => {
    if (this.state.loading || this.props.disabled) return;
    this.setState({loading: true, error: ''});
    try {
      const data = await loadExport(this.props.automationId);
      if (this.unmounted) return;
      download(exportMarkdown(data.automation, data.emails, data.liveEmails, data.experiments), exportFilename(data.automation), 'text/markdown;charset=utf-8');
    } catch (error) {
      if (!this.unmounted) this.setState({error: 'Unable to export automation emails. Check your connection and try again. No file was downloaded.'});
    } finally {if (!this.unmounted) this.setState({loading: false});}
  };
  render() {
    return <div style={{margin: '16px 0'}}>
      <Button type="button" onClick={this.export} disabled={this.props.disabled || this.state.loading}>{this.state.loading ? 'Exporting emails…' : 'Export emails (Markdown)'}</Button>
      <p className="help-block">{this.props.archived ? 'Includes used and unused emails. The automation stays archived.' : 'Includes used and unused emails. Save changes first; the download uses saved content.'}</p>
      {this.state.loading && <p role="status">Preparing the Markdown download…</p>}
      {this.state.error && <p role="alert" className="text-danger">{this.state.error}</p>}
    </div>;
  }
}
