import React, {Component} from 'react';
import {alphabeticalOptionChildren} from '../utils/alphabeticalChildren';
export default class AlphabeticalSelect extends Component {
  focus=()=>this.select && this.select.focus();
  render(){const {children,alphabetical=true,...props}=this.props;
    return <select {...props} ref={element=>{this.select=element;}}>{alphabetical?alphabeticalOptionChildren(children):children}</select>;
  }
}
