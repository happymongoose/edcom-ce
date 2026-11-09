import React, {Component} from 'react';
import {Nav, NavItem} from 'react-bootstrap';
import './PersistentEditorTabs.css';

// Panels stay mounted: changing tabs must not discard editor history, iframe
// state, pending uploads, selection or unsaved content.
export default class PersistentEditorTabs extends Component {
  state={active:this.props.initialTab || this.props.tabs[0].key};
  orderedTabs=()=>this.props.tabOrder?this.props.tabOrder.map(key=>this.props.tabs.find(tab=>tab.key===key)).filter(Boolean):this.props.tabs;
  componentWillUnmount(){this.disposed=true;++this.previewSequence;}
  componentWillReceiveProps(next){
    if(next.identity!==this.props.identity){this.previewSequence=(this.previewSequence || 0)+1;this.setState({active:next.initialTab || next.tabs[0].key});}
  }
  select=(key,focus=false)=>{
    const sequence=this.previewSequence=(this.previewSequence || 0)+1;
    if(key==='preview' && this.props.studio){
      Promise.resolve(this.props.onPreview ? this.props.onPreview() : null).then(()=>{if(!this.disposed && sequence===this.previewSequence)this.setState({active:'preview'});}).catch(()=>{});
      return;
    }
    if(!this.props.tabs.some(tab=>tab.key===key))return;
    this.setState({active:key},()=>{
      window.dispatchEvent(new Event('resize'));
      if(focus && this.root){
        const link=this.root.querySelector('[id="'+this.props.id+'-tab-'+key+'"]');
        if(link)link.focus();
      }
    });
  };
  validate=()=>{
    let form=this.root;
    while(form && form.tagName!=='FORM')form=form.parentElement;
    if(!form)return true;
    if(typeof form.reportValidity==='function')return form.reportValidity();
    return typeof form.checkValidity==='function'?form.checkValidity():true;
  };
  invalid=event=>{
    const target=event.target;
    let panel=target;
    while(panel && panel!==this.root && !panel.hasAttribute('data-editor-panel'))panel=panel.parentElement;
    if(!panel || panel===this.root || panel.getAttribute('data-editor-panel')===this.state.active)return;
    event.preventDefault();
    this.setState({active:panel.getAttribute('data-editor-panel')},()=>{
      target.focus();
      if(target.reportValidity)target.reportValidity();
    });
  };
  keyDown=event=>{
    if(event.target.getAttribute('role')!=='tab')return;
    const keys=this.orderedTabs().map(tab=>tab.key), index=keys.indexOf(this.state.active);
    let next;
    if(event.key==='ArrowRight')next=keys[(index+1)%keys.length];
    if(event.key==='ArrowLeft')next=keys[(index+keys.length-1)%keys.length];
    if(event.key==='Home')next=keys[0];
    if(event.key==='End')next=keys[keys.length-1];
    if(next){event.preventDefault();this.select(next,true);}
  };
  render(){
    const {tabs,id}=this.props;
    if(this.props.studio){
      const panels=React.Children.toArray(this.props.children), preview=this.state.active==='preview';
      return <div className={'ed-studio'+(this.state.active==='details'?' is-inspecting':'')} ref={root=>{this.root=root;}} onInvalidCapture={this.invalid}>
        <div className="ed-studio-toolbar"><div role="group" aria-label="Email workspace views"><button type="button" className={'btn '+(!preview?'btn-primary':'btn-default')} aria-pressed={!preview} onClick={()=>this.select('content')}>Write</button>{' '}<button type="button" className={'btn '+(preview?'btn-primary':'btn-default')} aria-pressed={preview} onClick={()=>this.select('preview')}>Preview</button>{' '}<button type="button" className="btn btn-default" aria-controls={id+'-panel-details'} onClick={()=>this.select(this.state.active==='details'?'content':'details')}>Email details</button></div>{this.props.saveStatus && <span role="status">{this.props.saveStatus}</span>}</div>
        <div className="ed-studio-layout"><div className="ed-studio-canvas" data-editor-panel="content" hidden={preview}>{panels[1]}</div>{preview && <section className="ed-studio-preview" aria-label="Email preview">{this.props.preview}</section>}<aside className="ed-studio-details" id={id+'-panel-details'} data-editor-panel="details" aria-label="Email details"><h2>Email details</h2>{panels[0]}</aside></div>
      </div>;
    }
    return <div className="persistent-editor-tabs" ref={root=>{this.root=root;}} onInvalidCapture={this.invalid}>
      <Nav bsStyle="tabs" role="tablist" aria-label={this.props.label || 'Editor sections'} activeKey={this.state.active}
        onSelect={key=>this.select(key)} onKeyDown={this.keyDown}>
        {this.orderedTabs().map(tab=><NavItem key={tab.key} eventKey={tab.key} role="tab" id={id+'-tab-'+tab.key}
          aria-controls={id+'-panel-'+tab.key} aria-selected={this.state.active===tab.key}
          tabIndex={this.state.active===tab.key?0:-1}>{tab.label}</NavItem>)}
      </Nav>
      {React.Children.map(this.props.children,(child,index)=>{
        if(!child || !tabs[index])return child;
        const key=tabs[index].key;
        return <div key={key} data-editor-panel={key} role="tabpanel" id={id+'-panel-'+key}
          aria-labelledby={id+'-tab-'+key} hidden={this.state.active!==key}>{child}</div>;
      })}
    </div>;
  }
}
