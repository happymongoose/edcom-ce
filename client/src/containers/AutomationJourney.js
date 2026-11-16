import React, {Component} from 'react';
import {Link} from 'react-router-dom';
import {Button, Table} from 'react-bootstrap';
import axios from 'axios';
import shortid from 'shortid';
import moment from 'moment';
import MenuNavbar from '../components/MenuNavbar';
import TitlePage from '../components/TitlePage';
import {EDFormBox} from '../components/EDDOM';
import AutomationWorkflowEditor from './AutomationWorkflowEditor';
import {automationImpersonatedHref} from './Automation';
import './AutomationJourney.css';
const message = error => (error.response && error.response.data && (error.response.data.description || error.response.data.title)) || 'Unable to load this journey. Try again.';
const statusLabel=value=>({ready:'Ready',waiting:'Waiting',paused_ready:'Paused',paused_waiting:'Paused during wait',running:'Running',held:'Held for review',completed:'Completed',exited:'Exited',cancelled:'Cancelled',failed:'Failed'}[value] || value);
const deliveryLabel=item=>item.delivery_confirmed?'Provider reported delivery':item.provider_delivery_status?'Provider: '+String(item.provider_delivery_status).replace(/_/g,' '):item.email_delivery_status==='accepted' || item.provider_attempt_state==='accepted'?'Accepted by sender; delivery confirmation is separate':item.email_delivery_status?'Send: '+item.email_delivery_status.replace(/_/g,' '):'';
export default class AutomationJourney extends Component {
  state={data:null,history:[],loading:true,busy:false,error:''};
  mounted=false;
  componentDidMount(){this.mounted=true;this.load();}
  componentWillUnmount(){this.mounted=false;this.request=(this.request || 0)+1;}
  componentDidUpdate(previous){if(previous.match.params.id!==this.props.match.params.id || previous.match.params.enrolmentId!==this.props.match.params.enrolmentId)this.load();}
  url=()=>'/api/automations/'+encodeURIComponent(this.props.match.params.id)+'/enrolments/'+encodeURIComponent(this.props.match.params.enrolmentId)+'/journey';
  href=path=>automationImpersonatedHref(path,this.props.loggedInImpersonate);
  load=async(page=1)=>{
    const request=this.request=(this.request || 0)+1;this.setState({loading:true,error:''});
    try {const data=(await axios.get(this.url()+'?page='+page)).data;
      if(this.mounted && request===this.request)this.setState({data,history:page===1 ? data.history : this.state.history.concat(data.history),loading:false});
    }catch(error){if(this.mounted && request===this.request)this.setState({loading:false,error:message(error)});}
  };
  control=async action=>{
    if(this.state.busy || !this.state.data)return;
    this.setState({busy:true,error:''});
    try {await axios.post(this.url()+'/control',{action,expected:this.state.data.expected,request_id:'journey-'+shortid.generate()+'-'+Date.now()});await this.load();}
    catch(error){const reason=message(error);await this.load();if(this.mounted)this.setState({error:reason});}
    finally {if(this.mounted)this.setState({busy:false});}
  };
  render(){
    const {data,busy,loading,error,history}=this.state;
    const e=data && data.enrolment;const auto=data && data.automation;
    const node=auto && auto.nodes.find(n=>n.id===e.current_node_id);
    const resumable=e && e.debug_hold && ['paused_ready','paused_waiting'].includes(e.status);
    const wait=node && ['wait_duration','wait_calendar'].includes(node.type);
    const label=wait ? (['waiting','paused_waiting'].includes(e.status)?'Finish wait and advance':'Start wait and pause') : 'Run this step and pause';
    return <MenuNavbar {...this.props}><div className="automation-journey">
      <TitlePage title="Contact journey viewer" />
      {error && <EDFormBox><p role="alert" className="text-danger">{error}</p><Button disabled={loading || busy} onClick={()=>this.load()}>Refresh journey</Button></EDFormBox>}
      {!data && loading && <p role="status">Loading contact journey…</p>}
      {data && <div>
        <EDFormBox><div className="ed-button-row"><Link className="btn btn-default" to={this.href('/contacts/editcontact?id='+encodeURIComponent(e.contact_email))}>Back to contact</Link>{' '}<Button disabled={loading || busy} onClick={()=>this.load()}>Refresh</Button>{' '}<Button onClick={()=>this.graph && this.graph.jumpToPreviewStep(e.current_node_id)}>Find current step</Button></div>
          <h3>{auto.name}</h3><p><strong>{e.contact_email}</strong> · {statusLabel(e.status)} · Published revision {auto.published_revision}</p>
          <p>Enrolment: {e.id}</p><p>Current step: <strong>{node ? node.label : e.current_node_id || 'Complete'}</strong></p>
          {e.wake_at && <p>Due: {moment(e.wake_at).format('lll')}</p>}
          {e.status==='paused_waiting' && e.wait && Number.isFinite(e.wait.remaining_seconds) && <p>Paused wait: about {Math.ceil(e.wait.remaining_seconds/60)} minutes remaining.</p>}
          {e.last_error && <p role="status">{e.last_error.title || 'Held for review'}</p>}
          <p>The workflow is read-only. Advancing runs one supported step for this contact, then pauses their journey. A send step sends its email. Finishing a wait skips its remaining delay. An unsubscribe step ends marketing across this account for this contact.</p>
          <div className="ed-button-row">{data.advance_allowed ? <Button bsStyle="primary" disabled={busy || loading} onClick={()=>this.control('advance')}>{busy?'Updating…':label}</Button> : <p className="help-block">{data.advance_reason}</p>}
          {resumable && <Button disabled={busy || loading || auto.status!=='published' || auto.archived} onClick={()=>this.control('resume')}>Resume journey</Button>}</div>
          {resumable && <p className="help-block">Resuming returns this contact to normal processing and may send the next email when due.</p>}
        </EDFormBox>
        <AutomationWorkflowEditor key={auto.id+':'+auto.published_revision} ref={value=>{this.graph=value;}} readOnly workspacePreview nodes={auto.nodes} currentNodeId={e.current_node_id} journeyVisits={data.visits} emails={data.emails || []} lists={[]} automations={[]} />
        <EDFormBox><h3>Actual journey history</h3><p>Each recorded run has its own row, including wait starts, completions and retries. Earlier revisions use their recorded labels; the graph shows the current published revision.</p>
          {!history.length ? <p>No recorded steps yet.</p> : <Table responsive><thead><tr><th>Time</th><th>Step</th><th>Outcome</th><th>Revision</th><th>Inspection</th></tr></thead><tbody>{history.map(item=><tr key={item.id}>
            <td>{item.created ? moment(item.created).format('lll'):''}</td><td>{item.node_label || item.node_id}<br/><small>{item.node_type.replace(/_/g,' ')}</small></td>
            <td>{statusLabel(item.status)} · {(item.action || '').replace(/_/g,' ')}{item.operator_uid && <span> · Manual action</span>}{item.skipped && <span> · Wait skipped</span>}{item.result !== undefined && <span> · {String(item.result)}</span>}{item.branch && <span> · Branch: {item.branch}</span>}{deliveryLabel(item) && <p>{deliveryLabel(item)}</p>}{item.automation_email_name && <p>{item.automation_email_name}{item.subject && <span> · {item.subject}</span>}</p>}{item.node_type==='notify_email' && item.recipient_email && <p>Notification to {item.recipient_email}{item.subject && <span> · {item.subject}</span>}</p>}{item.throttled && <p>Send deferred by the email limit.</p>}{item.suppressed && <p>Suppressed: {item.suppression_reason || 'contact is not eligible'}</p>}{(item.next_node_id || item.target_node_id) && <span> → {item.next_node_id || item.target_node_id}</span>}</td><td>{item.published_revision}</td>
            <td>{auto.nodes.some(n=>n.id===item.node_id) ? <Button bsSize="small" onClick={()=>this.graph && this.graph.jumpToPreviewStep(item.node_id)}>Locate step</Button> : 'Historical node unavailable in current revision'}</td>
          </tr>)}</tbody></Table>}
          {data.has_more && <Button disabled={loading || busy} onClick={()=>this.load(data.page+1)}>{loading?'Loading…':'Load more history'}</Button>}
          {data.handoffs.length>0 && <div><h4>Hand-offs from this enrolment</h4>{data.handoffs.map(child=><p key={child.enrolment_id}><Link to={this.href('/automations/'+child.automation_id+'/journey/'+child.enrolment_id)}>View destination journey</Link> · {statusLabel(child.status)}</p>)}{data.more_handoffs && <p>Additional hand-offs exist; inspect the automation activity for the remaining records.</p>}</div>}
        </EDFormBox>
      </div>}
    </div></MenuNavbar>;
  }
}
