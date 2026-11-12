import React, {Component} from 'react';
import axios from 'axios';
import {Button, Alert} from 'react-bootstrap';
export default class ReplyTrackingSettings extends Component {
  state={view:null, busy:false, error:''};
  componentDidMount(){this.alive=true; this.load();}
  componentWillUnmount(){this.alive=false;}
  load=async()=>{
    try {const {data}=await axios.get('/api/customer-connections/postmark/replies',{headers:this.props.requestHeaders});if(this.alive)this.setState({view:data});}
    catch(error){if(this.alive)this.setState({error:'Reply tracking status could not be loaded.'});}
  }
  connect=async()=>{
    if(this.state.busy)return;
    this.setState({busy:true,error:''});
    try {const {data}=await axios.post('/api/customer-connections/postmark/replies',{revision:this.props.connection.revision},
      {headers:{...this.props.requestHeaders,'X-Customer-Connection-Action':'1'}});if(this.alive)this.setState({view:data});}
    catch(error){const data=error.response && error.response.data;if(this.alive)this.setState({error:(data && (data.description || data.title)) || 'Reply tracking could not be connected.'});}
    finally{if(this.alive)this.setState({busy:false});}
  }
  render(){const {view,busy,error}=this.state;const connection=this.props.connection;
    const counts=(view && view.forwarding) || {};const attention=(counts.failed || 0)+(counts.uncertain || 0)+(counts.sending || 0);
    return <section className="ed-surface" aria-labelledby="reply-tracking-title" style={{marginBottom:24,maxWidth:760}}>
      <h2 id="reply-tracking-title">Reply tracking</h2>
      <p>Track whether someone replied and keep receiving their messages in your normal mailbox. Reply wording is not interpreted.</p>
      <p>Connect using a Postmark Server API token saved as both SMTP username and password. This configures the server’s inbound webhook and preserves any existing integration by refusing to replace it.</p>
      {error && <Alert bsStyle="danger" role="alert">{error}</Alert>}
      {view && <p role="status">{view.configured ? 'Connected. Enable reply tracking on an email, use a reply condition, or enable stop-on-reply in an automation.' : 'Not connected.'}</p>}
      {!!attention && <Alert bsStyle="warning">{attention} replies need a mailbox forwarding check. Replies are saved; uncertain submissions are held to prevent duplicate messages. Ask the operator to reconcile them with Postmark.</Alert>}
      <Button disabled={busy || !connection || !connection.configured} onClick={this.connect}>{busy?'Connecting…':view && view.configured?'Check reply connection':'Connect reply tracking'}</Button>
      <p className="help-block">Tracked emails use a message-specific Reply-To address. Replies are forwarded to the email’s original Reply-To mailbox, or sender address if none was set. Saving an email draft does not change a published automation.</p>
    </section>;
  }
}
