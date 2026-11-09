import React, { Component } from "react";
import { withRouter } from "react-router-dom";
import Routes from "./Routes";
import axios from "axios";
import qs from "qs";
import Notifications from "./components/Notifications";
import notify from "./utils/notify";
import _ from "underscore";
import parse from "./utils/parse";
import LoaderPanel from "./components/LoaderPanel";
import BackupHealthNotice from "./components/BackupHealthNotice";
import WorkspaceShell, { workspaceEnabled } from "./components/WorkspaceShell";

import './App.css';

export function sessionRequestIsCurrent(config,state) {
  const headers=config && config.headers;
  if(!config || !config.url || !config.url.startsWith('/api/') || !headers || !headers['X-Auth-UID'])return true;
  return headers['X-Auth-UID']===state.loggedInUID && headers['X-Auth-Cookie']===state.loggedInCookie &&
    (headers['X-Auth-Impersonate'] || '')===(state.loggedInImpersonate || '');
}

export class App extends Component {
  constructor(props) {
    super(props);

    var p = parse(this);

    var uid = '', cookie = '', impersonate = '';
    if (p.impersonate) {
      impersonate = p.impersonate;
      try { if(window.sessionStorage)window.sessionStorage.setItem('impersonateid',impersonate); } catch (e) {}
    }
    try {
      if(window.localStorage){const savedUID=window.localStorage.getItem('uid'),savedCookie=window.localStorage.getItem('cookieid');if(savedUID && savedCookie){uid=savedUID;cookie=savedCookie;}}
    } catch (e) {}
    try { if(window.sessionStorage)impersonate=window.sessionStorage.getItem('impersonateid') || impersonate; } catch (e) {}

    this.state = {
      loggedInUID: uid,
      loggedInCookie: cookie,
      loggedInImpersonate: impersonate,
    };
  }

  componentWillMount() {
    this.responseInterceptor = axios.interceptors.response.use(null, _.bind(function(r) {
      // An old account request must not redirect or notify a newer session.
      if(!sessionRequestIsCurrent((r.response && r.response.config) || r.config,this.state))return Promise.reject(r);
      if (r.response && r.response.config && r.response.config.url && r.response.config.url.match(/[?&]disablenotify=true/)) {
        return Promise.reject(r);
      }
      if (r.response && r.response.status === 401 && (!["/login", "/reset", "/emailreset", "/welcome", "/activate"].includes(this.props.history.location.pathname))) {
        if (r.response.data && r.response.data.title === 'Impersonation Mismatch') {
          notify.show("You cannot access the user portal from this tab, redirecting to admin portal", "error");
          this.props.history.replace("/");
        } else {
          var url = this.props.history.location.pathname;
          if (this.props.history.location.search)
            url += this.props.history.location.search;
          this.goToLogin(url);
        }
      } else {
        if (r.response) {
          if (r.response.data) {
            var d = r.response.data;
            if (d.description)
              notify.show(d.description, "error");
            else if (d.title)
              notify.show(d.title, "error");
            else if (d.message)
              notify.show(d.message, "error");
            else
              notify.show(r.response.data.toString(), "error");
          } else
            notify.show(r.response.statusText.toString(), "error");
        } else if (r.request) {
          notify.show("No HTTP response received", "error");
        } else {
          notify.show(r.message.toString(), "error");
        }
      }
      return Promise.reject(r);
    }, this));
    this.requestInterceptor = axios.interceptors.request.use(_.bind(function(c) {
      if (c.url !== "/api/login") {
        if (this.state.loggedInUID && this.state.loggedInCookie && c.url.startsWith("/api/")) {
          c.headers['X-Auth-UID'] = this.state.loggedInUID;
          c.headers['X-Auth-Cookie'] = this.state.loggedInCookie;
          c.headers['X-Auth-Impersonate'] = this.state.loggedInImpersonate;
        }
      }
      return c;
    }, this));

    this.reloadUser(true);
  }

  componentWillUnmount(){
    this.disposed=true;
    axios.interceptors.response.eject(this.responseInterceptor);
    axios.interceptors.request.eject(this.requestInterceptor);
  }

  setFaviconAndCSS(url, customcss) {
    const head = document.getElementsByTagName('head')[0];
    const links = head.querySelectorAll('link');
    for (let i = links.length - 1; i >= 0; i--) {
      if (links[i].getAttribute('rel') === 'icon' || links[i].getAttribute('rel') === 'shortcut icon') {
        head.removeChild(links[i])
      }
    }

    const link = document.createElement('link');
    link.type='image/x-icon';
    link.rel='icon';
    link.href=url;
    head.appendChild(link);
    const link2 = document.createElement('link');
    link2.rel='shortcut icon';
    link2.href=url;
    head.appendChild(link2);

    const style = document.getElementById('frontend-customcss');
    if (style) {
      head.removeChild(style);
    }

    if (customcss) {
      const custom = document.createElement('style');
      custom.id = 'frontend-customcss';
      custom.innerText = customcss;
      head.appendChild(custom);
    }
  }

  resetFaviconAndCSS() {
    this.setFaviconAndCSS('/favicon.ico', null);
  }

  reloadUser = async first => {
    if (this.state.loggedInUID) {
      const uid=this.state.loggedInUID, impersonate=this.state.loggedInImpersonate;
      let user;
      try {
        this.setState({sessionError:false});
        user=(await axios.get('/api/users/' + uid)).data;
      } catch (e) {
        if(!this.disposed && uid===this.state.loggedInUID && impersonate===this.state.loggedInImpersonate && (!e.response || e.response.status!==401))this.setState({sessionError:true});
        return;
      }
      if(this.disposed || uid!==this.state.loggedInUID || impersonate!==this.state.loggedInImpersonate)return;
      this.setState({user}, () => {
        if (this.state.user) {
          if (this.state.user.frontend) {
            this.setFaviconAndCSS(this.state.user.frontend.favicon || '/favicon-ed.ico', this.state.user.frontend.customcss);
          } else {
            this.setFaviconAndCSS('/favicon-ed.ico', null);
          }
        } else {
          this.resetFaviconAndCSS();
        }
      });
    }
  }

  login = (uid, cookie) => {
    this.setState({
      loggedInUID: uid,
      loggedInCookie: cookie,
      loggedInImpersonate: '',
    }, this.reloadUser.bind(null, true));
  }

  setImpersonate = (cid, path) => {
    if (!path) {
      path = '/';
    }
    window.open(path + '?impersonate=' + cid, '_blank');
  }

  doLogout = async () => {
    axios.post('/api/logout').then(() => {
      this.goToLogin();
    }).catch(() => {
      this.goToLogin();
    });
  }

  exitImpersonation = () => {
    try{window.sessionStorage.removeItem('impersonateid');}catch(e){}
    this.setState({loggedInImpersonate: '', user: null}, async () => {
      // Leave the customer route before the administrator identity remounts it.
      this.props.history.replace('/customers');
      await this.reloadUser();
    });
  }

  logout = () => {
    try{window.localStorage.removeItem('uid');window.localStorage.removeItem('cookieid');}catch(e){}
    try{window.sessionStorage.removeItem('impersonateid');}catch(e){}
    this.setState({
      loggedInUID: '',
      loggedInCookie: '',
      loggedInImpersonate: '',
      user: null,
    }, () => {
      this.resetFaviconAndCSS();
    });
  }

  goToLogin = url => {
    this.logout();
    
    if (url) {
      this.props.history.push({pathname: "/login", search: qs.stringify({redirect: url})});
    } else {
      this.props.history.push("/login");
    }
  }

  render() {
    const childProps = {
      login: this.login,
      logout: this.logout,
      user: this.state.user,
      doLogout: this.doLogout,
      setImpersonate: this.setImpersonate,
      loggedInUID: this.state.loggedInUID,
      loggedInCookie: this.state.loggedInCookie,
      loggedInImpersonate: this.state.loggedInImpersonate,
      reloadUser: this.reloadUser,
      setFaviconAndCSS: this.setFaviconAndCSS,
      exitImpersonation: this.exitImpersonation,
    };
    let preview = false;
    try { preview = workspaceEnabled(window.location.hostname, window.localStorage); } catch (e) {
      preview = workspaceEnabled(window.location.hostname, null);
    }
    const useWorkspace = preview && this.state.user && this.state.loggedInUID &&
      !['/login', '/reset', '/emailreset', '/activate', '/welcome'].includes(this.props.location.pathname);
    const routes = <Routes childProps={{...childProps, workspacePreview: useWorkspace}} />;
    if(this.state.loggedInUID && !this.state.user && this.state.sessionError)return <div className="ed-session-error" role="alert"><h1>Workspace unavailable</h1><p>Your session could not be checked. Check your connection and retry.</p><button className="btn btn-primary" onClick={()=>this.reloadUser()}>Retry</button></div>;
    return (
      <LoaderPanel isLoading={this.state.loggedInUID && !this.state.user}>
        <div className="App">
          <Notifications />
          {this.state.user && this.state.user.admin === true && !this.state.loggedInImpersonate && <BackupHealthNotice />}
          {useWorkspace ? <WorkspaceShell {...childProps}>{routes}</WorkspaceShell> : <div className={preview?'ed-public':undefined}>{this.state.user && <div className="alert alert-info"><span>You are using the previous interface. </span><button className="btn btn-default" onClick={()=>{try{window.localStorage.removeItem('edcom.workspace');window.location.reload();}catch(e){notify.show('Browser storage is unavailable. Allow local storage to change the interface preference.','error');}}}>Try new workspace</button></div>}{routes}</div>}
        </div>
      </LoaderPanel>
    );
  }
}

export default withRouter(App);
