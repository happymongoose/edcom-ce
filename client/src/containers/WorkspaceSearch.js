import React, {Component} from 'react';
import {Link} from 'react-router-dom';
import axios from 'axios';
import Directory from './WorkspaceDirectory';
const links={customer:'/customers/edit?id=',email:'/broadcasts/settings?id=',transactional:'/transactional/templates/edit?id=',automation:'/automations/',person:'/contacts/editcontact?id='};
export default class WorkspaceSearch extends Component {
  state={loading:true,results:[],error:false};
  componentDidMount(){this.alive=true;this.load(this.props);}
  componentWillReceiveProps(next){if(next.location.search!==this.props.location.search || next.loggedInImpersonate!==this.props.loggedInImpersonate)this.load(next);}
  componentWillUnmount(){this.alive=false;++this.generation;}
  generation=0;
  load=async props=>{
    const generation=++this.generation;let query='';
    try{const raw=(props.location.search || '').match(/[?&]q=([^&]*)/);query=raw?decodeURIComponent(raw[1].replace(/\+/g,' ')).slice(0,160):'';}catch(e){}
    this.setState({loading:true,results:[],error:false});
    try{const data=(await axios.get('/api/workspace/search?q='+encodeURIComponent(query))).data;
      if(this.alive && generation===this.generation)this.setState({loading:false,results:data.results});
    }catch(e){if(this.alive && generation===this.generation)this.setState({loading:false,error:true});}
  };
  render(){
    return <div className="ed-page"><section className="ed-surface" aria-label="Matching records"><h1>Workspace search</h1>{this.state.loading && <p role="status">Searching your records…</p>}{this.state.error && <div role="alert"><p>Your records could not be searched.</p><button type="button" className="btn btn-default" onClick={()=>this.load(this.props)}>Retry</button></div>}{!this.state.loading && !this.state.error && !this.state.results.length && <p>No matching records. Enter at least two characters to search names, subjects and addresses.</p>}{this.state.results.map(item=><Link className="ed-directory-link" key={item.type+':'+item.id} to={(links[item.type] || '/')+encodeURIComponent(item.id)}><span>{item.name}</span><small>{item.type}</small></Link>)}{!!this.state.results.length && <p>Showing a limited selection. Use each area’s filters to see all matching records.</p>}</section><Directory {...this.props}/></div>;
  }
}
