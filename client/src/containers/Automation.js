import AutomationEmailEngagement from '../components/AutomationEmailEngagement';
import AlphabeticalSelect from '../components/AlphabeticalSelect';
import DropdownButton from '../components/AlphabeticalDropdownButton';
import PersistentEditorTabs from '../components/PersistentEditorTabs';
import parse from '../utils/parse';
import React, { Component } from "react";
import { Button, FormControl, MenuItem, Modal, Panel, PanelGroup } from "react-bootstrap";
import axios from "axios";
import _ from "underscore";
import moment from "moment";
import Select2 from "../components/AlphabeticalSelect2";
import LoaderButton from "../components/LoaderButton";
import LoaderPanel from "../components/LoaderPanel";
import SaveNavbar from "../components/SaveNavbar";
import withLoadSave from "../components/LoadSave";
import { FormControlLabel, SelectLabel } from "../components/FormControls";
import { EDFormSection, EDFormBox, EDTable, EDTableRow } from "../components/EDDOM";
import fixTag from "../utils/fixtag";
import getvalue from "../utils/getvalue";
import notify from "../utils/notify";
import copyText from "../utils/clipboard";
import { canViewAutomationDiagnostics } from "../utils/automationDiagnostics";
import AutomationPublishReview from "./AutomationPublishReview";
import AutomationExitRules from "./AutomationExitRules";
import AutomationSaveReminder, {shouldRemindAfterSave} from './AutomationSaveReminder';
import AutomationWorkflowEditor, { automationEditorTypeLabel, automationListOptions, automationNodeTargetOptions } from "./AutomationWorkflowEditor";
import {automationTags} from './AutomationTagsField';
import LinkedAutomationPicker from './LinkedAutomationPicker';
import AutomationEmailExport from './AutomationEmailExport';
import AutomationEmailTextTransfer from './AutomationEmailTextTransfer';
import {pendingRemovalContactCount} from './automationPendingRemovals';
import applyUpdate from 'immutability-helper';
import {pruneAutomationDraft} from './automationStructure';

import "react-select2-wrapper/css/select2.css";

function errorMessage(error, fallback) {
  const data = error && error.response && error.response.data;
  if (data) {
    return data.description || data.title || fallback;
  }
  return fallback;
}

function normalizeAutomation(automation) {
  automation.entry = entryPayload(automation.entry || {type: 'manual'});
  automation.reentry = automation.reentry || 'once';
  automation.draft = automation.draft || {};
  automation.draft.nodes = automation.draft.nodes || [];
  return automation;
}

export function normalizeEntryTrigger(trigger) {
  if (trigger && _.contains(['tag_added', 'tag_removed'], trigger.type)) {
    return {
      type: trigger.type,
      tag: trigger.tag || '',
    };
  }
  if (trigger && _.contains(['list_joined', 'list_left'], trigger.type)) {
    return {
      type: trigger.type,
      list_id: trigger.list_id || '',
    };
  }
  if (trigger && _.contains(['segment_entered', 'segment_left'], trigger.type)) {
    return {
      type: trigger.type,
      segment_id: trigger.segment_id || '',
    };
  }
  return {
    type: 'manual',
  };
}

export function entryTriggers(entry) {
  if (entry && entry.type === 'multi') {
    const triggers = _.map(entry.triggers || [], normalizeEntryTrigger);
    return triggers.length ? triggers : [{type: 'manual'}];
  }
  return [normalizeEntryTrigger(entry || {type: 'manual'})];
}

export function entryPayload(entry) {
  const triggers = entryTriggers(entry);
  if (triggers.length > 1) {
    return {
      type: 'multi',
      triggers: triggers,
    };
  }
  const trigger = triggers[0] || {type: 'manual'};
  return normalizeEntryTrigger(trigger);
}

function triggerPayloadForType(type, current, lists, segments) {
  if (_.contains(['tag_added', 'tag_removed'], type)) {
    return {
      type: type,
      tag: (current && current.tag) || '',
    };
  }
  if (_.contains(['list_joined', 'list_left'], type)) {
    return {
      type: type,
      list_id: (current && current.list_id) || (lists.length ? lists[0].id : ''),
    };
  }
  if (_.contains(['segment_entered', 'segment_left'], type)) {
    return {
      type: type,
      segment_id: (current && current.segment_id) || (segments.length ? segments[0].id : ''),
    };
  }
  return {
    type: 'manual',
  };
}

function replaceEntryTrigger(entry, index, trigger) {
  const triggers = entryTriggers(entry);
  triggers[index] = trigger;
  return entryPayload({type: 'multi', triggers: triggers});
}

function addEntryTriggerToEntry(entry, trigger) {
  const triggers = entryTriggers(entry).concat([trigger]);
  return entryPayload({type: 'multi', triggers: triggers});
}

function removeEntryTriggerFromEntry(entry, index) {
  const triggers = entryTriggers(entry);
  triggers.splice(index, 1);
  return entryPayload({type: 'multi', triggers: triggers.length ? triggers : [{type: 'manual'}]});
}

function entryTagValues(entry) {
  return _.chain(entryTriggers(entry))
    .filter(trigger => _.contains(['tag_added', 'tag_removed'], trigger.type) && trigger.tag)
    .pluck('tag')
    .value();
}

function triggerOptions() {
  return [
    {id: 'manual', name: 'Manual'},
    {id: 'tag_added', name: 'Tag added'},
    {id: 'tag_removed', name: 'Tag removed'},
    {id: 'list_joined', name: 'Joined list'},
    {id: 'list_left', name: 'Left list'},
    {id: 'segment_entered', name: 'Entered segment'},
    {id: 'segment_left', name: 'Left segment'},
  ];
}

function patchPayload(data) {
  return {
    name: data.name,
    entry: entryPayload(data.entry),
    reentry: data.reentry || 'once',
    ...(data.exit_rules !== undefined ? {exit_rules: data.exit_rules} : {}),
    ...(data.stop_on_reply !== undefined ? {stop_on_reply: !!data.stop_on_reply} : {}),
    ...(data.reply_stop_sources !== undefined ? {reply_stop_sources: data.reply_stop_sources} : {}),
    ...(data.reply_node_id !== undefined ? {reply_node_id: data.reply_node_id || null} : {}),
    ...(data.contact_migration_plans_enabled && data.contact_migration_plan !== undefined ? {contact_migration_plan: data.contact_migration_plan} : {}),
    draft: {
      nodes: data.draft.nodes,
      ...(data.draft.moves ? {moves: data.draft.moves} : {}),
    },
  };
}

export function automationEmailUsage(data = {}, emails = []) {
  const referenced = new Set([].concat((data.draft || {}).nodes || [], (data.published || {}).nodes || [])
    .reduce((ids, node) => ids.concat([node.automation_email_id, node.email_id], node.type === 'if_conditions' ? ((node.condition || {}).items || []).map(item => item.automation_email_id) : []), []).filter(Boolean));
  return [
    {name: 'Used', description: 'Referenced by the draft or published workflow.', emails: emails.filter(email => referenced.has(email.id))},
    {name: 'Not used', description: 'Not referenced by the draft or published workflow. Save draft changes before deleting an email you have just removed from a step.', emails: emails.filter(email => !referenced.has(email.id))},
  ];
}

export function canReEnrolAutomation(data) {
  if(data.archived)return false;
  const published = data.published || {};
  return published.reentry === 'multiple' || data.reentry === 'multiple';
}

export function isTerminalEnrolmentStatus(status) {
  return _.contains(['completed', 'exited', 'cancelled'], status);
}

export function isActiveEnrolmentStatus(status) {
  return _.contains(['ready', 'waiting', 'held', 'paused_ready', 'paused_waiting', 'running'], status);
}

function contactKey(enrolment) {
  return enrolment.contact_id || enrolment.contact_email;
}

export function automationEnrolmentCounts(enrolments) {
  const contacts = _.groupBy(enrolments || [], contactKey);
  const activeContacts = _.filter(_.values(contacts), group =>
    _.some(group, enrolment => isActiveEnrolmentStatus(enrolment.status))
  );
  return {
    active: activeContacts.length,
    enrolled: _.keys(contacts).length,
  };
}

export function automationImpersonatedHref(path, impersonateId) {
  if (!impersonateId) {
    return path;
  }
  return path + (path.indexOf('?') === -1 ? '?' : '&') + 'impersonate=' + encodeURIComponent(impersonateId);
}

export function automationNodeContactIds(node) {
  // Enrolments retain the stable ID from the published workflow. Draft order is
  // presentation-only and must never be used to associate live occupancy.
  return node && node.id ? [node.id] : [];
}

export function automationNodeContactCount(node, draftNodes, publishedNodes, summary) {
  const counts = (summary && summary.nodes) || {};
  return _.reduce(
    automationNodeContactIds(node),
    (total, nodeId) => total + (counts[nodeId] || 0),
    0
  );
}

export function automationNodeContactFilterId(node, draftNodes, publishedNodes) {
  return automationNodeContactIds(node)[0];
}

export function automationNodeContactFilterParam(node, draftNodes, publishedNodes, summary) {
  return {
    key: 'node_id',
    value: automationNodeContactFilterId(node, draftNodes, publishedNodes),
  };
}

export function displayAutomationEnrolments(enrolments) {
  return _.chain(enrolments)
    .groupBy(contactKey)
    .map(group => {
      const ready = _.filter(group, enrolment => enrolment.status === 'ready');
      if (ready.length) {
        return _.max(ready, enrolment => moment(enrolment.created || 0).valueOf());
      }

      return _.max(group, enrolment => moment(enrolment.created || 0).valueOf());
    })
    .sortBy(enrolment => moment(enrolment.created || 0).valueOf())
    .value();
}

function formatDebugTime(value) {
  return value ? moment(value).format('lll') : '';
}

export function automationHistoryLog(history, options) {
  const events = options && options.newestFirst ?
    ((history && history.events) || []).slice().reverse()
  :
    (history && history.events) || [];
  if (!events.length) {
    return 'No automation history yet.';
  }

  return _.map(events, event => {
    const parts = [
      formatDebugTime(event.created),
      event.contact_email || 'unknown contact',
      'enrolment ' + event.enrolment_id,
    ];

    if (event.type === 'enrolment') {
      parts.push('enrolled');
      if(event.delivery_provider)parts.push('provider='+event.delivery_provider);
      if(event.provider_attempt_state)parts.push('provider_acceptance='+event.provider_attempt_state);
      if(event.delivery_confirmed===false || event.device_receipt_confirmed===false)parts.push('delivery_or_device_receipt=unconfirmed');
      parts.push('status=' + (event.status || ''));
      parts.push('source=' + (event.source || ''));
      parts.push('current_node=' + (event.current_node_id || ''));
      if (event.wake_at) {
        parts.push('wake_at=' + event.wake_at);
      }
      if (event.paused_at) {
        parts.push('paused_at=' + event.paused_at);
      }
      if (event.resumed_at) {
        parts.push('resumed_at=' + event.resumed_at);
      }
      if (event.remaining_seconds !== undefined && event.remaining_seconds !== null) {
        parts.push('remaining_seconds=' + event.remaining_seconds);
      }
    } else if (event.type === 'rule_exit') {
      parts.push(event.rule_type === 'replied' ? 'Stopped: replied to ' + (event.email_name || 'automation email') : 'exited by rule ' + (event.rule_index + 1) + ' (' + event.rule_type + ')');
      parts.push('source=' + event.source);
    } else if (event.type === 'engagement') {
      parts.push('engagement ' + (event.event_type || ''));
      if (event.automation_email_id) {
        parts.push('automation_email=' + event.automation_email_id);
      }
      if (event.automation_email_name) {
        parts.push('email_name="' + event.automation_email_name + '"');
      }
      if (event.subject) {
        parts.push('subject="' + event.subject + '"');
      }
      if (event.send_step_run_id) {
        parts.push('send_step=' + event.send_step_run_id);
      }
      if (event.link_url) {
        parts.push('link=' + event.link_url);
      }
      if (event.link_index !== undefined && event.link_index !== null) {
        parts.push('link_index=' + event.link_index);
      }
      if (event.inferred) {
        parts.push('inferred=true');
      }
      if (event.inferred_from_event_type) {
        parts.push('inferred_from=' + event.inferred_from_event_type);
      }
    } else {
      parts.push('step ' + (event.node_type || '') + ' ' + (event.node_id || ''));
      if (event.action) {
        parts.push('action=' + event.action);
      }
      if (event.node_label) {
        parts.push('"' + event.node_label + '"');
      }
      if (event.tag) {
        parts.push('tag=' + event.tag);
      } else if (event.tags && event.tags.length) {
        parts.push('tags=' + event.tags.join(', '));
      }
      if (event.wait_until) parts.push('wait_until=' + event.wait_until);
      if (event.list_id) {
        parts.push('list=' + event.list_id);
      }
      if (event.list_name) {
        parts.push('list_name="' + event.list_name + '"');
      }
      if (event.added !== undefined && event.added !== null) {
        parts.push('added=' + event.added);
      }
      if (event.removed !== undefined && event.removed !== null) {
        parts.push('removed=' + event.removed);
      }
      if (event.wake_at) {
        parts.push('wake_at=' + event.wake_at);
      }
      if (event.skipped) {
        parts.push('skipped=true');
      }
      if (event.result !== undefined && event.result !== null) {
        parts.push('result=' + event.result);
      }
      if (event.branch) {
        parts.push('branch=' + event.branch);
      }
      if (event.target_node_id) {
        parts.push('target=' + event.target_node_id);
      }
      if (event.automation_email_id) {
        parts.push('automation_email=' + event.automation_email_id);
      }
      if (event.automation_email_name) {
        parts.push('email_name="' + event.automation_email_name + '"');
      }
      if (event.subject) {
        parts.push('subject="' + event.subject + '"');
      }
      if (event.recipient_email) {
        parts.push('recipient=' + event.recipient_email);
      }
      if (event.route_id) {
        parts.push('route=' + event.route_id);
      }
      if (event.sent !== undefined && event.sent !== null) {
        parts.push('sent=' + event.sent);
      }
      if (event.throttled) {
        parts.push('Email skipped: already sent to this contact in the last 24 hours');
      }
      if (event.email_delivery_status) {
        parts.push('delivery=' + event.email_delivery_status);
      }
      if(event.delivery_provider)parts.push('provider='+event.delivery_provider);
      if(event.provider_attempt_state)parts.push('provider_acceptance='+event.provider_attempt_state);
      if(event.delivery_confirmed===false || event.device_receipt_confirmed===false)parts.push('delivery_or_device_receipt=unconfirmed');
      parts.push('status=' + (event.status || ''));
      if (event.error) {
        parts.push('error=' + event.error);
      }
    }

    parts.push('revision=' + (event.published_revision || ''));
    return parts.join(' | ');
  }).join('\n');
}

export function automationHistoryForEnrolment(history, enrolmentId) {
  return {
    enrolments: _.filter((history && history.enrolments) || [], enrolment => enrolment.id === enrolmentId),
    events: _.filter((history && history.events) || [], event => event.enrolment_id === enrolmentId),
  };
}

export function automationHistoryLogForEnrolment(history, enrolmentId) {
  return automationHistoryLog(automationHistoryForEnrolment(history, enrolmentId));
}

export function automationHistoryContacts(history) {
  return sortAutomationHistoryContacts(_.chain((history && history.enrolments) || [])
    .groupBy(enrolment => enrolment.contact_email || 'unknown contact')
    .map((enrolments, email) => {
      const sortedEnrolments = _.chain(enrolments)
        .sortBy(enrolment => moment(enrolment.created || 0).valueOf())
        .reverse()
        .value();
      return {
        id: email,
        email: email,
        latest_created: sortedEnrolments.length ? sortedEnrolments[0].created : null,
        enrolments: sortedEnrolments,
      };
    })
    .value(), 'recent_desc');
}

export function filterAutomationHistoryContacts(contacts, search) {
  const term = (search || '').trim().toLowerCase();
  if (!term) {
    return contacts || [];
  }
  return _.filter(contacts || [], contact => (contact.email || '').toLowerCase().indexOf(term) !== -1);
}

export function sortAutomationHistoryContacts(contacts, sort) {
  const mode = sort || 'recent_desc';
  const normalizedContacts = contacts || [];
  const byEmail = contact => (contact.email || '').toLowerCase();
  const latest = contact => moment(contact.latest_created || ((contact.enrolments || [])[0] || {}).created || 0).valueOf();

  if (mode === 'email_asc') {
    return _.sortBy(normalizedContacts, byEmail);
  }
  if (mode === 'email_desc') {
    return _.sortBy(normalizedContacts, byEmail).reverse();
  }
  if (mode === 'recent_asc') {
    return _.sortBy(normalizedContacts, latest);
  }
  return _.sortBy(normalizedContacts, latest).reverse();
}

export function paginateAutomationHistoryContacts(contacts, page, pageSize) {
  const size = pageSize || 50;
  const total = (contacts || []).length;
  const totalPages = Math.max(1, Math.ceil(total / size));
  const currentPage = Math.min(Math.max(parseInt(page, 10) || 1, 1), totalPages);
  const start = (currentPage - 1) * size;
  return {
    contacts: (contacts || []).slice(start, start + size),
    page: currentPage,
    pageSize: size,
    total: total,
    totalPages: totalPages,
  };
}

export function automationEnrolmentAction(enrolment, automation, now) {
  if (_.contains(['held', 'paused_ready', 'paused_waiting'], enrolment.status)) {
    return {
      type: 'none',
      label: '',
      disabled: true,
    };
  }

  if (enrolment.status === 'ready') {
    return {
      type: 'run_next',
      label: 'Run next test',
      disabled: false,
    };
  }

  if (enrolment.status === 'waiting') {
    const wakeAt = enrolment.wake_at && moment(enrolment.wake_at);
    if (wakeAt && wakeAt.isValid() && wakeAt.isSameOrBefore(now || moment())) {
      return {
        type: 'continue_wait',
        label: 'Continue test',
        disabled: false,
      };
    }
    return {
      type: 'skip_wait',
      label: 'Move to next node',
      waitLabel: 'Waiting until ' + (wakeAt && wakeAt.isValid() ? wakeAt.format('lll') : ''),
      disabled: false,
    };
  }

  if (canReEnrolAutomation(automation) && isTerminalEnrolmentStatus(enrolment.status)) {
    return {
      type: 'reenrol',
      label: 'Run automation again',
      disabled: false,
    };
  }

  return {
    type: 'none',
    label: '',
    disabled: true,
  };
}

class Automation extends Component {
  constructor(props) {
    super(props);

    this.state = {
      isPublishing: false,
      saveReminder: null,
      isPausing: false,
      isEnrolling: false,
      runningEnrolmentId: null,
      reenrollingEnrolmentId: null,
      enrolEmail: '',
      enrolmentSearch: '',
      enrolmentSearchResults: null,
      isSearchingEnrolments: false,
      isCreatingEmail: false,
      deletingEmailId: null,
      emailToDelete: null,
      emailDeleteError: null,
      duplicatingEmailId: null,
      showEmailCopyModal: false,
      emailCopySources: [],
      emailCopyFilter: 'all',
      emailCopySearch: '',
      isLoadingEmailCopySources: false,
      copyingEmailSourceId: null,
      historyContactSearch: '',
      historyContactPage: 1,
      historyContactSort: 'recent_desc',
      isRefreshingPreflight: false,
    };
  }

  goBack = () => {
    if (this.state.isPublishing) return;
    this.props.history.push('/automations');
  }

  componentDidUpdate(previous) {
    if (previous.data.published_revision !== this.props.data.published_revision && this.state.emailPublicationPending !== undefined) {
      this.setState({emailPublicationPending: undefined});
    }
  }

  componentWillUnmount() {this.disposed=true;}

  restoreArchived = async () => {
    if(this.state.isRestoring)return;
    this.setState({isRestoring:true});
    try {
      await axios.post('/api/automations/'+this.props.id+'/restore');
      if(!this.disposed)await this.props.reload();
    } catch(error) {if(!this.disposed)notify.show(errorMessage(error,'Unable to restore automation'),'error');}
    finally {if(!this.disposed)this.setState({isRestoring:false});}
  }

  handleChange = event => {
    this.props.update({[event.target.id]: {$set: getvalue(event)}});
  }

  enrolEmailChange = event => {
    this.setState({enrolEmail: event.target.value});
  }

  enrolmentSearchChange = event => {
    this.setState({enrolmentSearch: event.target.value});
  }

  searchEnrolments = async event => {
    event.preventDefault();
    const search = this.state.enrolmentSearch.trim();
    if (!search) {
      this.setState({enrolmentSearchResults: null});
      return;
    }

    this.setState({isSearchingEnrolments: true});
    try {
      const response = await axios.get('/api/automations/' + this.props.id + '/enrolments', {
        params: {
          view: 'all',
          search: search,
          page_size: 50,
        },
      });
      this.setState({enrolmentSearchResults: response.data});
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to search enrolments'), 'error');
    } finally {
      this.setState({isSearchingEnrolments: false});
    }
  }

  historyContactSearchChange = event => {
    this.setState({
      historyContactSearch: event.target.value,
      historyContactPage: 1,
    });
  }

  historyContactPageChange = page => {
    this.setState({historyContactPage: page});
  }

  historyContactSortChange = event => {
    this.setState({
      historyContactSort: event.target.value,
      historyContactPage: 1,
    });
  }

  entryTypeChange = (index, event) => {
    const type = getvalue(event);
    const lists = this.props.lists || [];
    const segments = this.props.segments || [];
    const current = entryTriggers(this.props.data.entry)[index] || {};
    this.props.update({
      entry: {$set: replaceEntryTrigger(
        this.props.data.entry,
        index,
        triggerPayloadForType(type, current, lists, segments),
      )},
    });
  }

  entryTagChange = (index, event) => {
    this.props.update({
      entry: {$set: replaceEntryTrigger(
        this.props.data.entry,
        index,
        {
          ...entryTriggers(this.props.data.entry)[index],
          tag: event.params.data.id,
        },
      )},
    });
  }

  entryListChange = (index, event) => {
    this.props.update({
      entry: {$set: replaceEntryTrigger(
        this.props.data.entry,
        index,
        {
          ...entryTriggers(this.props.data.entry)[index],
          list_id: getvalue(event),
        },
      )},
    });
  }

  entrySegmentChange = (index, event) => {
    this.props.update({
      entry: {$set: replaceEntryTrigger(
        this.props.data.entry,
        index,
        {
          ...entryTriggers(this.props.data.entry)[index],
          segment_id: getvalue(event),
        },
      )},
    });
  }

  addEntryTrigger = type => {
    const lists = this.props.lists || [];
    const segments = this.props.segments || [];
    this.props.update({
      entry: {$set: addEntryTriggerToEntry(
        this.props.data.entry,
        triggerPayloadForType(type, {}, lists, segments),
      )},
    });
  }

  removeEntryTrigger = index => {
    this.props.update({
      entry: {$set: removeEntryTriggerFromEntry(this.props.data.entry, index)},
    });
  }

  tagData() {
    const tags = this.props.tags || [];
    const nodes = (this.props.data.draft && this.props.data.draft.nodes) || [];
    const draftTags = _.flatten(nodes.filter(node => _.contains(['add_tag', 'remove_tag', 'if_has_tag'], node.type)).map(automationTags)).filter(Boolean);
    const entryTags = entryTagValues(this.props.data.entry);

    return _.map(_.uniq(tags.concat(draftTags).concat(entryTags)), tag => ({id: tag, text: tag}));
  }

  segmentOptions() {
    return _.map(this.props.segments || [], segment => ({
      id: segment.id,
      name: segment.name || segment.id,
    }));
  }

  listOptions() {
    return automationListOptions(this.props.lists || []);
  }

  renderEntryTrigger(trigger, index, count) {
    return (
      <div key={index} className="automation-entry-trigger" style={{borderBottom: '1px solid #eee', paddingBottom: '12px', maxWidth: '720px'}}>
        <div style={{display: 'flex', alignItems: 'flex-start', gap: '12px'}}>
          <div style={{width: '260px'}}>
            <SelectLabel
              id="type"
              label={index === 0 ? 'Entry trigger' : 'Additional trigger'}
              obj={trigger}
              onChange={event => this.entryTypeChange(index, event)}
              options={triggerOptions()}
            />
          </div>
          {
            (count > 1 || trigger.type !== 'manual') ?
              <Button
                bsStyle="link"
                style={{marginTop: '27px'}}
                onClick={() => this.removeEntryTrigger(index)}
              >
                Remove
              </Button>
            :
              null
          }
        </div>
        {
          _.contains(['tag_added', 'tag_removed'], trigger.type) ?
            <div style={{maxWidth: '360px'}}>
              <label>Trigger tag</label>
              <Select2
                data={this.tagData()}
                value={trigger.tag || ''}
                onSelect={event => this.entryTagChange(index, event)}
                style={{width:'100%'}}
                options={{
                  placeholder: 'Select or create tag',
                  tags: true,
                  createTag: function (params) {
                    const fixed = fixTag(params.term);
                    if (!fixed) {
                      return null;
                    }
                    return {
                      id: fixed,
                      text: fixed,
                    };
                  }
                }}
              />
            </div>
          :
            _.contains(['list_joined', 'list_left'], trigger.type) ?
              (this.listOptions().length ?
                <div style={{maxWidth: '360px'}}>
                  <SelectLabel
                    id="list_id"
                    label="Trigger list"
                    obj={trigger}
                    onChange={event => this.entryListChange(index, event)}
                    options={this.listOptions()}
                    emptyVal="Select list"
                  />
                </div>
              :
                <p className="help-block">Create a contact list before selecting this trigger.</p>
              )
            :
              _.contains(['segment_entered', 'segment_left'], trigger.type) ?
                (this.segmentOptions().length ?
                  <div style={{maxWidth: '360px'}}>
                    <SelectLabel
                      id="segment_id"
                      label="Trigger segment"
                      obj={trigger}
                      onChange={event => this.entrySegmentChange(index, event)}
                      options={this.segmentOptions()}
                      emptyVal="Select segment"
                    />
                  </div>
                :
                  <p className="help-block">Create a segment before selecting this trigger.</p>
                )
              :
                <p>Contacts can be added manually from this automation or from a contact/list action.</p>
        }
      </div>
    );
  }

  hasDraftCleanup = () => !_.isEqual(this.props.data.draft, pruneAutomationDraft(this.props.data));

  prepareDraft = () => this.hasDraftCleanup() ? new Promise(resolve =>
    this.props.update({draft: {$set: pruneAutomationDraft(this.props.data)}}, resolve)) : Promise.resolve();

  changeReplySettings = patch => this.props.update({$apply: current => {
    const next={...current,...patch};
    if(!next.stop_on_reply)next.reply_node_id=null;
    return current.stop_on_reply && (!next.stop_on_reply || current.reply_node_id!==next.reply_node_id) ?
      {...next,draft:pruneAutomationDraft(next)} : next;
  }});

  updateWorkflow = (spec, callback) => this.props.update({$apply: current => {
    const next=applyUpdate(current,spec), reply=current.reply_node_id;
    if(reply && current.draft.nodes.some(node=>node.id===reply) && !next.draft.nodes.some(node=>node.id===reply)){
      next.reply_node_id=null;
      next.draft=pruneAutomationDraft(next);
    }
    return next;
  }},callback);

  save = async () => {
    try {
      if(this.hasDraftCleanup())await this.prepareDraft();
      await this.props.save(patchPayload(this.props.data));
      notify.show('Automation saved', 'success');
      return true;
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to save automation'), 'error');
      return false;
    }
  }

  hasPublicationChanges = () => this.props.isDirty || this.hasDraftCleanup() ||
    (this.props.savedData || this.props.data).publication_pending !== false || this.state.emailPublicationPending === true;

  migrationChoices = () => {
    const data = this.props.data || {};
    const plan = data.contact_migration_plan;
    if (!plan || plan.published_revision !== data.published_revision) return {};
    const nodes = (data.draft || {}).nodes || [], published = (data.published || {}).nodes || [];
    return Object.keys(plan.resolutions || {}).reduce((out, id) => {
      const choice = plan.resolutions[id];
      if (published.some(node => node.id === id) && !nodes.some(node => node.id === id) &&
          (choice.action === 'exit' || nodes.some(node => node.id === choice.destination_node_id))) out[id] = choice;
      return out;
    }, Object.create(null));
  };

  chooseContactMigration = (id, choice) => {
    this.props.update({contact_migration_plan: {$set: {published_revision: this.props.data.published_revision || 0,
      resolutions: {...this.migrationChoices(), [id]: choice}}}});
  };

  publish = async () => { if (!this.state.exitRuleEditing && this.hasPublicationChanges()) {if(this.hasDraftCleanup())await this.prepareDraft();this.publishReview.begin();} };

  pause = async () => {
    this.setState({isPausing: true});

    try {
      await axios.post('/api/automations/' + this.props.id + '/pause');
      notify.show('Automation paused', 'success');
      await this.props.reload();
      await this.props.reloadExtra();
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to pause automation'), 'error');
    } finally {
      this.setState({isPausing: false});
    }
  }

  resume = async () => {
    this.setState({isPausing: true});

    try {
      await axios.post('/api/automations/' + this.props.id + '/resume');
      notify.show('Automation resumed', 'success');
      await this.props.reload();
      await this.props.reloadExtra();
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to resume automation'), 'error');
    } finally {
      this.setState({isPausing: false});
    }
  }

  enrolContact = async event => {
    event.preventDefault();
    event.stopPropagation();

    const email = this.state.enrolEmail.trim();
    if (!email) {
      return;
    }

    this.setState({isEnrolling: true});
    try {
      await axios.post('/api/automations/' + this.props.id + '/enrolments', {email: email});
      notify.show('Contact enrolled', 'success');
      this.setState({enrolEmail: ''});
      await this.props.reloadExtra();
      if (this.state.enrolmentSearchResults && this.state.enrolmentSearch.trim()) {
        await this.searchEnrolments({preventDefault: () => {}});
      }
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to enrol contact'), 'error');
    } finally {
      this.setState({isEnrolling: false});
    }
  }

  runNext = async (enrolment, options) => {
    this.setState({runningEnrolmentId: enrolment.id});

    try {
      const url = '/api/automations/' + this.props.id + '/enrolments/' + enrolment.id + '/run-next' +
        (options && options.skip_wait ? '?skip_wait=true' : '');
      await axios.post(url, options || {});
      notify.show(options && options.skip_wait ? 'Automation wait skipped' : 'Automation test step ran', 'success');
      await this.props.reloadExtra();
      if (this.state.enrolmentSearchResults && this.state.enrolmentSearch.trim()) {
        await this.searchEnrolments({preventDefault: () => {}});
      }
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to run next automation step'), 'error');
    } finally {
      this.setState({runningEnrolmentId: null});
    }
  }

  copyHistoryLog = (log, event) => {
    if (event) {
      event.preventDefault();
      event.stopPropagation();
    }
    if (copyText(log)) {
      notify.show('Debug history copied to clipboard', 'success');
    } else {
      notify.show('Error accessing clipboard', 'error');
    }
  }

  reEnrolContact = async enrolment => {
    this.setState({reenrollingEnrolmentId: enrolment.id});

    try {
      await axios.post('/api/automations/' + this.props.id + '/enrolments', {email: enrolment.contact_email});
      notify.show('Automation test restarted', 'success');
      await this.props.reloadExtra();
      if (this.state.enrolmentSearchResults && this.state.enrolmentSearch.trim()) {
        await this.searchEnrolments({preventDefault: () => {}});
      }
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to restart automation test'), 'error');
    } finally {
      this.setState({reenrollingEnrolmentId: null});
    }
  }

  canReEnrol() {
    return canReEnrolAutomation(this.props.data);
  }

  createEmail = async type => {
    this.setState({isCreatingEmail: true});
    try {
      const email = (await axios.post('/api/automations/' + this.props.id + '/emails', {type: type})).data;
      notify.show('Automation email created', 'success');
      this.props.history.push('/automations/' + this.props.id + '/emails/' + email.id);
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to create automation email'), 'error');
    } finally {
      this.setState({isCreatingEmail: false});
    }
  }

  openEmailCopyModal = async () => {
    this.setState({
      showEmailCopyModal: true,
      emailCopyFilter: 'all',
      emailCopySearch: '',
    }, this.loadEmailCopySources);
  }

  closeEmailCopyModal = () => {
    if (this.state.copyingEmailSourceId) {
      return;
    }
    this.setState({showEmailCopyModal: false});
  }

  emailCopyFilterChange = event => {
    this.setState({emailCopyFilter: event.target.value}, this.loadEmailCopySources);
  }

  emailCopySearchChange = event => {
    this.setState({emailCopySearch: event.target.value});
  }

  searchEmailCopySources = event => {
    event.preventDefault();
    this.loadEmailCopySources();
  }

  loadEmailCopySources = async () => {
    this.setState({isLoadingEmailCopySources: true});
    try {
      const response = await axios.get('/api/automations/' + this.props.id + '/email-copy-sources', {
        params: {
          source_filter: this.state.emailCopyFilter,
          q: this.state.emailCopySearch.trim(),
        },
      });
      this.setState({emailCopySources: response.data});
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to load automation email sources'), 'error');
    } finally {
      this.setState({isLoadingEmailCopySources: false});
    }
  }

  createEmailFromSource = async source => {
    this.setState({copyingEmailSourceId: source.source_id});
    try {
      const email = (await axios.post((this.props.workspacePreview?'/api/studio/automations/':'/api/automations/') + this.props.id + '/emails/from-source', {
        source_type: source.source_type,
        source_id: source.source_id,
      })).data;
      notify.show('Automation email copied', 'success');
      this.setState({showEmailCopyModal: false});
      this.props.history.push('/automations/' + this.props.id + '/emails/' + email.id);
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to copy automation email'), 'error');
    } finally {
      this.setState({copyingEmailSourceId: null});
    }
  }

  editEmail = async email => {
    if (this.openingEmail) return;
    this.openingEmail = true;
    try {
      if (await this.save()) this.props.history.push('/automations/' + this.props.id + '/emails/' + email.id);
    } finally {
      this.openingEmail = false;
    }
  }

  editStepEmail=async(emailId,nodeId)=>{
    if(!(this.props.emails || []).some(email=>email.id===emailId))return;
    if(await this.save())this.props.history.push('/automations/'+this.props.id+'/emails/'+emailId+'?step='+encodeURIComponent(nodeId));
  };

  duplicateEmail = async email => {
    this.setState({duplicatingEmailId: email.id});
    try {
      await axios.post((this.props.workspacePreview?'/api/studio/automations/':'/api/automations/') + this.props.id + '/emails/' + email.id + '/duplicate');
      notify.show('Automation email duplicated', 'success');
      await this.props.reloadExtra();
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to duplicate automation email'), 'error');
    } finally {
      this.setState({duplicatingEmailId: null});
    }
  }

  requestDeleteEmail = email => {
    if (this.state.emailToDelete || this.state.isCreatingEmail || this.state.deletingEmailId || this.state.duplicatingEmailId || this.state.copyingEmailSourceId) return;
    this._emailDeleteFocusId = 'automation-email-actions-' + email.id;
    this.setState({emailToDelete: email, emailDeleteError: null});
  }

  restoreEmailActionFocus = () => {
    if (!this._emailDeleteFocusId) return;
    const target = document.getElementById(this._emailDeleteFocusId) || document.getElementById('automation-email-create-dropdown');
    this._emailDeleteFocusId = null;
    if (target && !target.disabled) target.focus();
  }

  cancelDeleteEmail = () => {
    if (!this._deletingEmail) this.setState({emailToDelete: null, emailDeleteError: null});
  }

  deleteEmail = async email => {
    if (this._deletingEmail || !email || !this.state.emailToDelete || this.state.emailToDelete.id !== email.id) return;
    if (!(this.props.emails || []).some(current => current.id === email.id)) {
      this.setState({emailDeleteError: 'This email is no longer available. Cancel and refresh the list.'});
      return;
    }
    this._deletingEmail = true;
    this.setState({deletingEmailId: email.id});
    try {
      await axios.delete('/api/automations/' + this.props.id + '/emails/' + email.id);
      this.setState({emailToDelete: null, emailDeleteError: null});
      notify.show('Automation email deleted', 'success');
      await this.props.reloadExtra();
    } catch (error) {
      this.setState({emailDeleteError: errorMessage(error, 'Unable to delete automation email')});
      notify.show(errorMessage(error, 'Unable to delete automation email'), 'error');
    } finally {
      this._deletingEmail = false;
      this.setState({deletingEmailId: null});
    }
  }

  refreshPreflight = async () => {
    this.setState({isRefreshingPreflight: true});
    try {
      await this.props.reloadExtra();
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to refresh email sending readiness'), 'error');
    } finally {
      this.setState({isRefreshingPreflight: false});
    }
  }

  displayEnrolments(enrolments) {
    return displayAutomationEnrolments(enrolments);
  }

  impersonatedHref(path) {
    return automationImpersonatedHref(path, this.props.loggedInImpersonate);
  }

  renderEnrolmentTable(enrolments, emptyMessage) {
    const data = this.props.data;
    const displayEnrolments = this.displayEnrolments(enrolments);

    if (!displayEnrolments.length) {
      return (
        <div className="text-center space-top-sm">
          <h4>{emptyMessage}</h4>
        </div>
      );
    }

    return (
      <EDTable className="growing-margin-left" minWidth="600px" maxWidth="1024px">
        <thead>
          <tr>
            <th>Contact</th>
            <th>Status</th>
            <th>Current Node</th>
            <th>Source</th>
            <th>Created</th>
            <th></th>
          </tr>
        </thead>
        {
          _.map(displayEnrolments, (enrolment, index) =>
            {
              const action = automationEnrolmentAction(enrolment, data);
              return (
                <EDTableRow key={enrolment.id} index={index}>
                  <td>
                    <h4 style={{whiteSpace: 'nowrap'}}>{enrolment.contact_email}</h4>
                  </td>
                  <td>
                    <h4 style={{whiteSpace: 'nowrap'}}>{enrolment.subject_gate && ['ready', 'paused_ready', 'held'].indexOf(enrolment.status) >= 0 ? 'Waiting for subject-test winner (' + enrolment.status + ')' : enrolment.status}</h4>
                  </td>
                  <td>
                    <h4 style={{whiteSpace: 'nowrap'}}>{enrolment.current_node_id}</h4>
                  </td>
                  <td>
                    <h4 style={{whiteSpace: 'nowrap'}}>{enrolment.source}</h4>
                  </td>
                  <td>
                    <h4 style={{whiteSpace: 'nowrap'}}>
                      {enrolment.created ? moment(enrolment.created).format('lll') : ''}
                    </h4>
                  </td>
                  <td className="last-cell" style={{minWidth: '150px'}}>
                    {
                      action.type === 'run_next' || action.type === 'continue_wait' ?
                        <Button
                          bsSize="small"
                          disabled={this.state.runningEnrolmentId === enrolment.id}
                          onClick={this.runNext.bind(this, enrolment)}
                        >
                          {
                            this.state.runningEnrolmentId === enrolment.id ?
                              'Running...'
                            :
                              action.label
                          }
                        </Button>
                      :
                        action.type === 'skip_wait' ?
                          <div>
                            <div style={{whiteSpace: 'nowrap', marginBottom: '6px'}}>{action.waitLabel}</div>
                            <Button
                              bsSize="small"
                              disabled={this.state.runningEnrolmentId === enrolment.id}
                              onClick={this.runNext.bind(this, enrolment, {skip_wait: true})}
                            >
                              {
                                this.state.runningEnrolmentId === enrolment.id ?
                                  'Moving...'
                                :
                                  action.label
                              }
                            </Button>
                          </div>
                      :
                        action.type === 'reenrol' ?
                          <Button
                            bsSize="small"
                            disabled={this.state.reenrollingEnrolmentId === enrolment.id}
                            onClick={this.reEnrolContact.bind(this, enrolment)}
                          >
                            {
                              this.state.reenrollingEnrolmentId === enrolment.id ?
                                'Starting...'
                              :
                                action.label
                            }
                          </Button>
                      :
                        null
                    }
                  </td>
                </EDTableRow>
              );
            }
          )
        }
      </EDTable>
    );
  }

  renderNodeContactCount(node, options) {
    const opts = options || {};
    const summary = (this.props.enrolmentsData && this.props.enrolmentsData.summary) || {};
    const data = this.props.data || {};
    const nodes = (data.draft && data.draft.nodes) || [];
    const publishedNodes = (data.published && data.published.nodes) || [];
    const count = opts.pending ? pendingRemovalContactCount(node, summary) :
      automationNodeContactCount(node, nodes, publishedNodes, summary);
    const filter = automationNodeContactFilterParam(node, nodes, publishedNodes, summary);
    const href = this.impersonatedHref(
      '/automations/' + this.props.id + '/enrolments?view=active&' + filter.key + '=' + encodeURIComponent(filter.value)
    );

    if (opts.countOnly) {
      if (opts.clickable) {
        return <a href={href} target="_blank" rel="noopener noreferrer"
          aria-label={'View live contacts at ' + (node.label || 'this step')}
          onClick={event => event.stopPropagation()}>
          {count === null ? 'Live contact count unavailable' :
            count + ' live ' + (count === 1 ? 'contact' : 'contacts')}
        </a>;
      }
      return <span>{count === null ? 'Live contact count unavailable' :
        count + ' live ' + (count === 1 ? 'contact' : 'contacts')}</span>;
    }
    if (opts.linkOnly) {
      return <Button bsSize="small" href={href} target="_blank" rel="noopener noreferrer">View contacts</Button>;
    }

    if (opts.compact) {
      return (
        <span style={{textTransform: 'none', fontWeight: 400}}>
          ({count} live {count === 1 ? 'contact' : 'contacts'}
          {
            count ?
              <span>
                {', '}
                <a href={href} target="_blank" rel="noopener noreferrer">view</a>
              </span>
            :
              null
          }
          )
        </span>
      );
    }

    return (
      <div style={{minWidth: '150px'}}>
        <h4 style={{whiteSpace: 'nowrap'}}>{count === null ? 'Live contact count unavailable' :
          count + ' live ' + (count === 1 ? 'contact' : 'contacts')}</h4>
        <Button
          bsSize="small"
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          disabled={opts.pending ? false : !count}
        >
          View contacts
        </Button>
      </div>
    );
  }

  handleSubmit = async event => {
    const isclose = this.props.formClose(event);
    if ((!this.props.isDirty && !this.hasDraftCleanup()) || this.state.isPublishing || this.state.exitRuleEditing || this.state.saveReminder || this.savingDraft) return;
    this.savingDraft = true;
    try {
      const saved = await this.save();
      if (saved && this.hasPublicationChanges() && shouldRemindAfterSave(this.props.id)) {
        this.setState({saveReminder: {closeAfter: isclose}});
      } else if (saved && isclose) {
        this.goBack();
      }
    } finally {
      this.savingDraft = false;
    }
  }

  finishSaveReminder = publish => {
    const reminder = this.state.saveReminder;
    this.setState({saveReminder: null}, () => {
      if (publish) this.publish();
      else if (reminder && reminder.closeAfter) this.goBack();
    });
  }

  refreshEmailDrafts = async () => {
    await this.props.reloadExtra();
    const latest = (await axios.get('/api/automations/' + this.props.id)).data;
    if (!this.disposed) this.setState({emailPublicationPending: latest.publication_pending});
  };

  navbarButtons = () => {
    const canSave = !!this.props.isDirty || this.hasDraftCleanup();
    // Unknown state remains reviewable when using an older API; the server is
    // authoritative about saved drafts and independently saved email content.
    const canPublish = this.hasPublicationChanges();
    return (
      <div>
        <Button
          bsStyle="primary"
          disabled={!canPublish || this.props.isLoading || this.props.isSaving || this.state.isPublishing || this.state.exitRuleEditing || this.state.isPausing}
          onClick={this.publish}
        >
          {this.state.isPublishing ? 'Publish review…' : 'Publish'}
        </Button>
        {
          this.props.data.published_at ?
            <span>
              {' '}
              <Button
                disabled={this.props.isSaving || this.state.isPublishing || this.state.isPausing}
                onClick={this.props.data.status === 'paused' ? this.resume : this.pause}
              >
                {
                  this.state.isPausing ?
                    this.props.data.status === 'paused' ? 'Resuming...' : 'Pausing...'
                  :
                    this.props.data.status === 'paused' ? 'Resume' : 'Pause'
                }
              </Button>
            </span>
          :
            null
        }
        {' '}
        <LoaderButton
          id="automation-buttons-dropdown"
          text="Save"
          loadingText="Saving..."
          className="green"
          disabled={!canSave || this.props.isLoading || this.props.isSaving || this.state.isPublishing || this.state.exitRuleEditing}
          onClick={this.props.formSubmit}
          splitItems={[
            { text: 'Save and Close', disabled: !canSave || this.props.isSaving || this.state.isPublishing || this.state.exitRuleEditing, onClick: this.props.formSubmit.bind(null, true) },
            { text: 'Cancel', disabled: this.state.isPublishing, onClick: this.goBack }
          ]}
        />
      </div>
    );
  }

  submitActivity = (event,action) => {
    event.preventDefault();event.stopPropagation();
    let group=event.currentTarget;
    while(group && (!group.classList || !group.classList.contains('form-inline')))group=group.parentElement;
    const input=group && group.querySelector('input');
    if(input && typeof input.checkValidity==='function' && !input.checkValidity()) {if(input.reportValidity)input.reportValidity();return;}
    return action(event);
  }

  renderEnrolments() {
    const data = this.props.data;
    const summary = (this.props.enrolmentsData && this.props.enrolmentsData.summary) || automationEnrolmentCounts(this.props.enrolments || []);
    const searchResults = this.state.enrolmentSearchResults;
    const searchEnrolments = (searchResults && searchResults.enrolments) || [];
    const fullActiveHref = '/automations/' + this.props.id + '/enrolments?view=active';
    const fullAllHref = '/automations/' + this.props.id + '/enrolments?view=all';

    if (!data.published_at) {
      return (
        <EDFormBox space>
          <h4>Enrolments</h4>
          <p>Publish this automation before contacts can be enrolled.</p>
        </EDFormBox>
      );
    }

    return (
      <EDFormBox space>
        <div className="flex-items space-between">
          <h4>
            Enrolments
            {' '}
            <span className="text-muted" style={{fontWeight: 'normal'}}>
              Active {summary.active || 0} / Enrolled {summary.enrolled || 0}
            </span>
          </h4>
          <div className="form-inline" role="group" aria-label="Enrol a contact" onKeyDown={event=>{if(event.key==='Enter')this.submitActivity(event,this.enrolContact);}}>
            <FormControl
              type="email" form="automation-activity-actions" id="automation-enrol-email" aria-label="Existing contact email"
              value={this.state.enrolEmail}
              onChange={this.enrolEmailChange}
              placeholder="Existing contact email"
              style={{width: '240px'}}
              disabled={this.state.isEnrolling}
            />
            {' '}
            <LoaderButton
              type="button" onClick={event=>this.submitActivity(event,this.enrolContact)}
              bsStyle="primary"
              text="Enrol Contact"
              loadingText="Enrolling..."
              isLoading={this.state.isEnrolling}
              disabled={this.state.isEnrolling || !this.state.enrolEmail.trim()}
            />
          </div>
        </div>
        <div className="flex-items space-between" style={{gap: '12px', marginTop: '14px'}}>
          <div className="form-inline" role="group" aria-label="Search enrolments" onKeyDown={event=>{if(event.key==='Enter')this.submitActivity(event,this.searchEnrolments);}}>
            <FormControl
              type="email" form="automation-activity-actions" id="automation-search-enrolment" aria-label="Search enrolled email"
              value={this.state.enrolmentSearch}
              onChange={this.enrolmentSearchChange}
              placeholder="Search enrolled email"
              style={{width: '260px'}}
              disabled={this.state.isSearchingEnrolments}
            />
            {' '}
            <LoaderButton
              type="button" onClick={event=>this.submitActivity(event,this.searchEnrolments)}
              bsStyle="default"
              text="Search"
              loadingText="Searching..."
              isLoading={this.state.isSearchingEnrolments}
              disabled={this.state.isSearchingEnrolments || !this.state.enrolmentSearch.trim()}
            />
          </div>
          <div>
            <Button href={this.impersonatedHref(fullActiveHref)} target="_blank" rel="noopener noreferrer">
              Show all active contacts
            </Button>
            {' '}
            <Button href={this.impersonatedHref(fullAllHref)} target="_blank" rel="noopener noreferrer">
              Show all enrolled contacts
            </Button>
          </div>
        </div>
        {
          searchResults ?
            <div style={{marginTop: '16px'}}>
              <p>
                Showing {searchEnrolments.length} of {searchResults.total || 0} matching enrolled contacts.
              </p>
              {this.renderEnrolmentTable(searchEnrolments, 'No enrolled contacts match that email search.')}
            </div>
          :
            null
        }
      </EDFormBox>
    );
  }

  renderEmailCopyModal() {
    const sources = this.state.emailCopySources || [];
    return (
      <Modal show={this.state.showEmailCopyModal} onHide={this.closeEmailCopyModal} bsSize="large">
        <Modal.Header closeButton>
          <Modal.Title>Copy existing email</Modal.Title>
        </Modal.Header>
        <Modal.Body>
          <form onSubmit={this.searchEmailCopySources} className="space-bottom">
            <div style={{display: 'flex', gap: '10px', flexWrap: 'wrap'}}>
              <FormControl
                componentClass={AlphabeticalSelect}
                value={this.state.emailCopyFilter}
                onChange={this.emailCopyFilterChange}
                style={{width: '220px'}}
              >
                <option value="broadcasts">Broadcasts</option>
                <option value="funnel_messages">Funnel messages</option>
                <option value="all">All copy sources</option>
                <option value="other">Other automations</option>
                <option value="this">This automation</option>
                <option value="transactional_templates">Transactional templates</option>
              </FormControl>
              <FormControl
                type="text"
                placeholder="Search by name, subject or source"
                value={this.state.emailCopySearch}
                onChange={this.emailCopySearchChange}
                style={{width: '320px', maxWidth: '100%'}}
              />
              <Button type="submit" disabled={this.state.isLoadingEmailCopySources}>
                {this.state.isLoadingEmailCopySources ? 'Searching...' : 'Search'}
              </Button>
            </div>
          </form>
          {
            this.state.isLoadingEmailCopySources ?
              <p className="text-muted">Loading email sources...</p>
            : sources.length ?
              <EDTable className="growing-margin-left" minWidth="760px">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Subject</th>
                    <th>Editor</th>
                    <th>Source</th>
                    <th>Modified</th>
                    <th></th>
                  </tr>
                </thead>
                {
                  _.map(sources, (source, index) =>
                    <EDTableRow key={source.source_id} index={index}>
                      <td><h4 style={{whiteSpace: 'nowrap'}}>{source.name}</h4></td>
                      <td><h4 style={{whiteSpace: 'nowrap'}}>{source.subject || 'No subject'}</h4></td>
                      <td><h4 style={{whiteSpace: 'nowrap'}}>{automationEditorTypeLabel(source.editor_type)}</h4></td>
                      <td>
                        <h4 style={{whiteSpace: 'nowrap'}}>
                          {source.source_label || source.source_automation_name || source.source_type}
                          {source.same_automation ? ' (this automation)' : ''}
                        </h4>
                      </td>
                      <td>
                        <h4 style={{whiteSpace: 'nowrap'}}>
                          {source.modified ? moment(source.modified).format('lll') : ''}
                        </h4>
                      </td>
                      <td className="last-cell">
                        <Button
                          bsSize="small"
                          disabled={!!this.state.copyingEmailSourceId}
                          onClick={this.createEmailFromSource.bind(this, source)}
                        >
                          {this.state.copyingEmailSourceId === source.source_id ? 'Creating...' : 'Create copy'}
                        </Button>
                      </td>
                    </EDTableRow>
                  )
                }
              </EDTable>
            :
              <p className="help-block">No automation emails match this search.</p>
          }
        </Modal.Body>
        <Modal.Footer>
          <Button onClick={this.closeEmailCopyModal} disabled={!!this.state.copyingEmailSourceId}>
            Close
          </Button>
        </Modal.Footer>
      </Modal>
    );
  }

  renderEmails() {
    const emails = this.props.emails || [];
    const groups = automationEmailUsage(this.props.data, emails);
    const busy = !!(this.props.isSaving || this.state.isCreatingEmail || this.state.deletingEmailId || this.state.duplicatingEmailId || this.state.copyingEmailSourceId || this.state.emailToDelete);

    return (
      <EDFormBox space>
        <div className="flex-items space-between">
          <h4>Emails</h4>
          <DropdownButton
            id="automation-email-create-dropdown"
            title={this.state.isCreatingEmail ? 'Creating...' : 'Create Email'}
            disabled={busy}
          >
            <MenuItem onClick={this.createEmail.bind(this, 'beefree')}>BeeFree editor</MenuItem>
            <MenuItem onClick={this.createEmail.bind(this, '')}>Legacy editor</MenuItem>
            <MenuItem onClick={this.createEmail.bind(this, 'wysiwyg')}>WYSIWYG editor</MenuItem>
            <MenuItem onClick={this.createEmail.bind(this, 'raw')}>HTML editor</MenuItem>
            <MenuItem divider />
            <MenuItem onClick={this.openEmailCopyModal}>Copy existing email...</MenuItem>
          </DropdownButton>
        </div>
        <AutomationEmailExport automationId={this.props.id} disabled={busy || this.props.isLoading || this.state.isPublishing} />
        {this.props.workspacePreview && <AutomationEmailTextTransfer key={this.props.id} automationId={this.props.id} disabled={busy || this.props.isLoading || this.state.isPublishing} onImported={this.refreshEmailDrafts} />}
        {this.renderEmailCopyModal()}
        <Modal show={!!this.state.emailToDelete} onHide={this.cancelDeleteEmail} onExited={this.restoreEmailActionFocus} aria-labelledby="automation-email-delete-title">
          <Modal.Header closeButton><Modal.Title id="automation-email-delete-title">Delete automation email?</Modal.Title></Modal.Header>
          <Modal.Body>
            <p>Are you sure you want to permanently delete <strong>{this.state.emailToDelete && this.state.emailToDelete.name}</strong>?</p>
            <p>Emails used by draft or published steps cannot be deleted.</p>
            {this.state.emailDeleteError && <p role="alert" className="text-danger">{this.state.emailDeleteError}</p>}
          </Modal.Body>
          <Modal.Footer>
            <Button onClick={this.cancelDeleteEmail} disabled={!!this.state.deletingEmailId} autoFocus>Cancel</Button>
            <Button bsStyle="danger" onClick={() => this.deleteEmail(this.state.emailToDelete)} disabled={!!this.state.deletingEmailId}>
              {this.state.deletingEmailId ? 'Deleting…' : 'Delete email'}
            </Button>
          </Modal.Footer>
        </Modal>
        {
          emails.length ?
            <div>
            {groups.map(group => <section key={group.name} aria-label={group.name + ' automation emails'}>
              <h4>{group.name} ({group.emails.length})</h4>
              <p className="help-block">{group.description}</p>
              {!group.emails.length && <p>No {group.name.toLowerCase()} emails.</p>}
              <div className="automation-journey-email-list" role="list" aria-label={group.name + ' automation emails'}>
              {
                _.map(group.emails, email =>
                  <div key={email.id} className="automation-journey-email-row" role="listitem">
                    <div className="automation-journey-email-content">
                      <h4>{email.name}</h4>
                      <AutomationEmailEngagement email={email} data={this.props.data} />
                    </div>
                    <div className="automation-journey-email-modified">{email.modified ? 'Modified ' + moment(email.modified).format('lll') : 'Not modified yet'}</div>
                    <div className="automation-journey-email-actions">
                      <DropdownButton id={'automation-email-actions-' + email.id} title={this.state.duplicatingEmailId === email.id ? 'Duplicating…' : 'Actions'}
                        aria-label={'Actions for ' + email.name} bsSize="small" pullRight disabled={busy}>
                        <MenuItem onClick={this.editEmail.bind(this, email)}>Edit</MenuItem>
                        <MenuItem onClick={this.duplicateEmail.bind(this, email)}>Duplicate</MenuItem>
                        <MenuItem divider />
                        <MenuItem disabled={group.name === 'Used'} title={group.name === 'Used' ? 'Remove references from the draft and published workflow before deleting.' : undefined} onClick={this.requestDeleteEmail.bind(this, email)}>Delete</MenuItem>
                      </DropdownButton>
                    </div>
                  </div>
                )
              }
              </div>
            </section>)}
            </div>
          :
            <div className="text-center space-top-sm">
              <h4>No automation emails yet.</h4>
            </div>
        }
      </EDFormBox>
    );
  }

  renderPreflightMessages(messages, className) {
    if (!messages || !messages.length) {
      return null;
    }
    return (
      <ul className={className} style={{marginBottom: 0}}>
        {_.map(messages, (message, index) =>
          <li key={message.code + '-' + index}>{message.message}</li>
        )}
      </ul>
    );
  }

  preflightRouteStatusLabel(route) {
    const status = route.status || '';
    if (status === 'published_route') {
      return 'Live provider route';
    }
    if (status === 'debug_log') {
      return 'Debug route';
    }
    if (status === 'mixed_debug') {
      return 'Mixed live/debug route';
    }
    if (status === 'drop_all' || status === 'mixed_drop_all') {
      return 'Drop All / no-send route';
    }
    if (status === 'missing') {
      return 'Missing route';
    }
    if (status === 'multiple') {
      return 'Multiple routes';
    }
    if (status === 'unresolved' || status === 'mixed_unresolved') {
      return 'Unresolved route';
    }
    return status || 'Unknown route';
  }

  preflightRouteStatusClass(route) {
    const status = route.status || '';
    if (status === 'published_route') {
      return 'text-success';
    }
    if (status === 'debug_log' || status === 'mixed_debug' || status === 'unresolved' || status === 'mixed_unresolved') {
      return 'text-warning';
    }
    if (status === 'drop_all' || status === 'mixed_drop_all' || status === 'missing' || status === 'multiple') {
      return 'text-danger';
    }
    return 'text-muted';
  }

  preflightBackendTypeLabel(type) {
    const labels = {
      debug_log: 'Debug log',
      easylink: 'Easylink',
      mailgun: 'Mailgun',
      mta_sink: 'MTA sink',
      ses: 'Amazon SES',
      smtprelay: 'SMTP relay',
      sparkpost: 'SparkPost',
    };
    return labels[type] || type || 'Unknown';
  }

  renderPreflightRoute(route) {
    if (!route || !route.status) {
      return null;
    }
    const backends = route.backends || [];
    const backendTypes = route.backend_types || [];
    const unresolved = route.unresolved || [];
    return (
      <div className="well well-sm" style={{maxWidth: '1024px'}}>
        <div>
          <strong>Route:</strong>
          {' '}
          {route.route_name || route.route_id || this.preflightRouteStatusLabel(route)}
          {' '}
          <span className={this.preflightRouteStatusClass(route)}>
            {this.preflightRouteStatusLabel(route)}
          </span>
        </div>
        <div className="text-muted">
          Assigned: {route.assigned ? 'yes' : 'no'}
          {' | '}
          Published: {route.published ? 'yes' : 'no'}
          {
            route.ready_for_debug ?
              <span>{' | '}debug-ready only</span>
            :
              null
          }
        </div>
        {
          backendTypes.length ?
            <div>
              <strong>Backend types:</strong>
              {' '}
              {_.map(backendTypes, type => this.preflightBackendTypeLabel(type)).join(', ')}
            </div>
          :
            null
        }
        {
          backends.length ?
            <div className="space-top-xs">
              {_.map(backends, (backend, index) =>
                <div key={(backend.type || 'backend') + '-' + (backend.id || index) + '-' + index} className="text-muted">
                  {this.preflightBackendTypeLabel(backend.type)}
                  {backend.name ? ': ' + backend.name : ''}
                  {backend.pct !== undefined ? ' (' + backend.pct + '%)' : ''}
                  {backend.source === 'policy_sink' ? ' via delivery policy' : ''}
                </div>
              )}
            </div>
          :
            null
        }
        {
          unresolved.length ?
            <div className="space-top-xs text-warning">
              {_.map(unresolved, (item, index) =>
                <div key={(item.id || 'unresolved') + '-' + index}>
                  Unresolved {item.source || 'route'}: {item.reason || 'unknown'}
                </div>
              )}
            </div>
          :
            null
        }
      </div>
    );
  }

  renderPreflight() {
    const preflight = this.props.preflightData;
    if (!preflight) {
      return (
        <EDFormBox space>
          <div className="flex-items space-between">
            <h4>Email sending readiness</h4>
            <Button onClick={this.refreshPreflight} disabled={this.state.isRefreshingPreflight}>
              Refresh
            </Button>
          </div>
          <p className="text-muted">Email sending readiness has not loaded yet.</p>
        </EDFormBox>
      );
    }

    const errors = preflight.errors || [];
    const warnings = preflight.warnings || [];
    const info = preflight.info || [];
    const nodes = preflight.nodes || [];
    const route = preflight.route || {};
    let statusText = 'Ready';
    let statusClass = 'text-success';
    if (errors.length) {
      statusText = 'Errors';
      statusClass = 'text-danger';
    } else if (warnings.length) {
      statusText = 'Warnings';
      statusClass = 'text-warning';
    }

    return (
      <EDFormBox space>
        <div className="flex-items space-between">
          <h4>
            Email sending readiness
            {' '}
            <span className={statusClass} style={{fontWeight: 'normal'}}>
              {statusText}
            </span>
          </h4>
          <Button onClick={this.refreshPreflight} disabled={this.state.isRefreshingPreflight}>
            {this.state.isRefreshingPreflight ? 'Refreshing...' : 'Refresh'}
          </Button>
        </div>
        <p className="text-muted">
          Checking saved {preflight.mode || 'draft'} send-email configuration.
        </p>
        {this.renderPreflightRoute(route)}
        {this.renderPreflightMessages(errors, 'text-danger')}
        {this.renderPreflightMessages(warnings, 'text-warning')}
        {this.renderPreflightMessages(info, 'text-muted')}
        {
          nodes.length ?
            <EDTable className="growing-margin-left" minWidth="600px" maxWidth="1024px">
              <thead>
                <tr>
                  <th>Step</th>
                  <th>Email</th>
                  <th>Subject</th>
                  <th>Status</th>
                </tr>
              </thead>
              {
                _.map(nodes, (node, index) => {
                  const nodeErrors = node.errors || [];
                  const nodeWarnings = node.warnings || [];
                  return (
                    <EDTableRow key={node.node_id || index} index={index}>
                      <td>{node.step}</td>
                      <td>{node.email_name || node.automation_email_id || 'Missing email'}</td>
                      <td>{node.subject || 'No subject'}</td>
                      <td>
                        {
                          nodeErrors.length ?
                            this.renderPreflightMessages(nodeErrors, 'text-danger')
                          : nodeWarnings.length ?
                            this.renderPreflightMessages(nodeWarnings, 'text-warning')
                          :
                            <span className="text-success">Ready</span>
                        }
                      </td>
                    </EDTableRow>
                  );
                })
              }
            </EDTable>
          :
            <p className="help-block">This workflow has no send-email nodes.</p>
        }
      </EDFormBox>
    );
  }

  renderStepRuns(enrolment) {
    if (!enrolment.step_runs || !enrolment.step_runs.length) {
      return <p>No step runs recorded for this pass.</p>;
    }

    return (
      <EDTable className="growing-margin-left" minWidth="600px" maxWidth="1024px">
        <thead>
          <tr>
            <th>Created</th>
            <th>Node</th>
            <th>Type</th>
            <th>Label</th>
            <th>Tag</th>
            <th>Status</th>
            <th>Revision</th>
          </tr>
        </thead>
        {
          _.map(enrolment.step_runs, (stepRun, index) =>
            <EDTableRow key={stepRun.id} index={index}>
              <td><h4 style={{whiteSpace: 'nowrap'}}>{formatDebugTime(stepRun.created)}</h4></td>
              <td><h4 style={{whiteSpace: 'nowrap'}}>{stepRun.node_id}</h4></td>
              <td><h4 style={{whiteSpace: 'nowrap'}}>{stepRun.node_type}</h4></td>
              <td><h4 style={{whiteSpace: 'nowrap'}}>{stepRun.node_label || ''}</h4></td>
              <td><h4 style={{whiteSpace: 'nowrap'}}>{stepRun.tag || ''}</h4></td>
              <td><h4 style={{whiteSpace: 'nowrap'}}>{stepRun.status || stepRun.error || ''}</h4></td>
              <td><h4 style={{whiteSpace: 'nowrap'}}>{stepRun.published_revision || ''}</h4></td>
            </EDTableRow>
          )
        }
      </EDTable>
    );
  }

  renderEnrolmentHistory(history, enrolment) {
    const log = automationHistoryLogForEnrolment(history, enrolment.id);
    const events = automationHistoryForEnrolment(history, enrolment.id).events;

    return (
      <div>
        <p>
          Pass {enrolment.id}
          {' | '}status={enrolment.status || ''}
          {' | '}source={enrolment.source || ''}
          {' | '}current_node={enrolment.current_node_id || ''}
          {
            enrolment.wake_at ?
              ' | wake_at=' + enrolment.wake_at
            :
              ''
          }
          {
            enrolment.paused_at ?
              ' | paused_at=' + formatDebugTime(enrolment.paused_at)
            :
              ''
          }
          {
            enrolment.resumed_at ?
              ' | resumed_at=' + formatDebugTime(enrolment.resumed_at)
            :
              ''
          }
          {
            enrolment.wait && enrolment.wait.remaining_seconds !== undefined ?
              ' | remaining_seconds=' + enrolment.wait.remaining_seconds
            :
              ''
          }
          {' | '}created={formatDebugTime(enrolment.created)}
          {' | '}modified={formatDebugTime(enrolment.modified)}
        </p>
        {this.renderStepRuns(enrolment)}
        <div className="flex-items space-between" style={{marginTop: '16px', marginBottom: '6px', position: 'relative', zIndex: 2}}>
          <h4>Plain text log for this pass</h4>
          <button
            type="button"
            className="btn btn-default btn-sm"
            title="Copy this pass log"
            onMouseDown={event => event.stopPropagation()}
            onClick={this.copyHistoryLog.bind(this, log)}
            style={{marginTop: '4px', position: 'relative', zIndex: 3, pointerEvents: 'auto', cursor: 'pointer'}}
          >
            <i className="fa fa-clipboard" /> Copy
          </button>
        </div>
        <FormControl
          componentClass="textarea"
          rows={Math.min(Math.max(events.length + 1, 4), 12)}
          readOnly
          value={log}
          onFocus={event => event.target.select()}
        />
      </div>
    );
  }

  renderHistory() {
    const history = this.props.historyData || {};
    const contacts = automationHistoryContacts(history);
    const filteredContacts = filterAutomationHistoryContacts(contacts, this.state.historyContactSearch);
    const sortedContacts = sortAutomationHistoryContacts(filteredContacts, this.state.historyContactSort);
    const contactPage = paginateAutomationHistoryContacts(sortedContacts, this.state.historyContactPage, 50);
    const log = automationHistoryLog(history, {newestFirst: true});

    return (
      <EDFormBox space>
        <Panel id="automation-debug-history-panel">
          <Panel.Heading style={{backgroundColor: 'white'}}>
            <Panel.Title toggle style={{fontSize: '14px'}}>
              Debug history
            </Panel.Title>
          </Panel.Heading>
          <Panel.Collapse>
            <Panel.Body>
              <div className="flex-items space-between" style={{marginBottom: '12px', gap: '12px'}}>
                <div style={{width: '360px', maxWidth: '100%'}}>
                  <FormControl
                    type="search"
                    form="automation-history-filters"
                    aria-label="Search automation history by email"
                    placeholder="Search contacts by email"
                    value={this.state.historyContactSearch}
                    onChange={this.historyContactSearchChange}
                    onKeyDown={event=>{if(event.key==='Enter')event.preventDefault();}}
                  />
                </div>
                <div style={{width: '220px', maxWidth: '100%'}}>
                  <FormControl
                    componentClass={AlphabeticalSelect}
                    form="automation-history-filters"
                    aria-label="Sort automation history"
                    value={this.state.historyContactSort}
                    onChange={this.historyContactSortChange}
                  >
                    <option value="email_asc">Email A-Z</option>
                    <option value="email_desc">Email Z-A</option>
                    <option value="recent_desc">Most recent first</option>
                    <option value="recent_asc">Oldest first</option>
                  </FormControl>
                </div>
                <div className="text-right" style={{paddingTop: '8px'}}>
                  <span>
                    {
                      filteredContacts.length ?
                        'Showing ' + (((contactPage.page - 1) * contactPage.pageSize) + 1) + '-' + (((contactPage.page - 1) * contactPage.pageSize) + contactPage.contacts.length) + ' of ' + filteredContacts.length + ' contacts'
                      :
                        'Showing 0 contacts'
                    }
                  </span>
                </div>
              </div>
              {
                contactPage.contacts.length ?
                  <PanelGroup accordion id="automation-history-contacts-accordion">
                    {
                      _.map(contactPage.contacts, (contact, contactIndex) =>
                        <Panel eventKey={contact.id} key={contact.id}>
                          <Panel.Heading>
                            <Panel.Title toggle style={{fontSize: '14px'}}>
                              {contact.email}
                              {' '}
                              <span className="text-muted">
                                ({contact.enrolments.length} {contact.enrolments.length === 1 ? 'pass' : 'passes'})
                              </span>
                            </Panel.Title>
                          </Panel.Heading>
                          <Panel.Collapse>
                            <Panel.Body>
                              <PanelGroup accordion id={'automation-history-passes-' + contactIndex}>
                                {
                                  _.map(contact.enrolments, enrolment =>
                                    <Panel eventKey={enrolment.id} key={enrolment.id}>
                                      <Panel.Heading>
                                        <Panel.Title toggle style={{fontSize: '14px'}}>
                                          {formatDebugTime(enrolment.created) || 'Unknown date'}
                                          {' | '}status={enrolment.status || ''}
                                          {' | '}source={enrolment.source || ''}
                                        </Panel.Title>
                                      </Panel.Heading>
                                      <Panel.Collapse>
                                        <Panel.Body>
                                          {this.renderEnrolmentHistory(history, enrolment)}
                                        </Panel.Body>
                                      </Panel.Collapse>
                                    </Panel>
                                  )
                                }
                              </PanelGroup>
                            </Panel.Body>
                          </Panel.Collapse>
                        </Panel>
                      )
                    }
                  </PanelGroup>
                :
                  <p>{this.state.historyContactSearch ? 'No contacts match that email search.' : 'No automation history yet.'}</p>
              }
              {
                contactPage.totalPages > 1 ?
                  <div className="flex-items space-between" style={{marginTop: '12px', marginBottom: '16px'}}>
                    <Button
                      bsSize="small"
                      disabled={contactPage.page <= 1}
                      onClick={this.historyContactPageChange.bind(this, contactPage.page - 1)}
                    >
                      Previous
                    </Button>
                    <span>Page {contactPage.page} of {contactPage.totalPages}</span>
                    <Button
                      bsSize="small"
                      disabled={contactPage.page >= contactPage.totalPages}
                      onClick={this.historyContactPageChange.bind(this, contactPage.page + 1)}
                    >
                      Next
                    </Button>
                  </div>
                :
                  null
              }
              <div className="flex-items space-between" style={{marginTop: '16px', marginBottom: '6px', position: 'relative', zIndex: 2}}>
                <h4>Plain text log</h4>
                <button
                  type="button"
                  className="btn btn-default btn-sm"
                  title="Copy plain text log"
                  onMouseDown={event => event.stopPropagation()}
                  onClick={this.copyHistoryLog.bind(this, log)}
                  style={{marginTop: '4px', position: 'relative', zIndex: 3, pointerEvents: 'auto', cursor: 'pointer'}}
                >
                  <i className="fa fa-clipboard" /> Copy
                </button>
              </div>
              <FormControl
                componentClass="textarea"
                rows={Math.min(Math.max((history.events || []).length + 1, 4), 16)}
                readOnly
                value={log}
                onFocus={event => event.target.select()}
              />
            </Panel.Body>
          </Panel.Collapse>
        </Panel>
      </EDFormBox>
    );
  }

  render() {
    const data = this.props.data;
    const nodes = (data.draft && data.draft.nodes) || [];
    const missingReplyDestination = !!data.reply_node_id && !nodes.some(node => node.id === data.reply_node_id);

    if(data.archived)return <SaveNavbar title={data.name || 'Archived automation'} user={this.props.user}
      onBack={this.goBack} id={this.props.id} loggedInImpersonate={this.props.loggedInImpersonate}
      buttons={<Button bsStyle="primary" disabled={this.state.isRestoring} onClick={this.restoreArchived}>{this.state.isRestoring?'Restoring…':'Restore automation'}</Button>}>
      <EDFormBox><h3>Archived automation</h3>
        <p>This automation is archived. New contacts cannot enrol and its published journey is paused. Its emails and activity history are retained.</p>
        <p>Restore it to edit or inspect the journey. A previously published automation stays paused after restoration until you deliberately resume it.</p>
        <p>Archived {data.archived_at ? moment(data.archived_at).format('lll') : ''}. {nodes.length} draft steps retained.</p>
        <AutomationEmailExport automationId={this.props.id} disabled={this.state.isRestoring} archived />
        <AutomationEmailTextTransfer key={this.props.id} automationId={this.props.id} disabled={this.state.isRestoring} archived />
      </EDFormBox>
    </SaveNavbar>;

    const identity = <div>
            <EDFormBox>
              <FormControlLabel
                id="name"
                label="Name"
                obj={data}
                onChange={this.handleChange}
                required={true}
              />
              <FormControlLabel
                id="status"
                label="Status"
                obj={data}
                roph
                space
              />
            </EDFormBox>
            <EDFormBox space>
              <h4>Published Definition</h4>
              {
                data.published_at ?
                  <p>
                    Published {moment(data.published_at).format('lll')}
                    {data.published_revision ? ' (revision ' + data.published_revision + ')' : ''}
                  </p>
                :
                  <p>Not published</p>
              }
            </EDFormBox>
    </div>;

    return (
      <SaveNavbar title={this.props.workspacePreview?(data.name || 'Automation'):'Edit Automation'} user={this.props.user} isSaving={this.props.isSaving}
        onBack={this.goBack} buttons={this.navbarButtons()} id={this.props.id}
        loggedInImpersonate={this.props.loggedInImpersonate}>
        <fieldset disabled={this.state.isPublishing || !!this.state.saveReminder} style={{minWidth: 0, pointerEvents: this.state.isPublishing || this.state.saveReminder ? 'none' : undefined}}>
        <LoaderPanel isLoading={this.props.isLoading}>
          <EDFormSection onSubmit={this.handleSubmit} formRef={this.props.formRef}>
            {!this.props.workspacePreview && identity}
            <PersistentEditorTabs id="automation-editor" identity={this.props.id+':'+this.props.loggedInUID+':'+this.props.loggedInImpersonate}
              tabOrder={this.props.workspacePreview?['workflow','activity','settings']:undefined}
              initialTab="workflow" tabs={[{key:'workflow',label:this.props.workspacePreview?'Build':'Workflow'},{key:'settings',label:'Settings'},{key:'activity',label:'Activity'}]}>
              <div>
            {this.props.workspacePreview && <div className="ed-automation-state" role="status"><strong>{data.published_at?(data.status==='paused'?'Paused':'Live')+' · revision '+(data.published_revision || 1):'Draft · not published'}</strong><p>Changes here edit the draft. Review and publish deliberately to update the running journey.</p><p>This journey stops if someone unsubscribes or cannot receive these emails. This safeguard cannot be disabled.</p></div>}
            {this.props.workspacePreview?<details className="ed-journey-emails"><summary title="Expand or collapse this section">Automation emails</summary>{this.renderEmails()}</details>:this.renderEmails()}
            {this.props.workspacePreview?<details className="ed-journey-emails"><summary title="Expand or collapse this section">Sending readiness and route evidence</summary>{this.renderPreflight()}</details>:this.renderPreflight()}
            <AutomationWorkflowEditor
              workspacePreview={this.props.workspacePreview}
              returnNodeId={this.props.workspacePreview?parse(this).step:undefined}
              onEditEmail={this.props.workspacePreview?this.editStepEmail:undefined}
              automationId={this.props.id}
              automations={this.props.automations || []}
              nodes={nodes}
              stopOnReply={!!data.stop_on_reply}
              replyNodeId={data.reply_node_id}
              publishedNodes={(data.published && data.published.nodes) || []}
              publishedRevision={data.published_revision || 0}
              moveDecisions={data.draft.moves || {}}
              emails={this.props.emails || []}
              lists={this.props.lists || []}
              tags={this.props.tags || []}
              entryTags={entryTagValues(data.entry)}
              update={this.updateWorkflow}
              nodeContactCount={node => automationNodeContactCount(
                node,
                (data.draft && data.draft.nodes) || [],
                (data.published && data.published.nodes) || [],
                (this.props.enrolmentsData && this.props.enrolmentsData.summary) || {}
              )}
              migrationChoices={this.migrationChoices()}
              onMigrationChoice={this.chooseContactMigration}
              pendingNodeContactCount={node => pendingRemovalContactCount(node,
                this.props.enrolmentsData && this.props.enrolmentsData.summary)}
              renderNodeContactCount={this.renderNodeContactCount.bind(this)}
            />
              </div>
              <div>
            {this.props.workspacePreview && identity}
            <EDFormBox space>
              <h4>Entry</h4>
              {entryTriggers(data.entry).every(trigger => trigger.type === 'manual') && <p className="help-block">No automatic entry triggers. Existing contacts continue through this automation. Contacts can still be enrolled manually or by another automation. Publish to apply entry changes.</p>}
              {_.map(entryTriggers(data.entry), (trigger, index, triggers) => this.renderEntryTrigger(trigger, index, triggers.length))}
              <div style={{marginBottom:16}}>
              <DropdownButton
                id="add-entry-trigger"
                title="Add trigger"
              >
                {_.map(triggerOptions(), option =>
                  <MenuItem key={option.id} onClick={() => this.addEntryTrigger(option.id)}>
                    {option.name}
                  </MenuItem>
                )}
              </DropdownButton>
              </div>
              <SelectLabel
                id="reentry"
                label="Contact re-entry"
                obj={data}
                onChange={this.handleChange}
                options={[
                  {id: 'once', name: 'Enter once per consent'},
                  {id: 'once_ever', name: 'Enter once ever'},
                  {id: 'multiple', name: 'Enter multiple times'},
                ]}
                space
              />
            </EDFormBox>
            <EDFormBox space>
              <div className="form-group">
                <label><input type="checkbox" checked={!!data.stop_on_reply} disabled={this.state.isSaving}
                  onChange={event => this.changeReplySettings({stop_on_reply: event.target.checked})} /> Stop this automation when the contact replies</label>
                <p className="help-block">Tracks replies to any email sent during this enrolment. Stops remaining steps, including waits, without unsubscribing the contact. An email already submitted may still arrive. Changes take effect when published.</p>
                {data.stop_on_reply && <LinkedAutomationPicker id="reply_stop_sources"
                  value={data.reply_stop_sources || []} automations={this.props.automations || []} currentId={this.props.id}
                  disabled={!!(data.archived || this.props.isSaving || this.state.isSaving || this.state.isPublishing)}
                  onChange={ids => this.props.update({reply_stop_sources: {$set: ids}})} />}
                {data.stop_on_reply && <SelectLabel id="reply_node_id" label="After a reply, continue at (optional)"
                  obj={{reply_node_id: data.reply_node_id || ''}}
                  options={[{id: '', name: 'Stop immediately'},
                    ...(missingReplyDestination ? [{id: data.reply_node_id, name: 'Missing step — choose a reply destination'}] : []),
                    ...automationNodeTargetOptions(nodes, {})]}
                  help={missingReplyDestination ? 'The selected reply step has been deleted. Choose Stop immediately or an existing step, then save before publishing.' : undefined}
                  onChange={event => this.changeReplySettings({reply_node_id: event.target.value || null})} />}
                {data.stop_on_reply && <p className="help-block">Choose a separate reply path to enrol in a follow-up or add a completion tag, then exit. The normal path is skipped. Reply handling runs once per enrolment; automatic replies are ignored.</p>}
              </div>
              <AutomationExitRules value={data.exit_rules || []} lists={this.listOptions()} tags={this.tagData()}
                disabled={this.state.isPublishing || this.props.isSaving}
                onEditingChange={exitRuleEditing => this.setState({exitRuleEditing})}
                onChange={rules => this.props.update({exit_rules: {$set: rules}})} />
            </EDFormBox>
              </div>
              <div>
            {this.renderEnrolments()}
            {canViewAutomationDiagnostics(this.props) ? this.renderHistory() : null}
              </div>
            </PersistentEditorTabs>
          </EDFormSection>
        </LoaderPanel>
        </fieldset>
        {this.state.saveReminder && <AutomationSaveReminder id={this.props.id} onChoose={this.finishSaveReminder} />}
        <AutomationPublishReview key={this.props.id} ref={value => {this.publishReview = value;}}
          id={this.props.id} data={data} isSaving={this.props.isSaving}
          migrationChoices={this.migrationChoices()}
          save={this.save} reload={this.props.reload}
          onActiveChange={isPublishing => this.setState({isPublishing})} />
      </SaveNavbar>
    );
  }
}

export default withLoadSave({
  extend: Automation,
  changeIdentity: patchPayload,
  initial: {
    name: '',
    status: 'draft',
    reentry: 'once',
    entry: {
      type: 'manual',
    },
    draft: {
      nodes: [],
    },
  },
  get: async ({id}) => normalizeAutomation((await axios.get('/api/automations/' + id)).data),
  patch: ({id, data}) => axios.patch('/api/automations/' + id, patchPayload(data)),
  extra: {
    automations: async () => (await axios.get('/api/automations')).data,
    tags: async () => (await axios.get('/api/recenttags')).data,
    emails: async ({id,workspacePreview}) => (await axios.get((workspacePreview?'/api/studio/automations/':'/api/automations/') + id + '/emails')).data,
    lists: async () => _.sortBy((await axios.get('/api/lists')).data, l => (l.name || '').toLowerCase()),
    segments: async () => _.sortBy((await axios.get('/api/segments')).data, s => (s.name || '').toLowerCase()),
    enrolmentsData: async ({id}) => (await axios.get('/api/automations/' + id + '/enrolments?summary=true')).data,
    preflightData: async ({id}) => (await axios.get('/api/automations/' + id + '/preflight?mode=draft')).data,
    historyData: async ({id, user, loggedInImpersonate}) => {
      if (!canViewAutomationDiagnostics({user, loggedInImpersonate})) {
        return {enrolments: [], events: []};
      }
      return (await axios.get('/api/automations/' + id + '/history')).data;
    },
  },
});
