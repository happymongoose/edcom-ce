import React from 'react';
import { FormControl } from 'react-bootstrap';
import moment from 'moment';

const units = ['days', 'hours', 'minutes'];

// Shared local editing validation; the backend validates executable settings at publish.
export function automationWaitError(duration, waitUntil, calendar) {
  if (calendar !== undefined) {
    if (!calendar || !['weekday', 'weekend'].includes(calendar.days)) return 'Choose weekday or weekend days.';
    if (!/^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/.test(calendar.time || '')) return 'Choose a valid 24-hour release time.';
    try {
      if (!calendar.timezone || calendar.timezone.length > 100) throw new Error('timezone');
      new Intl.DateTimeFormat('en', {timeZone: calendar.timezone});
    } catch (error) {return 'Choose a valid IANA timezone.';}
    return '';
  }
  if (waitUntil !== undefined) return typeof waitUntil === 'string' && waitUntil.includes('T') &&
    /(?:Z|[+-]\d{2}:?\d{2})$/.test(waitUntil) && moment(waitUntil, moment.ISO_8601, true).isValid() ? '' : 'Choose a valid date and time.';
  const values = units.map(unit => (duration || {})[unit]);
  if (values.some(value =>
    !/^[0-9]+$/.test(String(value)) || !isFinite(Number(value)) ||
    Math.floor(Number(value)) !== Number(value)
  )) {
    return 'Days, hours and minutes must be nonnegative whole numbers.';
  }
  const total = Number(values[0]) * 24 * 60 + Number(values[1]) * 60 + Number(values[2]);
  if (total < 5) {
    return 'Wait must be at least 5 minutes.';
  }
  if (total > 365 * 24 * 60) {
    return 'Wait cannot exceed 365 days.';
  }
  return '';
}

export function automationWaitInstant(value) {
  const date = moment(value, 'YYYY-MM-DDTHH:mm', true);
  // Do not silently move a nonexistent local time forward across a DST gap.
  return date.isValid() && date.format('YYYY-MM-DDTHH:mm') === value ? date.toISOString() : '';
}

export function withAutomationWait(node, values) {
  const result = {...node}; delete result.duration; delete result.wait_until; delete result.wait_calendar;
  result.type = values.wait_calendar !== undefined ? 'wait_calendar' : 'wait_duration';
  if (values.wait_calendar !== undefined) result.wait_calendar = {...values.wait_calendar};
  else if (values.wait_until !== undefined) result.wait_until = values.wait_until;
  else result.duration = {days: Number(values.duration.days), hours: Number(values.duration.hours), minutes: Number(values.duration.minutes)};
  return result;
}

export function automationWaitValues(mode, values = {}) {
  const result = {duration: undefined, wait_until: undefined, wait_calendar: undefined};
  if (mode === 'weekday' || mode === 'weekend') result.wait_calendar = {
    time: '09:00', timezone: 'Europe/London', ...values.wait_calendar, days: mode,
  };
  else if (mode === 'until') result.wait_until = '';
  else result.duration = values.duration || {days: 0, hours: 0, minutes: 5};
  return result;
}

export function automationCalendarSummary(calendar) {
  return (calendar.days === 'weekday' ? 'Weekdays (Mon–Fri)' : 'Weekend days (Sat–Sun)') +
    ' · ' + calendar.time + ' ' + calendar.timezone;
}

export default function AutomationWaitFields({duration, waitUntil, calendar, onCalendarChange, onModeChange, onDateChange, onChange, idPrefix, invalid}) {
  const until = waitUntil !== undefined;
  return (
    <div>
      <FormControl componentClass="select" style={{marginBottom: 15}} id={idPrefix + '-mode'} aria-label="Wait mode" value={calendar ? calendar.days : until ? 'until' : 'duration'} onChange={event => onModeChange(event.target.value)}>
        <option value="duration">Wait for a duration</option><option value="until">Wait until a date and time</option>
        <option value="weekday">Wait until a weekday</option><option value="weekend">Wait until a weekend day</option>
      </FormControl>
      {calendar ? <div>
        <label htmlFor={idPrefix + '-calendar-time'}>Release time on the next allowed day</label>
        <FormControl type="time" id={idPrefix + '-calendar-time'} aria-label="Day wait release time" value={calendar.time}
          onChange={event => onCalendarChange({...calendar, time: event.target.value})} />
        <label htmlFor={idPrefix + '-calendar-zone'}>Time zone</label>
        <FormControl type="text" list={idPrefix + '-zones'} id={idPrefix + '-calendar-zone'} aria-label="Day wait time zone"
          value={calendar.timezone} placeholder="Europe/London" onChange={event => onCalendarChange({...calendar, timezone: event.target.value})} />
        <datalist id={idPrefix + '-zones'}>{['Europe/London', 'UTC', 'America/New_York', 'Australia/Sydney', 'Asia/Tokyo'].map(zone => <option key={zone} value={zone}/>)}</datalist>
        <p className="help-block">If today is already allowed in this time zone, continue immediately, even before the release time. Otherwise wait for the next allowed day at the selected time. Weekdays are Monday–Friday; weekends are Saturday–Sunday. Public holidays are not excluded.</p>
        <p className="help-block">Place this wait immediately before Send email. It controls when the workflow continues; later steps and delivery delays can change when an email arrives. During a clock change, a missing local time moves forward by the clock change and a repeated time uses its first occurrence.</p>
      </div> : until ? <div>
        <FormControl type="datetime-local" aria-label="Wait until" id={idPrefix + '-until'}
          aria-invalid={invalid || undefined} aria-describedby={invalid ? idPrefix + '-error' : undefined}
          value={moment(waitUntil, moment.ISO_8601, true).isValid() ? moment(waitUntil).format('YYYY-MM-DDTHH:mm') : ''}
          onChange={event => onDateChange(automationWaitInstant(event.target.value))} />
        <p className="help-block">Time zone: {Intl.DateTimeFormat().resolvedOptions().timeZone || 'your browser time zone'}. Saved as an exact instant. Contacts reaching a passed deadline continue immediately.</p>
        {waitUntil && <p className="help-block">Selected deadline: {moment(waitUntil).format('YYYY-MM-DD HH:mm Z')}</p>}
      </div> : <div className="form-inline" style={{minWidth: '280px'}}>{units.map(unit => (
        <span key={unit}>
          <FormControl
            id={idPrefix + '-' + unit}
            type="number"
            min="0"
            step="1"
            aria-label={unit}
            aria-invalid={invalid || undefined}
            aria-describedby={invalid ? idPrefix + '-error' : undefined}
            value={(duration || {})[unit] === undefined ? '' : duration[unit]}
            onChange={event => onChange(unit, event.target.value)}
            style={{width: '70px'}}
          />
          {' '}{unit}{' '}
        </span>
      ))}</div>}
    </div>
  );
}
