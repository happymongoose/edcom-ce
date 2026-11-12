import React from 'react';
import {FormControl} from 'react-bootstrap';

export const clickHistoryTypes = ['clicked_any_marketing_email', 'not_clicked_any_marketing_email'];
export function clickHistoryWindowError(value) {
  if (value === undefined) return '';
  if (!value || Object.keys(value).sort().join(',') !== 'amount,unit' || !['days', 'months'].includes(value.unit) || !Number.isInteger(value.amount) || value.amount < 1 || value.amount > (value.unit === 'days' ? 3650 : 120)) return 'Use 1–3650 days or 1–120 months.';
  return '';
}
export function clickHistoryWindowSummary(value) {
  return value ? 'in the last ' + value.amount + ' ' + value.unit : 'at any time';
}
const presets = [
  {id: 'any', label: 'Any time'}, {id: '7-days', label: 'Last 7 days', value: {amount: 7, unit: 'days'}},
  {id: '28-days', label: 'Last 28 days', value: {amount: 28, unit: 'days'}},
  {id: '3-months', label: 'Last 3 months', value: {amount: 3, unit: 'months'}},
  {id: '6-months', label: 'Last 6 months', value: {amount: 6, unit: 'months'}},
  {id: '12-months', label: 'Last 12 months', value: {amount: 12, unit: 'months'}},
];
export default class EmailClickHistoryFields extends React.Component {
  state = {custom: false};
  render() {
  const {id, value, onChange} = this.props;
  const editable = value || {amount: '', unit: 'days'};
  const preset = this.state.custom ? 'custom' : value === undefined ? 'any' : (presets.find(option => option.value && value && option.value.amount === value.amount && option.value.unit === value.unit) || {}).id || 'custom';
  const error = clickHistoryWindowError(value);
  return <div>
    <label htmlFor={id + '-period'}>Lookback period (optional)</label>
    <FormControl id={id + '-period'} componentClass="select" value={preset} aria-label="Click history lookback period"
      onChange={event => {const selected = event.target.value; this.setState({custom: selected === 'custom'}); onChange(selected === 'custom' ? {amount: 30, unit: 'days'} : (presets.find(option => option.id === selected) || {}).value);}}>
      {presets.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
      <option value="custom">Custom period</option>
    </FormControl>
    {preset === 'custom' && <div className="form-inline" style={{marginTop: 8}}>
      <FormControl id={id + '-amount'} aria-label="Click history amount" type="number" min="1" step="1" value={editable.amount}
        onChange={event => onChange({...editable, amount: event.target.value === '' ? '' : Number(event.target.value)})}/>{' '}
      <FormControl id={id + '-unit'} aria-label="Click history unit" componentClass="select" value={editable.unit}
        onChange={event => onChange({...editable, unit: event.target.value})}>
        <option value="days">days</option><option value="months">months</option>
      </FormControl>
    </div>}
    {error && <p role="alert" className="text-danger">{error}</p>}
    <p className="help-block">Checks recorded link clicks in campaigns and automation emails, across all journeys and enrolments. Transactional emails are excluded. Months are calendar months; the period ends when this rule is evaluated.</p>
  </div>;
  }
}
