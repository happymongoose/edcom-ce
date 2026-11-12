import React from 'react';
import {NavDropdown} from 'react-bootstrap';
import {alphabeticalMenuChildren} from '../utils/alphabeticalChildren';
export default function AlphabeticalNavDropdown({children,...props}) {
  return <NavDropdown {...props}>{alphabeticalMenuChildren(children)}</NavDropdown>;
}
