import React from 'react';
import MenuNavbar from './MenuNavbar';
import TitlePage from './TitlePage';
import {isAdministration} from '../utils/workspaceNavigation';

export default function adminOnly(Component) {
  return function AdminOnly(props) {
    if (isAdministration(props)) return <Component {...props}/>;
    return <MenuNavbar {...props}>
      <TitlePage title="Administrator access required"/>
      <p role="alert">Domain throttles are managed by an administrator across all customer accounts.</p>
    </MenuNavbar>;
  };
}
