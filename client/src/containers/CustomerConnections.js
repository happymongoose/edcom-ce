import React, {Component} from 'react';
import axios from 'axios';
import {Alert, Button, Modal} from 'react-bootstrap';
import {Link} from 'react-router-dom';
import MenuNavbar from '../components/MenuNavbar';
import TitlePage from '../components/TitlePage';

const identity=props=>[props.loggedInUID,props.loggedInCookie,props.loggedInImpersonate].join(':');
const message=error=>(error.response && error.response.data && (error.response.data.description || error.response.data.title)) || 'Unable to save connection settings. Please try again.';
const headers=props=>({'X-Auth-UID':props.loggedInUID,'X-Auth-Cookie':props.loggedInCookie,
  'X-Auth-Impersonate':props.loggedInImpersonate || '', 'X-Customer-Connection-Action':'1'});
const blankSecret=()=>({password:'',token:''});

export class ConnectionForm extends Component {
  constructor(props){super(props);this.state={form:{...props.connection.config,...blankSecret()},busy:false,error:'',success:'',confirmRemove:false};}
  componentDidMount(){this.alive=true;}
  componentWillUnmount(){this.alive=false;}
  componentWillReceiveProps(next){if(next.connection!==this.props.connection)this.setState({form:{...next.connection.config,...blankSecret()},confirmRemove:false});}
  contextChanged=()=>{
    const c=this.props.connection, f=this.state.form;
    return (c.provider==='postmark'?['username','stream_id']:['server_url','auth_mode','username']).some(key=>f[key]!==c.config[key]);
  }
  change=event=>{
    const {name,value}=event.target;
    this.setState(state=>({form:{...state.form,[name]:value,...(name==='auth_mode'?{...blankSecret(),username:''}:{}),
      ...(name==='server_url'?blankSecret():{})},error:'',success:''}));
  }
  cancel=()=>this.setState({form:{...this.props.connection.config,...blankSecret()},error:'',success:'',confirmRemove:false});
  submit=async(event,remove=false)=>{
    if(event)event.preventDefault();if(this.posting)return;
    this.posting=true;this.setState({busy:true,error:'',success:''});
    const c=this.props.connection;
    const payload=remove?{revision:c.revision}:{revision:c.revision,...Object.keys(c.config).reduce((result,key)=>({...result,[key]:this.state.form[key]}),{})};
    if(!remove){const field=c.provider==='ntfy' && this.state.form.auth_mode==='token'?'token':'password';if(this.state.form[field])payload[field]=this.state.form[field];}
    try{
      const response=await (remove?axios.post('/api/customer-connections/'+c.provider+'/remove',payload,{headers:headers(this.props)}):axios.put('/api/customer-connections/'+c.provider,payload,{headers:headers(this.props)}));
      if(!this.alive)return;
      this.setState({form:{...response.data.config,...blankSecret()},confirmRemove:false,success:remove?'Connection removed.':'Connection saved. It has not been verified with the provider.'});
      this.props.onSaved(response.data);
    }catch(error){if(this.alive)this.setState({error:message(error),confirmRemove:false});}
    finally{this.posting=false;if(this.alive)this.setState({busy:false});}
  }
  render(){
    const c=this.props.connection, {form,busy,error,success}=this.state;
    const postmark=c.provider==='postmark', title=postmark?'Postmark':'ntfy';
    const secretField=!postmark && form.auth_mode==='token'?'token':'password';
    const replacementRequired=!c.configured || this.contextChanged();
    const field=(name,label,options={})=><div className="form-group" key={name}>
      <label htmlFor={c.provider+'-'+name}>{label}</label>
      <input id={c.provider+'-'+name} name={name} className="form-control" value={form[name]} onChange={this.change}
        disabled={busy || !this.props.encryptionReady} autoComplete="off" maxLength={name==='server_url'?1024:256} {...options}/>
    </div>;
    return <section className="ed-surface" aria-labelledby={c.provider+'-title'} style={{marginBottom:24,maxWidth:760}}>
      <h2 id={c.provider+'-title'}>{title}</h2>
      <p role="status">{c.configured?'Saved · not yet verified':'Not configured'}</p>
      {error && <Alert bsStyle="danger" role="alert">{error}</Alert>}
      {success && <Alert bsStyle="success" role="status">{success}</Alert>}
      <form onSubmit={this.submit}>
        {postmark?<div><p>Use your own Postmark SMTP credentials. Sending uses smtp.postmarkapp.com, port 587, with encrypted STARTTLS.</p>
          {field('username','SMTP username / access key',{required:true})}
          {field('stream_id','Message stream ID',{required:true,maxLength:100})}
          <p className="help-block">Use outbound for the default transactional stream, or enter your transactional stream ID. Your sending address must also be verified in Postmark.</p>
        </div>:<div>
          {field('server_url','Server URL',{type:'url',required:true})}
          <p className="help-block">Use https://ntfy.sh or your own public HTTPS ntfy server. Enter the server address only, without a topic or login.</p>
          <div className="form-group"><label htmlFor="ntfy-auth_mode">Authentication</label>
            <select id="ntfy-auth_mode" name="auth_mode" className="form-control" value={form.auth_mode} onChange={this.change} disabled={busy || !this.props.encryptionReady}>
              <option value="token">Access token</option><option value="password">Username and password</option>
            </select></div>
          {form.auth_mode==='password' && field('username','Username',{required:true})}
          {field('default_topic','Default topic (optional)',{maxLength:64})}
          <p className="help-block">Notifications will go to subscribers of this topic. Choose a restricted topic for private information.</p>
        </div>}
        {c.configured && <p>{secretField==='token'?'Token saved.':'Password saved.'} Leave the replacement field empty to keep it.</p>}
        {field(secretField,(c.configured?'Replacement ':'')+(secretField==='token'?'access token':'password / secret key'),
          {type:'password',autoComplete:'new-password',required:replacementRequired,maxLength:4096})}
        {c.configured && this.contextChanged() && <p className="help-block">Re-enter your secret when changing the server, username, stream or authentication method.</p>}
        <div style={{display:'flex',flexWrap:'wrap',gap:10,marginTop:16}}>
          <Button type="submit" bsStyle="primary" disabled={busy || !this.props.encryptionReady}>{busy?'Saving…':'Save '+title+' connection'}</Button>
          <Button type="button" onClick={this.cancel} disabled={busy}>Cancel changes</Button>
          {c.configured && <Button type="button" bsStyle="danger" onClick={()=>this.setState({confirmRemove:true})} disabled={busy}>Remove {title} connection</Button>}
        </div>
      </form>
      <Modal show={this.state.confirmRemove} onHide={()=>!busy && this.setState({confirmRemove:false})} aria-labelledby={c.provider+'-remove-title'}>
        <Modal.Header><Modal.Title id={c.provider+'-remove-title'}>Remove {title} connection</Modal.Title></Modal.Header>
        <Modal.Body>Remove this customer's saved {title} credentials? You will need to enter them again to reconnect. This does not revoke them at {title}.</Modal.Body>
        <Modal.Footer><Button disabled={busy} onClick={()=>this.setState({confirmRemove:false})}>Cancel</Button><Button bsStyle="danger" disabled={busy} onClick={()=>this.submit(null,true)}>Remove connection</Button></Modal.Footer>
      </Modal>
    </section>;
  }
}

export default class CustomerConnections extends Component {
  state={view:null,error:''};
  componentDidMount(){this.alive=true;this.generation=0;this.load();}
  componentWillReceiveProps(next){if(identity(next)!==identity(this.props)){this.generation+=1;this.setState({view:null,error:''});}}
  componentDidUpdate(previous){if(identity(previous)!==identity(this.props))this.load();}
  componentWillUnmount(){this.alive=false;this.generation+=1;}
  load=async()=>{
    if(this.props.user && this.props.user.admin && !this.props.loggedInImpersonate)return;
    const generation=++this.generation;
    try{
      const {data}=await axios.get('/api/customer-connections',{headers:headers(this.props)});
      if(this.alive && generation===this.generation)this.setState({view:data,error:''});
    }catch(error){if(this.alive && generation===this.generation)this.setState({error:message(error)});}
  }
  saved=connection=>this.setState(state=>({view:{...state.view,connections:state.view.connections.map(c=>c.provider===connection.provider?connection:c)}}));
  render(){const {view,error}=this.state;const admin=this.props.user && this.props.user.admin && !this.props.loggedInImpersonate;
    return <MenuNavbar {...this.props}><TitlePage title="Connections"/>
      <div className="container" style={{maxWidth:960,paddingBottom:32}}>
        <p><Link to="/workspace/settings">← Settings</Link></p>
        <p>Save your own Postmark and ntfy logins here. Saved secrets are encrypted and are never shown again.</p>
        <p>Saving these settings does not send emails or notifications, or verify the login with the provider.</p>
        {admin?<Alert bsStyle="info">Use Login as Customer to manage a customer's connections.</Alert>:<div>
          {error && <Alert bsStyle="danger" role="alert">{error} <Button onClick={this.load}>Reload settings</Button></Alert>}
          {!view && !error && <p role="status">Loading connections…</p>}
          {view && !view.encryption_ready && <Alert bsStyle="warning">Secure credential storage is unavailable. Ask the operator to check the server configuration before saving.</Alert>}
          {view && view.connections.map(c=><ConnectionForm key={identity(this.props)+':'+c.provider} {...this.props} connection={c}
            encryptionReady={view.encryption_ready} onSaved={this.saved}/>)}
        </div>}
      </div>
    </MenuNavbar>;
  }
}
