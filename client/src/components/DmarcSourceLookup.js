import React, {Component} from 'react';
import axios from 'axios';
import {Button} from 'react-bootstrap';
const identity=props=>[props.ip,...['X-Auth-UID','X-Auth-Cookie','X-Auth-Impersonate'].map(k=>(props.headers||{})[k])].join('|');
export default class DmarcSourceLookup extends Component {
  state={busy:false,result:null,error:''};
  componentDidMount(){this.alive=true;this.generation=0;}
  componentWillReceiveProps(next){if(identity(next)!==identity(this.props)){this.generation+=1;this.pending=false;this.setState({busy:false,result:null,error:''});}}
  componentWillUnmount(){this.alive=false;this.generation+=1;}
  lookup=async()=>{
    if(this.pending)return;this.pending=true;const generation=this.generation;this.setState({busy:true,error:''});
    try{
      const {data}=await axios.get('/api/dmarc-reporting/sources/'+encodeURIComponent(this.props.ip)+'/lookup',{headers:this.props.headers||{}});
      if(this.alive && generation===this.generation)this.setState({result:data});
    }catch(error){if(this.alive && generation===this.generation)this.setState({error:error.response && error.response.status===400?'Public lookups are not available for private or reserved IP addresses.':'The server lookup could not be completed. Please try again shortly.'});}
    finally{if(this.alive && generation===this.generation){this.pending=false;this.setState({busy:false});}}
  };
  render(){
    const {busy,result,error}=this.state;
    const unavailable=result && (result.hostname.status==='unavailable' || result.network.status==='unavailable');
    return <div className="dmarc-source-lookup">
      {(!result || unavailable) && <Button onClick={this.lookup} disabled={busy} aria-label={'Look up server '+this.props.ip}>{busy?'Looking up…':result?'Try lookup again':'Look up this server'}</Button>}
      {busy && <span role="status"> Checking public DNS and network registration…</span>}
      {error && <p role="alert">{error}</p>}
      {result && <div role="status">
        <dl className="deliverability-timing">
          <dt>Server hostname</dt><dd>{result.hostname.values.length?result.hostname.values.map(value=><div key={value}><code>{value}</code></div>):result.hostname.status==='unavailable'?'Hostname lookup is temporarily unavailable.':'No public reverse-DNS hostname was found.'}</dd>
          <dt>Registered network / provider</dt><dd>{result.network.name || (result.network.status==='unavailable'?'Network lookup is temporarily unavailable.':'No network name was returned.')}</dd>
          {result.network.description.length>0 && <dt>Network description</dt>}{result.network.description.length>0 && <dd>{result.network.description.join('; ')}</dd>}
        </dl>
        <p>These are identification clues, not a verified website or proof of who sent the email. A shared server can send for many organisations.</p>
        <p><a href={'https://stat.ripe.net/'+encodeURIComponent(this.props.ip)} target="_blank" rel="noopener noreferrer">View full network record on RIPEstat (opens a new tab)</a></p>
        <small>Checked {new Date(result.checked_at).toLocaleString('en-GB',{timeZone:'Europe/London'})}. Successful lookups may be cached for up to one hour.</small>
      </div>}
    </div>;
  }
}
