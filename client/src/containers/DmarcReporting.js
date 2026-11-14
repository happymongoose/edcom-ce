import React, {Component} from 'react';
import axios from 'axios';
import {Alert, Button, Table, Checkbox} from 'react-bootstrap';
import MenuNavbar from '../components/MenuNavbar';
import TitlePage from '../components/TitlePage';
import {FormControlLabel} from '../components/FormControls';
import './Deliverability.css';
import DmarcInsights from '../components/DmarcInsights';

const blank=()=>({mode:'imap',confirm_switch:false,label:'',report_address:'',imap_host:'',imap_port:993,username:'',password:'',domainsText:'',enabled:true,collection_interval_minutes:120});
const date=value=>value?new Date(value).toLocaleString('en-GB',{timeZone:'Europe/London'}):'Not recorded';
const errorText=error=>(error.response && error.response.data && (error.response.data.title || error.response.data.description)) || 'The request failed. Please retry.';
const initial=()=>({view:null,form:blank(),busy:false,error:'',message:'',dirty:false,detail:null,confirmDisconnect:false,confirmComplete:false,confirmCancelHandover:false});
export default class DmarcReporting extends Component {
  state=initial();
  componentDidMount(){this.alive=true;this.generation=0;this.load(true);this.timer=setInterval(()=>{if(document.visibilityState!=='hidden')this.load();},15000);}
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
  change=event=>this.setState({form:Object.assign({},this.state.form,{[event.target.id]:event.target.id==='collection_interval_minutes'?Number(event.target.value):event.target.value}),dirty:true});
  save=async event=>{
    event.preventDefault();if(this.posting)return;
    this.posting=true;this.loading=false;const generation=++this.generation;
    this.setState({busy:true,error:'',message:''});
    const form=this.state.form;
    const domains=form.domainsText.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
    const payload=form.mode==='managed'?{domains,enabled:form.enabled,confirm_switch:false,...(this.state.view && this.state.view.mailbox && this.state.view.mailbox.mode!=='managed'?{prepare_only:true}:{})}:{label:form.label,report_address:form.report_address,imap_host:form.imap_host,imap_port:993,
      username:form.username,password:form.password,enabled:form.enabled,collection_interval_minutes:form.collection_interval_minutes,
      domains};
    try{
      const {data}=await axios.put(form.mode==='managed'?'/api/dmarc-reporting/managed':'/api/dmarc-reporting',payload,{headers:this.headers()});
      if(this.alive && generation===this.generation)this.setState({view:data,form:this.formFor(data),dirty:false,
        message:form.mode==='managed' && data.mailbox && data.mailbox.handover?'New reporting addresses are ready. Your old inbox will keep being checked during the changeover.':'Reporting settings saved. Verify any new domains before reports can be imported.'});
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
        action==='verify'?'Domain ownership verified.':action==='cancel-handover'?'Changeover cancelled. Your old inbox connection is unchanged.':action==='complete-handover'?'Changeover completed. EDCOM now receives reports directly and the old inbox password has been removed.':this.state.view && this.state.view.mailbox && this.state.view.mailbox.mode==='managed'?'Collection stopped and managed reporting addresses deactivated. Saved reports are retained.':'Collection stopped and the stored password removed. Saved reports are retained.'});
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
    const collecting=!!(mailbox && mailbox.enabled && (managed || mailbox.password_configured));
    const overdue=collecting && view.collector_stale;
    const overlap=!!(mailbox && mailbox.handover && mailbox.handover.enabled);
    const statusLabel=value=>({connected:'Last check succeeded',catching_up:'Processing waiting reports',queued:'Waiting for the next check',paused:'Checks are paused',disconnected:'Inbox disconnected',domain_verification_required:'Prove domain ownership to start',warning:'Some reports need review',error:'The last check failed'}[value] || 'Not checked yet');
    const field=(id,label,props={})=><FormControlLabel key={id} id={id} label={label} aria-label={label}
      obj={form} onChange={this.change} disabled={busy} space {...props}/>;
    return <MenuNavbar {...this.props} isAdmin={!!(this.props.user && this.props.user.admin && !this.props.loggedInImpersonate)}>
      <TitlePage title="DMARC reports"/>
      <div className="container deliverability-page" style={{width:'100%',maxWidth:1100}}>
        {this.props.user && this.props.user.admin && !this.props.loggedInImpersonate && <Alert bsStyle="info">These settings belong to your administrator account. To manage a customer's reports, use Login as Customer from Customer Accounts.</Alert>}
        <p>Email providers send summaries showing whether mail using your domains passed their identity checks. Receive these reports directly in EDCOM, or connect a dedicated inbox.</p>
        {form.mode==='imap' && <p>Mailboxes are read without deleting messages or marking them read. Use a separate mailbox for each customer: its login can read every message in that inbox.</p>}
        {error && <Alert bsStyle="danger">{error}</Alert>}
        {message && <Alert bsStyle="info">{message}</Alert>}
        {!view && <p>Loading reporting settings…</p>}
        {view && !view.installed && <Alert bsStyle="warning">The operator must install the DMARC reporting migration.</Alert>}
        {view && view.installed && <div>
          <DmarcInsights summary={view.insights} collectorStale={view.collector_stale} lookupHeaders={this.headers()}/>
          {mailbox && <div className="deliverability-finding">
            <h3>{overdue?'Report checks are overdue':managed && !mailbox.enabled?'Report collection stopped':!managed && !mailbox.enabled && mailbox.password_configured?'Checks are paused':statusLabel(state.status)}</h3>
            <p>Last check: {date(state.last_checked_at)} · Last completed check: {date(state.last_success_at)} · Last new report: {date(state.last_new_report_at)} · Next check due: {collecting?date(mailbox.next_due_at):'Not scheduled'} · Times shown in Europe/London.</p>
            {overdue && <Alert bsStyle="warning">Scheduled mailbox checks are overdue. Results may be stale; ask the operator to check the reporting scheduler.</Alert>}
            {managed && !mailbox.enabled && <p>These reporting addresses are stopped and will not accept messages until scheduled collection is enabled again.</p>}
            {state.error_code && <Alert bsStyle="warning">{managed?'The last report check failed. Ask the operator to check the receiving service.':'The last inbox check failed. Check its connection settings and try again.'}  <details><summary title="Expand or collapse this section">Technical details</summary><code>{state.error_code}</code></details></Alert>}
            {view.receipt_capacity_reached && <Alert bsStyle="warning">Processing history is full. Ask the operator to archive older processing history. New messages are retained and imports are paused.</Alert>}
            {(managed || overlap) && !!view.managed_review_messages && <Alert bsStyle="warning">{view.managed_review_messages} incoming {view.managed_review_messages===1?'message could':'messages could'} not be fully imported. Ask the operator to review them. Messages held for review are kept for up to seven days. Pending messages are retained until processed.</Alert>}
            {!!view.quota_messages && <Alert bsStyle="warning">Report storage limit reached for {view.quota_messages} {view.quota_messages===1?'message':'messages'}. Those messages remain in the mailbox; ask the operator to review storage and reprocessing.</Alert>}
            {!!view.unresolved_conflicts && <Alert bsStyle="warning">{view.unresolved_conflicts} conflicting report messages need operator review. Existing reports were preserved.</Alert>}
            {state.last_counts && <p>Last check: {state.last_counts.imported} new {state.last_counts.imported===1?'report':'reports'}, {state.last_counts.duplicate} {state.last_counts.duplicate===1?'duplicate':'duplicates'},
              {' '}{state.last_counts.outside_scope || 0} {state.last_counts.outside_scope===1?'report':'reports'} for other domains, and {state.last_counts.unrecognised} {state.last_counts.unrecognised===1?'message that was':'messages that were'} not recognised as reports {managed?'held for review':'left in the inbox'}.</p>}
            <Button disabled={busy || !mailbox.enabled || (!managed && !mailbox.password_configured)} onClick={()=>this.action('collect')}>{managed?'Check for reports now':'Check mailbox now'}</Button>
            {' '}<Button disabled={busy || (managed?!mailbox.enabled:!mailbox.password_configured)} onClick={()=>this.setState({confirmDisconnect:true})}>{managed?'Stop collection':'Disconnect mailbox'}</Button>
            {this.state.confirmDisconnect && <Alert bsStyle="warning">{managed?'Stop collection and deactivate managed reporting addresses? Saved reports will be retained.':'Stop collection and remove the stored password? Saved reports will be retained.'}
              {' '}<Button disabled={busy} onClick={()=>{this.setState({confirmDisconnect:false});this.action('disconnect');}}>{managed?'Stop managed collection':'Disconnect and remove password'}</Button>
              {' '}<Button onClick={()=>this.setState({confirmDisconnect:false})}>Cancel</Button></Alert>}
          </div>}
          {overlap && <div className="deliverability-finding">
            <h3>Changing to EDCOM reporting addresses</h3>
            <p>Your old inbox is still connected. Add each new address below to the existing domain record, keeping the old address and current policy during the changeover.</p>
            <p>New-address checks: {statusLabel((mailbox.managed_state || {}).status)}. Reports received through both routes are counted once. Received reports are normally processed every 15 minutes.</p>
            <p>Once DNS points to each new address and a matching report has arrived there, you can stop checking the old inbox. EDCOM checks both conditions before removing its saved password.</p>
            <Button disabled={busy} onClick={()=>this.setState({confirmComplete:true})}>Finish changeover</Button>
            {' '}<Button disabled={busy} onClick={()=>this.setState({confirmCancelHandover:true})}>Keep using my old inbox</Button>
            {this.state.confirmComplete && <Alert bsStyle="warning">Finish the changeover and remove the old inbox password? Saved reports remain available.
              {' '}<Button disabled={busy} onClick={()=>{this.setState({confirmComplete:false});this.action('complete-handover',{confirm_stop_imap:true});}}>Verify and finish changeover</Button>
              {' '}<Button onClick={()=>this.setState({confirmComplete:false})}>Cancel</Button></Alert>}
            {this.state.confirmCancelHandover && <Alert bsStyle="warning">Keep the old inbox and stop the new addresses accepting reports? Remove the new destinations from DNS if you already added them.
              {' '}<Button disabled={busy} onClick={()=>{this.setState({confirmCancelHandover:false});this.action('cancel-handover');}}>Cancel changeover and keep inbox</Button>
              {' '}<Button onClick={()=>this.setState({confirmCancelHandover:false})}>Back</Button></Alert>}
          </div>}
          <form onSubmit={this.save} className="deliverability-finding">
            <h3>Reporting settings</h3>
            {field('mode','Receive reports using',{componentClass:'select',children:[
              <option key="imap" value="imap">My own IMAP mailbox</option>,
              <option key="managed" value="managed" disabled={!(view.managed && view.managed.available) && !managed}>EDCOM-managed reporting addresses</option>
            ]})}
            {form.mode==='managed' && <p>EDCOM provides a separate reporting address for each verified domain. Add that address to your domain's DMARC report destinations. No mailbox password is needed.</p>}
            {form.mode==='managed' && !(view.managed && view.managed.available) && <Alert bsStyle="warning">Managed reception is currently unavailable. Ask the operator to check the receiving service.</Alert>}
            {switching && <Alert bsStyle="info">Saving prepares the new addresses while keeping your old inbox connected. You can finish the changeover after DNS and report receipt have been checked.</Alert>}
            {form.mode==='imap' && <div>
            {field('label','Connection name')}
            {field('collection_interval_minutes','Check this inbox every',{componentClass:'select',children:[60,120,240,360].map(minutes=><option key={minutes} value={minutes}>{minutes/60} {minutes===60?'hour':'hours'}</option>),help:'Two hours is usually enough for these periodic reports. Check now requests an earlier check without changing this schedule.'})}
            {field('report_address','DMARC reporting email address',{type:'email',required:true})}
            {field('imap_host','Incoming IMAP hostname',{required:true,help:'Use the provider’s incoming-mail server. Certificate-verified TLS on port 993 is required.'})}
            {field('username','Mailbox username',{required:true,autoComplete:'off'})}
            {field('password','Mailbox password',{type:'password',autoComplete:'new-password',
              help:mailbox && mailbox.password_configured?'A password is stored securely. Leave blank to keep it, or enter one to replace it.':'Use the mailbox password or provider app password.'})}
            </div>}
            {field('domainsText','Domains to monitor',{componentClass:'textarea',rows:4,required:true,help:'One domain per line. Domain ownership must be verified before reports are imported.'})}
            <Checkbox checked={form.enabled} disabled={busy} onChange={event=>this.setState({form:Object.assign({},form,{enabled:event.target.checked}),dirty:true})}>Enable scheduled collection</Checkbox>
            <Button type="submit" bsStyle="primary" disabled={busy || (form.mode==='managed' && !(view.managed && view.managed.available))}>{busy?'Working…':switching?'Prepare new reporting addresses':form.mode==='managed'?'Save reporting settings':'Save inbox settings'}</Button>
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
            {item.managed_report_uri && <p>New address for the changeover: <code>{item.managed_report_uri}</code>. Add this alongside the existing report destinations; keep a single DMARC record.</p>}
            {item.external_authorization && <p>For a reporting mailbox on another domain, publish this external-report authorization if required:
              {' '}<code>{item.external_authorization.name}</code> = <code>{item.external_authorization.value}</code>.</p>}
          </div>)}
          <h3>Recent aggregate reports</h3>
          <p>Up to 100 recent reports. These are receiver-reported authentication results; they do not establish Inbox placement or delivery to individual recipients.</p>
          {!(view.reports || []).length?<Alert bsStyle="info">No reports received yet. Reports are periodic; check the DNS destination and sending activity if none arrive.</Alert>:
            <Table responsive striped><thead><tr><th>Domain</th><th>Reporter</th><th>Period ends</th><th>Reported messages</th><th>Passed identity checks</th><th/></tr></thead><tbody>
              {view.reports.map(report=><tr key={report.report_key}><td>{report.domain}</td><td>{report.reporter}</td><td>{date(report.end*1000)}</td>
                <td>{report.total}</td><td>{report.aligned} ({report.total?(100*report.aligned/report.total).toFixed(1):'0.0'}%)</td>
                <td><Button onClick={()=>this.detail(report.report_key)}>View sources</Button></td></tr>)}
            </tbody></Table>}
          {detail && <div className="deliverability-finding"><h3>Reported sources for {detail.domain}</h3>
            <p>{detail.reporter} · Report {detail.report_id}. Showing up to 200 of {detail.row_count} rows.</p>
            {(detail.warnings||[]).includes('missing_org_name') && <p role="note">The report omitted its organisation name. Its supplied contact address is shown instead.</p>}
            {(detail.warnings||[]).includes('zero_length_period') && <p role="note">The report gives the same start and end time. Its reporting period may be incomplete.</p>}
            <Table responsive striped><thead><tr><th>Source IP</th><th>Messages</th><th>Email signature (DKIM)</th><th>Sending permission (SPF)</th><th>Provider action</th></tr></thead><tbody>
              {detail.rows.map((row,i)=><tr key={i}><td>{row.source_ip}</td><td>{row.count}</td><td>{row.dkim}</td><td>{row.spf}</td><td>{row.disposition}</td></tr>)}
            </tbody></Table>
          </div>}
        </div>}
      </div>
    </MenuNavbar>;
  }
}
