import React,{Component} from 'react';
import ImageLibrary from './ImageLibrary';

export default class ImageLibraryButton extends Component {
  constructor(props){super(props);this.sequence=0;this.alive=true;this.state={open:false,busy:false,error:null};}
  componentWillUnmount(){this.alive=false;++this.sequence;}
  componentWillReceiveProps(next){
    if(next.identity!==this.props.identity || (next.disabled && !this.props.disabled))this.close();
  }
  close=()=>{++this.sequence;this.setState({open:false,busy:false,error:null});};
  open=()=>{if(this.props.disabled)return;if(this.props.onOpen)this.props.onOpen();this.setState({open:true,error:null});};
  select=(entry,alt)=>{
    if(this.props.disabled || !this.state.open || this.state.busy)return;
    const sequence=++this.sequence,image=new Image();
    this.setState({busy:true,error:null});
    image.onload=()=>{
      if(!this.alive || sequence!==this.sequence || this.props.disabled)return;
      if(!image.naturalWidth || !image.naturalHeight){this.setState({open:false,busy:false,error:'This image could not be loaded. Please choose another.'});return;}
      this.props.onSelect({url:entry.url,alt,width:image.naturalWidth,height:image.naturalHeight});
      if(this.alive)this.close();
    };
    image.onerror=()=>{
      if(this.alive && sequence===this.sequence)this.setState({open:false,busy:false,error:'This image could not be loaded. Please choose another.'});
    };
    image.src=entry.url;
  };
  render(){
    return <span>
      <button type="button" className="btn btn-default" disabled={this.props.disabled} onClick={this.open}>Image library…</button>
      {this.state.error && <span role="alert">{this.state.error}</span>}
      {this.state.open && !this.props.disabled && <ImageLibrary onClose={this.close} onSelect={this.select}/>}
      {this.state.busy && <span role="status">Loading selected image…</span>}
    </span>;
  }
}
