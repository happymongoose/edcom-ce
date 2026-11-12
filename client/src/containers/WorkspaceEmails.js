import AlphabeticalSelect from '../components/AlphabeticalSelect';
import React, {Component} from 'react';
import {Link} from 'react-router-dom';
import axios from 'axios';
import qs from 'qs';
import moment from 'moment';

function filters(location){
 const q=qs.parse((location.search || '').replace(/^\?/,''));
 const choice=(value,allowed,fallback)=>allowed.includes(value)?value:fallback;
 return {q:typeof q.q==='string'?q.q.slice(0,160):'',type:choice(q.type,['all','broadcast','transactional'],'all'),status:choice(q.status,['all','draft','scheduled','sent','template'],'all'),sort:choice(q.sort,['updated','name'],'updated'),page:Math.max(1,Math.min(100000,parseInt(q.page,10)||1))};
}
export default class WorkspaceEmails extends Component {
 constructor(props){super(props);this.state={...filters(props.location),data:null,error:false,loading:true};}
 componentDidMount(){this.alive=true;this.load();}
 componentWillUnmount(){this.alive=false;this.generation++;}
 componentWillReceiveProps(next){if(next.location.search!==this.props.location.search)this.setState(filters(next.location),this.load);}
 load=async()=>{
  const generation=this.generation=(this.generation||0)+1;
  this.setState({loading:true,error:false});
  try{
   const {q,type,status,sort,page}=this.state;
   const data=(await axios.get('/api/workspace/emails',{params:{q,type,status,sort,page}})).data;
   if(this.alive && generation===this.generation)this.setState({data,loading:false},()=>{const state=this.props.location.state;if(state && Number.isFinite(state.edScroll))window.scrollTo(0,state.edScroll);});
  }catch(e){if(this.alive && generation===this.generation)this.setState({error:true,loading:false});}
 };
 apply=(patch={})=>{const {q,type,status,sort}=this.state;this.props.history.push('/workspace/emails?'+qs.stringify({q,type,status,sort,page:1,...patch}));};
 remember=()=>this.props.history.replace({...this.props.location,state:{...this.props.location.state,edScroll:window.scrollY}});
 render(){const s=this.state,d=s.data;return <div className="ed-page">
  <div className="ed-page-heading"><div><h1>Emails</h1><p>Find a broadcast or transactional template and continue your work.</p></div><Link className="btn btn-primary" to="/broadcasts/settings?id=new">Create email</Link></div>
  <div className="ed-surface">
   <form className="ed-list-toolbar" onSubmit={e=>{e.preventDefault();this.apply();}}>
    <label>Search emails<input className="form-control" type="search" maxLength={160} value={s.q} onChange={e=>this.setState({q:e.target.value})}/></label>
    <label>Type<AlphabeticalSelect aria-label="Type" className="form-control" value={s.type} onChange={e=>{const type=e.target.value;this.setState({type},()=>this.apply());}}><option value="all">All types</option><option value="broadcast">Broadcast</option><option value="transactional">Transactional template</option></AlphabeticalSelect></label>
    <label>Status<AlphabeticalSelect aria-label="Status" className="form-control" value={s.status} onChange={e=>{const status=e.target.value;this.setState({status},()=>this.apply());}}>{['all','draft','scheduled','sent','template'].map(x=><option key={x} value={x}>{x.charAt(0).toUpperCase()+x.slice(1)}</option>)}</AlphabeticalSelect></label>
    <label>Sort<AlphabeticalSelect aria-label="Sort" className="form-control" value={s.sort} onChange={e=>{const sort=e.target.value;this.setState({sort},()=>this.apply());}}><option value="name">Name A–Z</option><option value="updated">Recently updated</option></AlphabeticalSelect></label>
    <button className="btn btn-default" type="submit" disabled={s.loading}>Search</button>
   </form>
   {s.loading && <p role="status">Loading emails…</p>}
   {s.error && <div role="alert"><p>Emails could not be loaded. Your filters are retained.</p><button className="btn btn-default" onClick={this.load}>Retry</button></div>}
   {!s.loading && !s.error && d && <div><p role="status">{d.total} matching {d.total===1?'email':'emails'}</p>
    {!d.total?<p>No emails match these filters. Try a different search or create an email.</p>:<div className="table-responsive"><table className="table ed-email-list"><thead><tr><th scope="col">Name</th><th scope="col">Type</th><th scope="col">Status</th><th scope="col">Updated</th></tr></thead><tbody>{d.emails.map(email=><tr key={email.type+email.id}><td><Link onClick={this.remember} to={(email.type==='transactional'?'/transactional/templates/edit?id=':email.status==='sent'?'/broadcasts/summary?id=':'/broadcasts/template?id=')+encodeURIComponent(email.id)}>{email.name}</Link><small>{email.subject}</small></td><td>{email.type==='broadcast'?'Broadcast':'Transactional template'}</td><td>{email.status.charAt(0).toUpperCase()+email.status.slice(1)}</td><td>{email.modified && moment(email.modified).isValid()?moment(email.modified).format('D MMM YYYY, HH:mm'):'Date unavailable'}</td></tr>)}</tbody></table></div>}
    <nav className="ed-pagination" aria-label="Email pages"><button className="btn btn-default" disabled={d.page<=1} onClick={()=>this.apply({page:d.page-1})}>Previous</button><span>Page {d.page} of {d.pages}</span><button className="btn btn-default" disabled={d.page>=d.pages} onClick={()=>this.apply({page:d.page+1})}>Next</button></nav>
   </div>}
  </div><p><Link to="/broadcasts">Broadcast actions and reports</Link> · <Link to="/transactional/templates">Manage transactional templates</Link></p>
 </div>;}
}
