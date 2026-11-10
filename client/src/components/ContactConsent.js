import React, {Component} from 'react';
import axios from 'axios';
import moment from 'moment';

export default class ContactConsent extends Component {
  state={loading:true,error:false,events:[],page:1,hasMore:false};
  componentDidMount(){this.alive=true;this.load(1);}
  componentWillReceiveProps(next){if(next.email!==this.props.email)this.load(1,next.email);}
  componentWillUnmount(){this.alive=false;++this.generation;}
  generation=0;
  load=async(page,email=this.props.email)=>{
    const generation=++this.generation;
    this.setState({loading:true,error:false,events:[]});
    try{
      const data=(await axios.get('/api/contactdata/'+encodeURIComponent(email)+'/consent-history?page='+page)).data;
      if(this.alive && generation===this.generation)this.setState({events:data.events,page:data.page,hasMore:data.has_more,loading:false});
    }catch(e){if(this.alive && generation===this.generation)this.setState({loading:false,error:true});}
  };
  render(){
    const status=this.props.status || {},s=this.state;
    return <section className="ed-contact-consent" aria-label="Sending status and consent history"><h2>Sending status</h2><p><strong>{status.label || 'Status unavailable'}</strong></p>
      {status.reasons && status.reasons.length>1 && <ul>{status.reasons.map(reason=><li key={reason}>{reason}</li>)}</ul>}
      <p>No recorded restriction does not establish new consent. An import does not resubscribe a person, and new consent does not clear a complaint or hard bounce.</p>
      <h3>Consent history</h3>{s.loading && <p role="status">Loading consent history…</p>}{s.error && <div role="alert"><p>Consent history is unavailable. This does not mean no consent events exist.</p><button type="button" className="btn btn-default" onClick={()=>this.load(s.page)}>Retry</button></div>}
      {!s.loading && !s.error && !s.events.length && <p>No dated consent events were recorded for this person. Older profile data may not establish when consent was given.</p>}
      <ol>{s.events.map((event,index)=><li key={event.occurred_at+':'+index}><strong>{event.type==='withdrawn'?'Consent withdrawn':event.type==='consented'?'Consent recorded with evidence':event.type}</strong><span> · {moment(event.occurred_at).format('D MMM YYYY, HH:mm Z')}</span>{event.source && <p>Source: {event.source}</p>}{event.basis && <p>Evidence basis: {event.basis}</p>}</li>)}</ol>
      {(s.page>1 || s.hasMore) && <div className="ed-button-row"><button type="button" className="btn btn-default" disabled={s.loading || s.page===1} onClick={()=>this.load(s.page-1)}>Newer events</button>{' '}<button type="button" className="btn btn-default" disabled={s.loading || !s.hasMore} onClick={()=>this.load(s.page+1)}>Older events</button></div>}
    </section>;
  }
}
