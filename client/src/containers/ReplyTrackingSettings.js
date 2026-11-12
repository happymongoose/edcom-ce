import React, {Component} from 'react';
import axios from 'axios';
import {Button, Alert} from 'react-bootstrap';
export default class ReplyTrackingSettings extends Component {
  state={view:null, busy:false, error:''};
  componentDidMount(){this.alive=true;this.load();}
  componentWillUnmount(){this.alive=false;}
  load=async()=>{
    try{const {data}=await axios.get('/api/customer-connections/replies',{headers:this.props.requestHeaders});if(this.alive)this.setState({view:data});}
    catch(error){if(this.alive)this.setState({error:'Reply tracking status could not be loaded.'});}
  }
  connect=async()=>{
    if(this.state.busy || !this.state.view)return;
    this.setState({busy:true,error:''});
    try{const {data}=await axios.post('/api/customer-connections/replies',{revision:this.state.view.revision,enabled:!this.state.view.enabled},
      {headers:{...this.props.requestHeaders,'X-Customer-Connection-Action':'1'}});if(this.alive)this.setState({view:data});}
    catch(error){const data=error.response && error.response.data;if(this.alive)this.setState({error:(data && (data.description || data.title)) || 'Reply tracking could not be updated.'});}
    finally{if(this.alive)this.setState({busy:false});}
  }
  render(){const {view,busy,error}=this.state;const counts=(view && view.forwarding) || {};
    const attention=(counts.failed || 0)+(counts.uncertain || 0)+(counts.sending || 0);
    return <section className="ed-surface" aria-labelledby="reply-tracking-title" style={{marginBottom:24,maxWidth:760}}>
      <h2 id="reply-tracking-title">Reply tracking</h2>
      <p>Track replies to Velocity emails and keep receiving human replies in your normal mailbox. Automatic replies are ignored; reply wording is not interpreted. Postmark emails are not tracked.</p>
      <p>EDCOM manages the reply inbox. You do not need to provide mailbox credentials.</p>
      {error && <Alert bsStyle="danger" role="alert">{error}</Alert>}
      {view && <p role="status">{!view.available?'The EDCOM operator is setting up the central reply inbox.':view.enabled?'Enabled. Track an email, use a reply condition, or enable stop-on-reply in an automation.':'Reply tracking is disabled for this account.'}</p>}
      {view && view.state && view.state.status==='error' && <Alert bsStyle="warning">The reply inbox needs an operator check. Messages remain in the inbox; tracking may be delayed.</Alert>}
      {!!attention && <Alert bsStyle="warning">{attention} replies need a mailbox forwarding check. Replies remain in the central inbox; uncertain submissions are held to prevent duplicate messages. Ask the operator to reconcile them.</Alert>}
      <Button disabled={busy || !view || (!view.available && !view.enabled)} onClick={this.connect}>{busy?'Saving…':view && view.enabled?'Disable reply tracking':'Enable reply tracking'}</Button>
      {view && view.state && view.state.checked_at && <p className="help-block">Last inbox check: {new Date(view.state.checked_at).toLocaleString()}</p>}
      <p className="help-block">Tracked emails use a unique Reply-To address. Human replies are forwarded to the original Reply-To mailbox, or sender address if none was set. Reply to the forwarded message to contact the person directly. Disabling tracking does not prevent forwarding replies to earlier tracked emails.</p>
    </section>;
  }
}
