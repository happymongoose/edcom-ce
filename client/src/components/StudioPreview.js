import React, {Component} from 'react';
import {ReadOnlyTemplateEditor} from './TemplateEditor';
export default class StudioPreview extends Component {
  state={mobile:false};
  render(){
    return <div><div className="ed-preview-controls" role="group" aria-label="Preview width"><button type="button" className="btn btn-default" aria-pressed={!this.state.mobile} onClick={()=>this.setState({mobile:false})}>Desktop</button><button type="button" className="btn btn-default" aria-pressed={this.state.mobile} onClick={()=>this.setState({mobile:true})}>Mobile</button></div><p>Preview your current draft. Sending a test is a separate action.</p><div className="ed-preview-frame" style={{width:this.state.mobile?375:'100%'}}><ReadOnlyTemplateEditor data={this.props.data} noPopups /></div></div>;
  }
}
