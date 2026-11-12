import React from 'react';
import {DropdownButton} from 'react-bootstrap';
import {alphabeticalMenuChildren} from '../utils/alphabeticalChildren';
export default function AlphabeticalDropdownButton({children,...props}) {
  return <DropdownButton {...props}>{alphabeticalMenuChildren(children)}</DropdownButton>;
}
