import React, { Component } from 'react';
import { Link, withRouter } from 'react-router-dom';
import axios from 'axios';
import { adminNavigation, customerNavigation, isAdministration, activeDestination, storageRead, sectionDestinations } from '../utils/workspaceNavigation';
import './WorkspaceShell.css';

const paths = {
  home: 'M3 10l9-7 9 7v11H3z M9 21v-8h6v8',
  mail: 'M3 5h18v14H3z M3 5l9 8 9-8',
  flow: 'M9 3h6v6H9z M3 16h6v5H3z M15 16h6v5h-6z M12 9v4 M6 16v-3h12v3',
  people: 'M16 21v-3a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v3 M9 3a4 4 0 1 1 0 8 4 4 0 0 1 0-8 M18 4a4 4 0 0 1 0 8 M22 21v-3a4 4 0 0 0-3-4',
  image: 'M3 3h18v18H3z M3 17l6-6 4 4 3-3 5 5 M7 7h.01',
  chart: 'M3 3v18h18 M7 16v-4 M12 16V8 M17 16V5',
  health: 'M2 12h5l3-9 4 18 3-9h5',
  globe: 'M3 12h18 M12 3c-6 6-6 12 0 18 M12 3c6 6 6 12 0 18 M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18',
  archive: 'M3 3h18v5H3z M5 8v13h14V8 M10 12h4',
  activity: 'M4 5h16 M4 12h16 M4 19h16',
  settings: 'M12 8a4 4 0 1 1 0 8 4 4 0 0 1 0-8 M12 2v3 M12 19v3 M2 12h3 M19 12h3 M5 5l2 2 M17 17l2 2 M5 19l2-2 M17 7l2-2',
};
export const WorkspaceIcon = ({ name }) => <svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name] || paths.settings}/></svg>;

export function exitImpersonation(props) {
  // Session storage is tab-scoped. Do not change the administrator's other tab.
  try { window.sessionStorage.removeItem('impersonateid'); } catch (e) { /* still clear in-memory authority */ }
  if (props.exitImpersonation) props.exitImpersonation();
}

export class WorkspaceShell extends Component {
  state = { menuOpen: false, query: '', identity:null, identityError:false };
  generation=0;
  componentDidMount(){this.alive=true;this.loadIdentity();}
  componentWillUnmount(){this.alive=false;++this.generation;}
  loadIdentity=async()=>{
    const generation=++this.generation;
    this.setState({identity:null,identityError:false});
    try{const identity=(await axios.get('/api/workspace/identity')).data;
      if(this.alive && generation===this.generation)this.setState({identity});
    }catch(e){if(this.alive && generation===this.generation)this.setState({identityError:true});}
  };
  componentWillReceiveProps(next) {
    if(next.loggedInImpersonate!==this.props.loggedInImpersonate || next.loggedInUID!==this.props.loggedInUID)this.loadIdentity();
    if (next.location.pathname !== this.props.location.pathname || next.loggedInImpersonate !== this.props.loggedInImpersonate) {
      this.setState({menuOpen: false, query: ''});
    }
  }
  closeMenu = () => this.setState({menuOpen: false}, () => { if (this.menuButton) this.menuButton.focus(); });
  search = event => {
    event.preventDefault();
    this.props.history.push('/workspace/search?q=' + encodeURIComponent(this.state.query.trim().slice(0, 160)));
  };
  render() {
    const p = this.props, admin = isAdministration(p), user = p.user || {};
    const items = admin ? adminNavigation : customerNavigation;
    const active = activeDestination(p.location.pathname, items);
    const company = this.state.identity ? this.state.identity.name : admin ? 'Administration' : 'Customer workspace';
    return <div className="ed-workspace" onKeyDown={event => { if (event.key === 'Escape' && this.state.menuOpen) this.closeMenu(); }}>
      <a className="ed-skip" href="#workspace-main">Skip to content</a>
      <aside className={'ed-sidebar' + (this.state.menuOpen ? ' is-open' : '')} aria-label={admin ? 'Administration' : 'Customer workspace'}>
        <Link className="ed-brand" to="/" onClick={() => this.setState({menuOpen:false})}><span className="ed-brand-mark">e</span><span>EDCOM<small>{admin ? 'Administration' : company}</small></span></Link>
        <nav aria-label="Main navigation">{items.map(item => <Link key={item[1]} to={item[1]} className={'ed-nav-link' + (active === item[1] ? ' is-active' : '')} aria-current={active === item[1] ? 'page' : undefined}><WorkspaceIcon name={item[2]}/><span>{item[0]}</span></Link>)}</nav>
        <nav className="ed-sidebar-bottom" aria-label="Support and settings">
          {!admin && <Link className="ed-nav-link" to="/workspace/settings"><WorkspaceIcon name="settings"/>Settings</Link>}
          <Link className="ed-nav-link" to="/workspace/help"><span aria-hidden="true">?</span>Help</Link>
          <button className="ed-nav-link ed-classic" onClick={() => { try { window.localStorage.setItem('edcom.workspace', 'classic'); } catch (e) {} window.location.reload(); }}>Use previous interface</button>
        </nav>
      </aside>
      <div className="ed-workspace-body">
        <header className="ed-topbar">
          <button ref={node => {this.menuButton=node;}} className="ed-menu-toggle" aria-label={this.state.menuOpen ? 'Close navigation' : 'Open navigation'} aria-expanded={this.state.menuOpen} onClick={() => this.setState({menuOpen:!this.state.menuOpen})}><WorkspaceIcon name="activity"/></button>
          <form role="search" className="ed-global-search" onSubmit={this.search}><label className="sr-only" htmlFor="workspace-search">Search this workspace</label><input id="workspace-search" type="search" value={this.state.query} maxLength={160} placeholder="Search this workspace" onChange={event=>this.setState({query:event.target.value})}/><button type="submit" aria-label="Search">Search</button></form>
          <details className="ed-account"><summary><span className="ed-avatar" aria-hidden="true">{(user.fullname || 'U').trim().slice(0,1)}</span><span>{user.fullname || 'Account'}</span></summary><div className="ed-account-menu"><strong>{company}</strong><span>{admin ? 'Administrator' : p.loggedInImpersonate ? 'Impersonated customer' : 'Customer'}</span><Link to="/changepass">Change password</Link><button onClick={p.doLogout}>Sign out</button></div></details>
        </header>
        {p.loggedInImpersonate && <div className="ed-impersonation" role="status"><span>{this.state.identityError?'Customer identity could not be verified.':this.state.identity?<span>Viewing <strong>{company}</strong> as an impersonated customer.</span>:'Verifying the active customer identity…'}</span><button onClick={() => exitImpersonation(p)}>Return to administration</button></div>}
        <main id="workspace-main" className="ed-main" tabIndex="-1">{!!sectionDestinations(p.location.pathname,p).length && <nav className="ed-section-nav" aria-label="Section navigation">{sectionDestinations(p.location.pathname,p).map(item=><Link key={item[2]} to={item[2]}>{item[1]}</Link>)}</nav>}{p.children}</main>
      </div>
    </div>;
  }
}
export function workspaceEnabled(hostname, storage) {
  // The reviewed workspace is the release default; keep the per-browser fallback.
  const preference = storageRead(storage, 'edcom.workspace', '');
  if (preference === 'classic') return false;
  return true;
}
export default withRouter(WorkspaceShell);
