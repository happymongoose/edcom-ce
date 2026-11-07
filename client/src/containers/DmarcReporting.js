import React, {Component} from 'react';
import axios from 'axios';
import {Alert, Button, Table, Checkbox} from 'react-bootstrap';
import MenuNavbar from '../components/MenuNavbar';
import TitlePage from '../components/TitlePage';
import {FormControlLabel} from '../components/FormControls';
import './Deliverability.css';

const blank=()=>({mode:'imap',confirm_switch:false,label:'',report_address:'',imap_host:'',imap_port:993,username:'',password:'',domainsText:'',enabled:true});
const date=value=>value?new Date(value).toLocaleString('en-GB',{timeZone:'Europe/London'}):'Not recorded';
const errorText=error=>(error.response && error.response.data && (error.response.data.title || error.response.data.description)) || 'The request failed. Please retry.';
const initial=()=>({view:null,form:blank(),busy:false,error:'',message:'',dirty:false,detail:null,confirmDisconnect:false});
export default class DmarcReporting extends Component {
  state=initial();
  componentDidMount(){this.alive=true;this.generation=0;this.load(true);this.timer=setInterval(()=>this.load(),15000);}
  componentWillReceiveProps(next){
    if(['loggedInUID','loggedInCookie','loggedInImpersonate'].some(key=>next[key]!==this.props[key])){
      this.generation+=1;this.loading=false;this.posting=false;this.setState(initial());
    }
  }
  componentDidUpdate(previous){
    if(['loggedInUID','loggedInCookie','loggedInImpersonate'].some(key=>previous[key]!==this.props[key]))this.load(true);
  }
  componentWillUnmount(){this.alive=false;this.generation+=1;clearInterval(this.timer);}
  headers=()=>({'X-Auth-UID':this.props.loggedInUID,'X-Auth-Cookie':this.props.loggedInCookie,
    'X-Auth-Impersonate':this.props.loggedInImpersonate || '','X-DMARC-Action':'1'});
  formFor=view=>Object.assign(blank(),view.mailbox || {},{mode:view.mailbox && view.mailbox.mode==='managed'?'managed':'imap',confirm_switch:false,password:'',domainsText:(view.domains || []).map(x=>x.domain).join('\n')});
  load=async(reset=false,force=false)=>{
    if(this.loading || (this.posting && !force))return;
    this.loading=true;const generation=this.generation;
    try{
      const {data}=await axios.get('/api/dmarc-reporting',{headers:this.headers()});
      if(this.alive && generation===this.generation)this.setState(Object.assign({view:data},reset?{form:this.formFor(data),dirty:false}:{}));
    }catch(error){if(this.alive && generation===this.generation)this.setState({error:errorText(error)});}
    finally{if(generation===this.generation)this.loading=false;}
  };
  change=event=>this.setState({form:Object.assign({},this.state.form,{[event.target.id]:event.target.value}),dirty:true});
  save=async event=>{
    event.preventDefault();if(this.posting)return;
    this.posting=true;this.loading=false;const generation=++this.generation;
    this.setState({busy:true,error:'',message:''});
    const form=this.state.form;
    const domains=form.domainsText.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
    const payload=form.mode==='managed'?{domains,enabled:form.enabled,confirm_switch:form.confirm_switch}:{label:form.label,report_address:form.report_address,imap_host:form.imap_host,imap_port:993,
      username:form.username,password:form.password,enabled:form.enabled,
      domains};
    try{
      const {data}=await axios.put(form.mode==='managed'?'/api/dmarc-reporting/managed':'/api/dmarc-reporting',payload,{headers:this.headers()});
      if(this.alive && generation===this.generation)this.setState({view:data,form:this.formFor(data),dirty:false,
        message:form.mode==='managed'?'Reporting settings saved. Verify the listed domains before collection can begin.':'Mailbox settings saved. Verify the listed domains before collection can begin.'});
    }catch(error){if(this.alive && generation===this.generation)this.setState({error:errorText(error)});}
    finally{if(generation===this.generation){this.posting=false;this.setState({busy:false});}}
  };
  action=async(action,payload={})=>{
    if(this.posting)return;
    this.posting=true;this.loading=false;const generation=++this.generation;
    this.setState({busy:true,error:'',message:''});
    try{
      const {data}=await axios.post('/api/dmarc-reporting/actions/'+action,payload,{headers:this.headers()});
      if(!this.alive || generation!==this.generation)return;
      if(action==='collect')await this.load(false,true);
      else this.setState({view:data,form:this.state.dirty?this.state.form:this.formFor(data)});
      if(this.alive && generation===this.generation)this.setState({message:action==='collect'?(this.state.view && this.state.view.mailbox && this.state.view.mailbox.mode==='managed'?'Check queued for the next one-minute scheduler tick.':'Check queued for the next five-minute scheduler tick.'):
        action==='verify'?'Domain ownership verified.':this.state.view && this.state.view.mailbox && this.state.view.mailbox.mode==='managed'?'Collection stopped and managed reporting addresses deactivated. Saved reports are retained.':'Collection stopped and the stored password removed. Saved reports are retained.'});
    }catch(error){if(this.alive && generation===this.generation)this.setState({error:errorText(error)});}
    finally{if(generation===this.generation){this.posting=false;this.setState({busy:false});}}
  };
  detail=async key=>{
    const generation=this.generation;
    try{
      const {data}=await axios.get('/api/dmarc-reporting/reports/'+key,{headers:this.headers()});
      if(this.alive && generation===this.generation)this.setState({detail:data});
    }catch(error){if(this.alive && generation===this.generation)this.setState({error:errorText(error)});}
  };
  render(){
    const {view,form,busy,error,message,detail}=this.state;
    const mailbox=view && view.mailbox;
    const state=(mailbox && mailbox.state) || {};
    const managed=!!(mailbox && mailbox.mode==='managed');
    const switching=!!(mailbox && !managed && form.mode==='managed');
    const field=(id,label,props={})=><FormControlLabel key={id} id={id} label={label} aria-label={label}
      obj={form} onChange={this.change} disabled={busy} space {...props}/>;
    return <MenuNavbar {...this.props} isAdmin={!!(this.props.user && this.props.user.admin && !this.props.loggedInImpersonate)}>
      <TitlePage title="DMARC reports"/>
      <div className="container deliverability-page" style={{maxWidth:1100}}>
        {this.props.user && this.props.user.admin && !this.props.loggedInImpersonate && <Alert bsStyle="info">These settings belong to your administrator account. To manage a customer's reports, use Login as Customer from Customer Accounts.</Alert>}
        <p>Monitor aggregate authentication reports for this customer's verified domains. Use an EDCOM-managed reporting address or connect your own dedicated mailbox.</p>
        {form.mode==='imap' && <p>Mailboxes are read without deleting messages or marking them read. Use a separate mailbox for each customer: its login can read every message in that inbox.</p>}
        {error && <Alert bsStyle="danger">{error}</Alert>}
        {message && <Alert bsStyle="info">{message}</Alert>}
        {!view && <p>Loading reporting settings…</p>}
        {view && !view.installed && <Alert bsStyle="warning">The operator must install the DMARC reporting migration.</Alert>}
        {view && view.installed && <div>
          {mailbox && <div className="deliverability-finding">
            <h3>Collection status: {view.collector_stale?'stale':state.status || 'Not checked yet'}</h3>
            <p>Last check: {date(state.last_checked_at)} · Last successful collection: {date(state.last_success_at)} · Times shown in Europe/London.</p>
            {view.collector_stale && <Alert bsStyle="warning">Scheduled mailbox checks are overdue. Results may be stale; ask the operator to check the reporting scheduler.</Alert>}
            {state.error_code && <Alert bsStyle="warning">The mailbox check failed ({state.error_code}). Check the connection settings and retry.</Alert>}
            {view.receipt_capacity_reached && <Alert bsStyle="warning">Processing history is full. Ask the operator to archive older processing history. New messages are retained and imports are paused.</Alert>}
            {managed && !!view.managed_review_messages && <Alert bsStyle="warning">{view.managed_review_messages} incoming {view.managed_review_messages===1?'message could':'messages could'} not be fully imported. Ask the operator to review them. Quarantined raw messages are retained for up to seven days. Pending messages are retained until processed.</Alert>}
            {!!view.quota_messages && <Alert bsStyle="warning">Report storage limit reached for {view.quota_messages} {view.quota_messages===1?'message':'messages'}. Those messages remain in the mailbox; ask the operator to review storage and reprocessing.</Alert>}
            {!!view.unresolved_conflicts && <Alert bsStyle="warning">{view.unresolved_conflicts} conflicting report messages need operator review. Existing reports were preserved.</Alert>}
            {state.last_counts && <p>Last check: {state.last_counts.imported} new reports, {state.last_counts.duplicate} duplicates,
              {' '}{state.last_counts.unrecognised} unrecognised messages {managed?'sent to quarantine':'retained in the mailbox'}.</p>}
            <Button disabled={busy || !mailbox.enabled || (!managed && !mailbox.password_configured)} onClick={()=>this.action('collect')}>{managed?'Check for reports now':'Check mailbox now'}</Button>
            {' '}<Button disabled={busy || (!managed && !mailbox.password_configured)} onClick={()=>this.setState({confirmDisconnect:true})}>{managed?'Stop collection':'Disconnect mailbox'}</Button>
            {this.state.confirmDisconnect && <Alert bsStyle="warning">{managed?'Stop collection and deactivate managed reporting addresses? Saved reports will be retained.':'Stop collection and remove the stored password? Saved reports will be retained.'}
              {' '}<Button disabled={busy} onClick={()=>{this.setState({confirmDisconnect:false});this.action('disconnect');}}>{managed?'Stop managed collection':'Disconnect and remove password'}</Button>
              {' '}<Button onClick={()=>this.setState({confirmDisconnect:false})}>Cancel</Button></Alert>}
          </div>}
          <form onSubmit={this.save} className="deliverability-finding">
            <h3>Reporting settings</h3>
            {field('mode','Receive reports using',{componentClass:'select',children:[
              <option key="imap" value="imap">My own IMAP mailbox</option>,
              <option key="managed" value="managed" disabled={!(view.managed && view.managed.available) && !managed}>EDCOM-managed reporting addresses</option>
            ]})}
            {form.mode==='managed' && <p>EDCOM provides a separate reporting address for each verified domain. Add that address to your domain's DMARC report destinations. No mailbox password is needed.</p>}
            {form.mode==='managed' && !(view.managed && view.managed.available) && <Alert bsStyle="warning">Managed reception is currently unavailable. Ask the operator to check the receiving service.</Alert>}
            {switching && <Checkbox id="confirm_switch" checked={form.confirm_switch} onChange={event=>this.setState({form:Object.assign({},form,{confirm_switch:event.target.checked}),dirty:true})}>Replace my IMAP connection and remove its stored password. Keep saved reports.</Checkbox>}
            {form.mode==='imap' && <div>
            {field('label','Connection name')}
            {field('report_address','DMARC reporting email address',{type:'email',required:true})}
            {field('imap_host','Incoming IMAP hostname',{required:true,help:'Use the provider’s incoming-mail server. Certificate-verified TLS on port 993 is required.'})}
            {field('username','Mailbox username',{required:true,autoComplete:'off'})}
            {field('password','Mailbox password',{type:'password',autoComplete:'new-password',
              help:mailbox && mailbox.password_configured?'A password is stored securely. Leave blank to keep it, or enter one to replace it.':'Use the mailbox password or provider app password.'})}
            </div>}
            {field('domainsText','Domains to monitor',{componentClass:'textarea',rows:4,required:true,help:'One domain per line. Domain ownership must be verified before reports are imported.'})}
            <Checkbox checked={form.enabled} disabled={busy} onChange={event=>this.setState({form:Object.assign({},form,{enabled:event.target.checked}),dirty:true})}>Enable scheduled collection</Checkbox>
            <Button type="submit" bsStyle="primary" disabled={busy || (switching && !form.confirm_switch) || (form.mode==='managed' && !(view.managed && view.managed.available))}>{busy?'Working…':form.mode==='managed'?'Save managed reporting settings':'Save mailbox settings'}</Button>
          </form>
          {(view.domains || []).map(item=><div className="deliverability-finding" key={item.domain}>
            <h3>{item.domain}: {item.verified_at?'Ownership verified':'Verification required'}</h3>
            {!item.verified_at && <div>
              <p>Add this TXT record to prove control of the domain, then verify:</p>
              <p><code>{item.verification_record.name}</code><br/><code>{item.verification_record.value}</code></p>
              <Button disabled={busy} onClick={()=>this.action('verify',{domain:item.domain})}>Verify {item.domain}</Button>
            </div>}
            <p>Add <code>{item.report_uri}</code> to the <code>rua</code> destinations in the existing DMARC TXT record.
              Keep one DMARC record and preserve its policy and existing recipients.</p>
            {item.external_authorization && <p>For a reporting mailbox on another domain, publish this external-report authorization if required:
              {' '}<code>{item.external_authorization.name}</code> = <code>{item.external_authorization.value}</code>.</p>}
          </div>)}
          <h3>Recent aggregate reports</h3>
          <p>Up to 100 recent reports. These are receiver-reported authentication results; they do not establish Inbox placement or delivery to individual recipients.</p>
          {!(view.reports || []).length?<Alert bsStyle="info">No reports received yet. Reports are periodic; check the DNS destination and sending activity if none arrive.</Alert>:
            <Table responsive striped><thead><tr><th>Domain</th><th>Reporter</th><th>Period ends</th><th>Reported messages</th><th>DMARC aligned</th><th/></tr></thead><tbody>
              {view.reports.map(report=><tr key={report.report_key}><td>{report.domain}</td><td>{report.reporter}</td><td>{date(report.end*1000)}</td>
                <td>{report.total}</td><td>{report.aligned} ({report.total?(100*report.aligned/report.total).toFixed(1):'0.0'}%)</td>
                <td><Button onClick={()=>this.detail(report.report_key)}>View sources</Button></td></tr>)}
            </tbody></Table>}
          {detail && <div className="deliverability-finding"><h3>Reported sources for {detail.domain}</h3>
            <p>{detail.reporter} · Report {detail.report_id}. Showing up to 200 of {detail.row_count} rows.</p>
            {(detail.warnings||[]).includes('missing_org_name') && <p role="note">The report omitted its organisation name. Its supplied contact address is shown instead.</p>}
            {(detail.warnings||[]).includes('zero_length_period') && <p role="note">The report gives the same start and end time. Its reporting period may be incomplete.</p>}
            <Table responsive striped><thead><tr><th>Source IP</th><th>Messages</th><th>DKIM alignment</th><th>SPF alignment</th><th>Disposition</th></tr></thead><tbody>
              {detail.rows.map((row,i)=><tr key={i}><td>{row.source_ip}</td><td>{row.count}</td><td>{row.dkim}</td><td>{row.spf}</td><td>{row.disposition}</td></tr>)}
            </tbody></Table>
          </div>}
        </div>}
      </div>
    </MenuNavbar>;
  }
}
