import React, {Component} from 'react';
import $ from 'jquery';
import Select2 from '../components/AlphabeticalSelect2';
import './LinkedAutomationPicker.css';

const searchOptions = {placeholder: 'Search automations to add…', closeOnSelect: true};

export default class LinkedAutomationPicker extends Component {
  labelControl = () => {
    $(this.container).find('[role="combobox"]').attr({
      'aria-label': 'Add a linked automation',
      'aria-describedby': this.props.id + '-help',
    });
  }
  componentDidMount() { this.labelControl(); }
  componentDidUpdate() { this.labelControl(); }

  render() {
    const {id, value = [], automations = [], currentId, disabled, onChange} = this.props;
    const available = automations.filter(item => item.id !== currentId && !value.includes(item.id) && !item.archived);
    const name = selected => {
      const item = automations.find(item => item.id === selected);
      return item ? item.name : 'Unavailable automation (' + selected + ')';
    };
    const full = value.length >= 100;
    const selected = value.slice().sort((a, b) => name(a).localeCompare(name(b)));
    return <div className="form-group automation-linked-picker" ref={element => {this.container = element;}}>
      <label htmlFor={id}>Also include replies to… <span className="text-muted">(optional)</span></label>
      <p id={id + '-help'} className="help-block">Add earlier automations in this journey. Replies to this automation are always included.</p>
      <div className="automation-linked-picker-search">
        <Select2 id={id} value="" disabled={!!disabled || full || !available.length}
          data={[{id: '', text: ''}].concat(available.map(item => ({id: item.id, text: item.name})))}
          style={{width: '100%'}} options={searchOptions}
          onOpen={() => $('.select2-container--open .select2-search__field').attr('aria-label', 'Search automations')}
          onSelect={event => {
            const selectedId = event.params.data.id;
            if (!disabled && !full && available.some(item => item.id === selectedId)) onChange(value.concat(selectedId));
            $(this.container).find('select').val('').trigger('change.select2');
          }} />
      </div>
      {!selected.length && <p className="help-block">No other automations linked.</p>}
      {!!selected.length && <ul className="automation-linked-picker-selections" aria-label="Linked automations">
        {selected.map(selectedId => <li key={selectedId}>
          <span className="automation-linked-picker-name">{name(selectedId)}</span>
          <button type="button" className="btn btn-default" disabled={disabled}
            aria-label={'Remove ' + name(selectedId)}
            onClick={() => onChange(value.filter(item => item !== selectedId))}>Remove</button>
        </li>)}
      </ul>}
      {full && <p className="help-block">Remove an automation before adding another. Up to 100 can be linked.</p>}
      {!available.length && <p className="help-block">No other automations are available to add.</p>}
    </div>;
  }
}
