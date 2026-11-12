import {compareLabels} from '../utils/alphabeticalOptions';
import React, {Component} from 'react';
import {htmlSession, frameRuntime} from './summernoteFrame';
import assets from './summernoteAssets.json';
import ImageLibrary from './ImageLibrary';
import {installLinkActions,linkActionTags} from './linkActions';

const channel='edcom-summernote-v1';
const defaultHtml='<html><body><h1 style="text-align: center;">This is the WYSIWYG editor.</h1><p style="text-align: center;">Click here and start typing to edit your template!</p></body></html>';
const escapeAttr=value=>String(value).replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;');

export function editorDocument(origin, nonce) {
  const asset=name=>escapeAttr(origin+'/static/editor/'+assets[name]);
  const policy="default-src 'none'; script-src 'nonce-"+nonce+"'; style-src "+origin+" 'unsafe-inline'; img-src http: https: data: blob:; font-src data:; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'";
  return '<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="'+escapeAttr(policy)+'">'+
    '<link rel="stylesheet" href="'+asset('css')+'"><style>body{margin:0;font:14px Arial,sans-serif}.controls{padding:8px;background:#f5f5f5;display:flex;gap:8px}.controls select{max-width:48%;padding:5px}#status{color:#a00;padding:4px}.note-editor{border-radius:0;display:flex;flex-direction:column;height:calc(100vh - 60px)}.note-toolbar{position:sticky;top:0;z-index:10;background:#f5f5f5;flex-shrink:0}.note-editor.note-frame .note-editing-area{flex:1;min-height:0;overflow:auto}.note-editable{overflow-wrap:anywhere;min-height:100%;height:auto!important;overflow:visible!important}.note-statusbar{display:none}.modal-dialog,.note-modal-content{width:calc(100% - 24px);max-width:600px;margin:12px auto}.note-modal-content{display:flex;flex-direction:column;max-height:calc(100vh - 24px);box-sizing:border-box}.modal-body,.note-modal-body{flex:1;min-height:0;overflow-y:auto}.modal-footer,.note-modal-footer{flex-shrink:0;background:white}</style></head><body>'+
    '<div class="controls"><select aria-label="Personalize" id="personalize"></select><select aria-label="Insert unsubscribe link" id="unsubscribe"><option value="">Unsubscribe link…</option><option value="{{!!notrack|url}}">Third Party Unsubscribe</option><option value="{{!!unsublink|url}}">Unsubscribe and Redirect</option><option value="{{!!unsublink}}">Unsubscribe URL</option></select></div>'+
    '<div id="editor"></div><div id="status" role="status"></div>'+
    ['jquery','purify','summernote'].map(name=>'<script nonce="'+nonce+'" src="'+asset(name)+'"></script>').join('')+
    '<script nonce="'+nonce+'">('+frameRuntime.toString()+')('+htmlSession.toString()+','+installLinkActions.toString()+','+linkActionTags.toString()+');</script></body></html>';
}

export default class TemplateWYSIWYGEditor extends Component {
  constructor(props) {
    super(props);
    const bytes=new Uint8Array(16);window.crypto.getRandomValues(bytes);
    const nonce=Array.prototype.map.call(bytes,b=>('0'+b.toString(16)).slice(-2)).join('');
    this.document=editorDocument(window.location.origin,nonce);
    this.pendingUpdates=[];this.lastPropHtml=null;this.revision=0;this.ready=false;this.initialized=false;this.lastHtml=null;this.uploads=[];this.flushRequests={};this.flushCounter=0;
    this.state={error:null,library:null};
  }
  componentDidMount() {window.addEventListener('message',this.receive);if(this.props.setSaveCB)this.props.setSaveCB(this.flush);}
  componentWillUnmount() {
    window.removeEventListener('message',this.receive);
    if(this.props.setSaveCB)this.props.setSaveCB(null);
    this.cancelFlushes();
    this.uploads.forEach(xhr=>xhr.abort());
  }
  componentWillReceiveProps(props) {
    if(['loggedInUID','loggedInCookie','loggedInImpersonate'].some(key=>props[key]!==this.props[key])) {
      this.cancelFlushes();this.uploads.forEach(xhr=>xhr.abort());this.uploads=[];this.lastConfig=null;this.initialized=false;this.pendingUpdates=[];this.setState({library:null});
    }
    this.initialize(props);
  }
  cancelFlushes=()=>{
    Object.keys(this.flushRequests).forEach(id=>{const request=this.flushRequests[id];clearTimeout(request.timer);request.reject(new Error('The editor changed before saving.'));});
    this.flushRequests={};
  };
  flush=()=>{
    if(this.props.readOnly)return Promise.resolve();
    if(!this.ready || !this.initialized){this.setState({error:'Wait for the editor to finish loading before saving.'});return Promise.reject(new Error('Editor not ready'));}
    if(this.uploads.length){this.setState({error:'Wait for image uploads to finish before saving.'});return Promise.reject(new Error('Image upload pending'));}
    const id=String(++this.flushCounter),revision=this.revision;
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{delete this.flushRequests[id];this.setState({error:'The editor did not respond. Your draft has not been saved; please retry.'});reject(new Error('Editor snapshot timeout'));},5000);
      this.flushRequests[id]={resolve,reject,timer,revision};
      this.post('flush',{id});
    });
  };
  post=(type,value)=>{if(this.frame && this.frame.contentWindow)this.frame.contentWindow.postMessage({channel,type,value},'*');};
  initialize=props=>{
    if(!this.ready || !props.data || !(props.readOnly || props.transactional || props.fields)) return;
    let html=props.data.initialize?defaultHtml:(props.data.rawText || '');
    const config=JSON.stringify({readOnly:!!props.readOnly,fields:(props.fields || []).slice().sort(compareLabels),transactional:!!props.transactional});
    const documentId=props.data.id || null;
    const sameDocument=this.initialized && documentId===this.documentId;
    if(sameDocument && config===this.lastConfig) {
      // A parent may render its dirty flag before acknowledging the edited HTML.
      // Such renders and intermediate acknowledgements must never reset the caret.
      if(html===this.lastPropHtml)return;
      this.lastPropHtml=html;
      const acknowledgement=this.pendingUpdates.indexOf(html);
      if(acknowledgement>=0) {this.pendingUpdates.splice(0,acknowledgement+1);return;}
      if(html===this.lastHtml)return;
    } else if(sameDocument && html===this.lastPropHtml) {
      html=this.lastHtml;
    }
    this.cancelFlushes();
    if(this.state.library)this.setState({library:null});
    this.lastPropHtml=html;this.lastHtml=html;this.lastConfig=config;this.documentId=documentId;
    this.pendingUpdates=[];this.initialized=true;this.revision+=1;
    this.post('initialize',{revision:this.revision,html,readOnly:!!props.readOnly,fields:(props.fields || []).slice().sort(compareLabels),transactional:!!props.transactional});
    if(props.data.initialize && !props.readOnly)props.update({initialize:{$set:false},rawText:{$set:html}});
  };
  receive=event=>{
    if(!this.frame || event.source!==this.frame.contentWindow || event.origin!=='null')return;
    const data=event.data;
    if(!data || data.channel!==channel)return;
    if(data.type==='ready') {this.ready=true;this.initialize(this.props);}
    if(data.type!=='ready' && data.revision!==this.revision)return;
    if(data.type==='flushed' && data.value && typeof data.value.id==='string') {
      const request=this.flushRequests[data.value.id];
      if(!request || request.revision!==this.revision)return;
      clearTimeout(request.timer);delete this.flushRequests[data.value.id];
      if(data.value.error || typeof data.value.html!=='string' || data.value.html.length>5*1024*1024) {
        this.setState({error:data.value.error || 'The editor could not prepare this draft.'});
        request.reject(new Error('Editor snapshot failed'));return;
      }
      this.lastHtml=data.value.html;this.pendingUpdates.push(data.value.html);if(this.pendingUpdates.length>16)this.pendingUpdates.shift();
      this.props.update({rawText:{$set:data.value.html}},()=>{this.setState({error:null});request.resolve();});
    }
    if(data.type==='change' && !this.props.readOnly && this.initialized && typeof data.value==='string' && data.value.length<=5*1024*1024) {
      this.lastHtml=data.value;
      this.pendingUpdates.push(data.value);if(this.pendingUpdates.length>16)this.pendingUpdates.shift();
      this.props.update({rawText:{$set:data.value}});
    }
    if(data.type==='library' && !this.props.readOnly && this.initialized && data.value && typeof data.value.id==='string' && data.value.id.length<=32)this.setState({library:{id:data.value.id,revision:this.revision}});
    if(data.type==='upload' && !this.props.readOnly && this.initialized)this.upload(data.value);
  };
  closeLibrary=()=>{
    const current=this.state.library;if(current && current.revision===this.revision)this.post('libraryResult',{id:current.id,cancelled:true});
    this.setState({library:null});
  };
  selectLibrary=(image,alt)=>{
    const current=this.state.library;
    if(current && current.revision===this.revision && !this.props.readOnly)this.post('libraryResult',{id:current.id,url:image.url,alt});
    this.setState({library:null});
  };
  upload=value=>{
    if(!value || typeof value.id!=='string' || value.id.length>32 || !(value.bytes instanceof ArrayBuffer) || value.bytes.byteLength>10*1024*1024 || !value.bytes.byteLength)return;
    const revision=this.revision;
    const reply=result=>{if(revision===this.revision)this.post('uploadResult',Object.assign({id:value.id},result));};
    if(this.uploads.length>=4){reply({error:'Please wait for current image uploads, then retry.'});return;}
    const xhr=new XMLHttpRequest();this.uploads.push(xhr);
    xhr.onloadend=()=>{this.uploads=this.uploads.filter(item=>item!==xhr);};
    xhr.open('POST','/api/imageupload');xhr.timeout=30000;
    xhr.setRequestHeader('X-Auth-UID',this.props.loggedInUID);
    xhr.setRequestHeader('X-Auth-Cookie',this.props.loggedInCookie);
    if(this.props.loggedInImpersonate)xhr.setRequestHeader('X-Auth-Impersonate',this.props.loggedInImpersonate);
    xhr.onload=()=>{
      try {
        const result=JSON.parse(xhr.responseText);
        if(xhr.status<200 || xhr.status>=300 || typeof result.link!=='string')throw new Error('upload');
        const url=new URL(result.link,window.location.origin);
        if(!/^https?:$/.test(url.protocol))throw new Error('url');
        reply({url:url.href});
      } catch(error) {reply({error:'Image upload failed. Please retry.'});}
    };
    xhr.onerror=xhr.ontimeout=()=>reply({error:'Image upload failed. Please retry.'});
    const name=typeof value.name==='string'?value.name.split(/[\\/]/).pop().replace(/[\r\n\x00-\x1f]/g,'').slice(-128):'image';
    const blob=new Blob([value.bytes],{type:'application/octet-stream'});
    const form=new FormData();form.append('file',blob,name || 'image');xhr.send(form);
  };
  render() {
    return <div>
      {!this.props.nospace && <div className="space40" />}
      {this.state.error && <div className="alert alert-danger" role="alert">{this.state.error}</div>}
      <iframe title="Email visual editor" ref={frame=>{this.frame=frame;}} sandbox="allow-scripts"
        referrerPolicy="no-referrer" srcDoc={this.document} width="100%" height="620"
        style={{border:'1px solid #ddd',borderRadius:4,height:'min(620px, calc(100vh - 130px))',minHeight:300}} />
      {this.state.library && <ImageLibrary key={String(this.revision)} loggedInUID={this.props.loggedInUID} loggedInCookie={this.props.loggedInCookie} loggedInImpersonate={this.props.loggedInImpersonate} onClose={this.closeLibrary} onSelect={this.selectLibrary}/>}
    </div>;
  }
}
