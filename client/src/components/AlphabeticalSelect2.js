import React, {Component} from 'react';
import Select2 from 'react-select2-wrapper';
import {alphabeticalSelect2Options} from '../utils/alphabeticalOptions';

// Cache the options object: the installed Select2 wrapper reinitialises when
// that reference changes. Keep existing caller options and event handlers.
export default class AlphabeticalSelect2 extends Component {
  sortedOptions(options) {
    if (!this.options || this.originalOptions !== options) {
      this.originalOptions = options;
      this.options = {...options, sorter: alphabeticalSelect2Options};
    }
    return this.options;
  }
  render() {
    const {alphabetical = true, options, data, ...props} = this.props;
    return <Select2 {...props} data={alphabetical ? alphabeticalSelect2Options(data) : data}
      options={alphabetical ? this.sortedOptions(options) : options} />;
  }
}
