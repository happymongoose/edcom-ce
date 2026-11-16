import AlphabeticalSelect from '../components/AlphabeticalSelect';
import React,{Component} from 'react';
import axios from 'axios';
import {Link} from 'react-router-dom';

export const providerValues=node=>node.type==='notify_email'?Object.assign({type:'notify_email'},...['recipient_email','fromname','fromemail','replyto','subject','message','delivery_service','provider_connection_id'].map(key=>({[key]:node[key] || (key==='delivery_service'?'edcom':'')}))):node.type==='send_ntfy'?{
  provider_connection_id:node.provider_connection_id || '',topic:node.topic || '',title:node.title || '',message:node.message || '',priority:node.priority===undefined?3:node.priority,click_url:node.click_url || '',
}:Object.assign({},node.delivery_service===undefined?(node.type==='send_postmark'?{type:'send_postmark',delivery_service:'postmark'}:{}):{type:node.delivery_service==='postmark'?'send_postmark':'send_email',delivery_service:node.delivery_service},node.provider_connection_id===undefined?{}:{provider_connection_id:node.provider_connection_id});
export function providerFieldError(node){
  if(node.type==='notify_email'){
    const valid=value=>typeof value==='string' && value.length<=254 && /^[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$/.test(value) && !value.includes('{{') && !value.includes('..') && !value.startsWith('.') && !value.includes('.@') && value.split('@')[1].includes('.') && value.split('@')[1].split('.').every(x=>x.length>0 && x.length<=63 && !x.startsWith('-') && !x.endsWith('-'));
    if(!valid(node.recipient_email))return 'Enter one fixed recipient email address.';
    if(!valid(node.fromemail))return 'Enter a valid sender email address.';
    if(node.replyto && !valid(node.replyto))return 'Enter a valid Reply-To email address or leave it blank.';
    if(!String(node.subject || '').trim() || node.subject.length>256 || /[\x00-\x1f\x7f]/.test(node.subject))return 'Enter a subject of up to 256 characters, without line breaks.';
    if(!String(node.message || '').trim() || node.message.length>16384 || /[\x00-\x08\x0b-\x1f\x7f]/.test(node.message))return 'Enter a message of up to 16,384 characters.';
    if((node.fromname || '').length>256 || /[\x00-\x1f\x7f]|{{/.test(node.fromname || ''))return 'Use a fixed sender name of up to 256 characters.';
    if(!['edcom','postmark'].includes(node.delivery_service))return 'Select Velocity or Postmark.';
  }
  const provider=node.type==='send_ntfy'?'ntfy':node.delivery_service || (node.type==='send_postmark'?'postmark':'edcom');
  if(!['postmark','ntfy'].includes(provider))return '';
  if(!node.provider_connection_id)return 'Save and select your '+(provider==='ntfy'?'ntfy':'Postmark')+' connection in Settings first.';
  if(provider==='ntfy'){
    if(!String(node.title || '').trim() || (node.title || '').length>256)return 'Enter a notification title of up to 256 characters.';
    if(!String(node.message || '').trim() || (node.message || '').length>4096)return 'Enter a notification message of up to 4,096 characters.';
    if(node.topic && !/^[A-Za-z0-9_-]{1,64}$/.test(node.topic))return 'Topics use letters, numbers, underscores and hyphens (up to 64 characters).';
    if(!Number.isInteger(node.priority===undefined?3:node.priority) || node.priority<1 || node.priority>5)return 'Choose a priority from 1 to 5.';
    if(node.click_url && (!/^https:\/\/[^\s/@]+(?:\/|$)/.test(node.click_url) || node.click_url.includes('{{')))return 'Use a fixed HTTPS link without credentials.';
  }
  return '';
}

export default class AutomationProviderFields extends Component {
  state={connection:null,error:'',loading:false};
  componentDidMount(){this.alive=true;this.generation=0;if(this.provider()!=='edcom')this.load();}
  componentWillReceiveProps(next){if(this.provider(next)!==this.provider() || next.scopeKey!==this.props.scopeKey){this.generation+=1;this.setState({connection:null,error:'',loading:false});}}
  componentDidUpdate(previous){if(this.provider(previous)!==this.provider() || previous.scopeKey!==this.props.scopeKey)if(this.provider()!=='edcom')this.load();}
  componentWillUnmount(){this.alive=false;this.generation+=1;}
  provider=(props=this.props)=>props.node.type==='send_ntfy'?'ntfy':props.node.delivery_service || (props.node.type==='send_postmark'?'postmark':'edcom');
  load=async()=>{
    const generation=++this.generation,provider=this.provider();this.setState({loading:true,error:''});
    try{
      const {data}=await axios.get('/api/customer-connections');
      if(!this.alive || generation!==this.generation)return;
      const connection=(data.connections || []).find(c=>c.provider===provider);
      this.setState({connection,loading:false});
      if(connection && connection.configured && !this.props.node.provider_connection_id)this.props.onChange({provider_connection_id:connection.id});
    }catch(error){if(this.alive && generation===this.generation)this.setState({loading:false,error:'Unable to load saved connections. Check Settings and reopen this step.'});}
  }
  render(){const {node,onChange}=this.props,{connection,error,loading}=this.state,ntfy=node.type==='send_ntfy',notification=node.type==='notify_email';
    const prefix='provider-'+node.id;
    return <div className="automation-provider-fields">
      {notification && <div>
        <p>Send a plain-text notification to a team member when the enrolled contact reaches this step.</p>
        {[['recipient_email','Recipient email address',254,'email'],['fromname','Sender name (optional)',256,'text'],['fromemail','Sender email address',254,'email'],['replyto','Reply-To email address (optional)',254,'email'],['subject','Subject',256,'text']].map(([field,label,limit,type])=><div className="form-group" key={field}><label htmlFor={prefix+'-'+field}>{label}</label><input className="form-control" id={prefix+'-'+field} type={type} maxLength={limit} value={node[field] || ''} onChange={e=>onChange({[field]:e.target.value})}/></div>)}
        <div className="form-group"><label htmlFor={prefix+'-message'}>Message</label><textarea className="form-control" id={prefix+'-message'} rows={6} maxLength={16384} value={node.message || ''} onChange={e=>onChange({message:e.target.value})}/><p className="help-block">Use contact fields such as {'{{Email}}'} and {'{{First Name}}'} in the subject and message. The recipient and sender are fixed addresses. A blank Reply-To uses the sender address.</p></div>
        <p className="help-block">This sends to the address above, not the enrolled contact. It does not track opens, clicks or replies, or add the recipient to your contact list. Publishing does not send a notification.</p>
      </div>}

      {!ntfy && <div className="form-group"><label htmlFor={prefix+'-service'}>Delivery service</label><AlphabeticalSelect className="form-control" id={prefix+'-service'} value={node.delivery_service || (node.type==='send_postmark'?'postmark':'edcom')} onChange={e=>onChange({delivery_service:e.target.value,provider_connection_id:''})}><option value="edcom">{notification?'Velocity (EDCOM route)':'EDCOM'}</option><option value="postmark">Postmark</option></AlphabeticalSelect></div>}
      {this.provider()!=='edcom' && <div>
        {loading && <p role="status">Loading saved connection…</p>}
        {error && <p role="alert" className="text-danger">{error}</p>}
        {connection && connection.configured?<div className="form-group"><label htmlFor={prefix+'-connection'}>Customer connection</label><AlphabeticalSelect className="form-control" id={prefix+'-connection'} value={node.provider_connection_id || ''} onChange={e=>onChange({provider_connection_id:e.target.value})}><option value="">Select saved connection</option><option value={connection.id}>{ntfy?connection.config.server_url:'Postmark · '+connection.config.stream_id}</option></AlphabeticalSelect></div>:!loading && <p className="help-block">No saved {ntfy?'ntfy':'Postmark'} connection. <Link to="/settings/connections">Open Connections settings</Link>.</p>}
        <p className="help-block">Uses this customer's saved credentials. A server, username, stream or authentication-method change requires reviewing and republishing the workflow. Secret-only rotation takes effect on the next send.</p>
        {!ntfy && <p className="help-block">{notification?'Postmark must approve the sender address. Provider acceptance does not confirm delivery to the team member.':"Postmark must approve this email's sending address. Consent and suppression still apply. Provider acceptance is recorded separately from delivery; optional delivery/bounce feedback setup is available in Connections settings."}</p>}
      </div>}
      {ntfy && <div>
        <div className="form-group"><label htmlFor={prefix+'-topic'}>Topic (optional override)</label><input className="form-control" id={prefix+'-topic'} maxLength={64} value={node.topic || ''} onChange={e=>onChange({topic:e.target.value})}/><p className="help-block">{connection && connection.config.default_topic?'Saved default: '+connection.config.default_topic+'. ':''}A blank topic uses the saved default when this workflow is published.</p></div>
        <div className="form-group"><label htmlFor={prefix+'-title'}>Notification title</label><input className="form-control" id={prefix+'-title'} maxLength={256} value={node.title || ''} onChange={e=>onChange({title:e.target.value})}/></div>
        <div className="form-group"><label htmlFor={prefix+'-message'}>Notification message</label><textarea className="form-control" id={prefix+'-message'} rows={5} maxLength={4096} value={node.message || ''} onChange={e=>onChange({message:e.target.value})}/></div>
        <p className="help-block">Plain text only. Contact fields such as {'{{Email}}'} and {'{{First Name}}'} are substituted for the enrolled contact. Information in this message is sent to the chosen ntfy server and topic subscribers.</p>
        <div className="form-group"><label htmlFor={prefix+'-priority'}>Priority</label><select className="form-control" id={prefix+'-priority'} value={node.priority===undefined?3:node.priority} onChange={e=>onChange({priority:Number(e.target.value)})}>{[[1,'Minimum'],[2,'Low'],[3,'Default'],[4,'High'],[5,'Maximum']].map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></div>
        <div className="form-group"><label htmlFor={prefix+'-click'}>Open URL (optional)</label><input type="url" className="form-control" id={prefix+'-click'} value={node.click_url || ''} maxLength={2048} onChange={e=>onChange({click_url:e.target.value})}/><p className="help-block">A fixed HTTPS link opened when a subscriber taps the notification.</p></div>
        <p className="help-block">Publishing does not send a notification. It is sent when an eligible contact reaches this step. ntfy acceptance does not confirm that a device displayed or read it.</p>
      </div>}
    </div>;
  }
}
