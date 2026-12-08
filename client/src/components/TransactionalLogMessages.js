import React, { Component } from 'react';
import { Table, Modal, Button } from 'react-bootstrap';
import moment from 'moment';
import TransactionalDeliveryStatus from './TransactionalDeliveryStatus';
import { transactionalOpened, transactionalStatus } from '../utils/transactionalLog';

const address = (name, email) => email ? (name ? name + ' <' + email + '>' : email) : (name || 'Not recorded');
const yesNo = value => value ? 'Yes' : 'No';

export default class TransactionalLogMessages extends Component {
  state = { selected: null };

  open = (record, event) => {
    event.currentTarget.focus();
    this.setState({selected: record});
  }

  close = () => this.setState({selected: null});

  keyDown = (record, event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      this.open(record, event);
    }
  }

  rowClass(record) {
    const status = transactionalStatus(record);
    if (['Delivered', 'Opened', 'Clicked', 'Accepted by recipient server'].indexOf(status) !== -1) return 'table-success';
    if (['Injected', 'Sending', 'Sent', 'Submitting', 'Submitted', 'Simulated'].indexOf(status) !== -1) return 'table-info';
    if (['Deferred', 'Soft bounced', 'Submission unconfirmed', 'Held', 'Historical send recorded'].indexOf(status) !== -1) return 'table-warning';
    return 'table-danger';
  }

  render() {
    const selected = this.state.selected;
    return <div>
      <Table className="space15 log-table" responsive>
        <caption className="log-table-help">Select a message to view delivery details.</caption>
        <thead><tr>
          <th>Status</th><th>From</th><th>To</th><th>Subject</th><th>Date and time</th>
          <th className="text-center">Opened</th><th className="text-center">Clicked</th>
        </tr></thead>
        <tbody>{this.props.records.map(record => <tr key={record.id}
          className={'log-message-row ' + this.rowClass(record)} tabIndex={0}
          aria-label={'View message details: ' + record.subject + ' to ' + record.to}
          onClick={event => this.open(record, event)} onKeyDown={event => this.keyDown(record, event)}>
          <td>{transactionalStatus(record)}</td>
          <td>{address(record.fromname, record.fromemail)}</td>
          <td>{address(record.toname, record.to)}</td>
          <td>{record.subject}</td>
          <td>{record.ts ? <time dateTime={record.ts}>{moment(record.ts).format('l')}<br />{moment(record.ts).format('LTS')}</time> : 'Not recorded'}</td>
          <td className="text-center">{transactionalOpened(record) ? <i className="fa fa-check-square-o" role="img" aria-label="Opened" /> : <span className="sr-only">Not opened</span>}</td>
          <td className="text-center">{record.click ? <i className="fa fa-check-square-o" role="img" aria-label="Clicked" /> : <span className="sr-only">Not clicked</span>}</td>
        </tr>)}</tbody>
      </Table>
      <Modal className="log-message-modal" show={Boolean(selected)} onHide={this.close} bsSize="large" animation={false}>
        <Modal.Header closeButton><Modal.Title>{this.props.title || 'Transactional message details'}</Modal.Title></Modal.Header>
        <Modal.Body>{selected && <div><dl className="log-message-details">
          <dt>Status</dt><dd>{transactionalStatus(selected)}</dd>
          <dt>Event</dt><dd>{selected.event || 'Delivery'}</dd>
          <dt>From</dt><dd>{address(selected.fromname, selected.fromemail)}</dd>
          <dt>To</dt><dd>{address(selected.toname, selected.to)}</dd>
          <dt>Subject</dt><dd>{selected.subject}</dd>
          <dt>Date and time</dt><dd>{selected.ts ? moment(selected.ts).format('l LTS') : 'Not recorded'}</dd>
          {selected.source_name && <dt>Campaign or sequence</dt>}{selected.source_name && <dd>{selected.source_name}</dd>}
          {selected.provider && <dt>Sending service</dt>}{selected.provider && <dd>{selected.provider}</dd>}
          {selected.message_id && <dt>Message reference</dt>}{selected.message_id && <dd>{selected.message_id}</dd>}
          {selected.history_note && <dt>History coverage</dt>}{selected.history_note && <dd>{selected.history_note}</dd>}
          {selected.last_event_at && <dt>Latest recorded event</dt>}
          {selected.last_event_at && <dd>{moment(selected.last_event_at).format('l LTS')}</dd>}
          <dt>Tag</dt><dd>{selected.tag || 'untagged'}</dd>
          <dt>Delivery evidence</dt><dd>{selected.delivery ?
            <TransactionalDeliveryStatus delivery={selected.delivery} /> :
            selected.error || selected.status || 'No additional delivery detail recorded.'}</dd>
          <dt>Opened</dt><dd>{yesNo(transactionalOpened(selected))}{selected.click && !selected.open ? ' (inferred from the click; no separate open event recorded)' : ''}</dd>
          <dt>Clicked</dt><dd>{yesNo(selected.click)}</dd>
          <dt>Unsubscribed</dt><dd>{yesNo(selected.unsub)}</dd>
          <dt>Complained</dt><dd>{yesNo(selected.complaint)}</dd>
        </dl>
          {selected.history && <div className="log-message-history">
            <h5>Recorded history</h5>
            {selected.history_truncated && <p>{selected.history_count_unknown ? 'Showing the latest available events. Additional recorded history has been omitted.' : 'Showing the latest '+selected.history.length+' of '+selected.event_count+' recorded events.'}</p>}
            <Table responsive><thead><tr><th>Date and time</th><th>Event</th><th>Detail</th></tr></thead>
              <tbody>{selected.history.map(event => <tr key={event.id}>
                <td>{moment(event.ts).format('l LTS')}</td><td>{event.event || 'Delivery'}</td>
                <td>{event.error || event.status || '—'}</td>
              </tr>)}</tbody>
            </Table>
          </div>}
        </div>}</Modal.Body>
        <Modal.Footer><Button onClick={this.close}>Close</Button></Modal.Footer>
      </Modal>
    </div>;
  }
}
