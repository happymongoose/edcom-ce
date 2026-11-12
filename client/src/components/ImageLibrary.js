import AlphabeticalSelect from './AlphabeticalSelect';
import React,{Component} from 'react';
import {Modal} from 'react-bootstrap';
import axios from 'axios';

export default class ImageLibrary extends Component {
  constructor(props){
    super(props);this.requests=[];this.generation=0;this.alive=true;
    this.state={images:[],categories:[],tags:[],q:'',category:'',tag:'',archived:false,offset:0,hasMore:false,busy:true,error:null,selected:null,name:'',editCategory:'',editTags:'',alt:'',decorative:false,importing:true};
  }
  componentDidMount(){this.load();this.importOlder();}
  componentWillUnmount(){this.alive=false;clearTimeout(this.searchTimer);clearTimeout(this.importTimer);this.requests.forEach(x=>x.abort());}
  request=(method,path,body)=>{
    // Structured classic editors use the existing same-origin session interceptor.
    if(!this.props.loggedInUID){
      const source=axios.CancelToken.source(),request={abort:()=>source.cancel()};
      this.requests.push(request);
      const finish=()=>{this.requests=this.requests.filter(x=>x!==request);};
      return axios({method,url:path,data:body,timeout:30000,cancelToken:source.token}).then(response=>{
        finish();return response.data;
      },()=>{finish();throw new Error('The image library could not complete this request. Please retry.');});
    }
    return new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest();this.requests.push(xhr);
      xhr.open(method,path);xhr.timeout=30000;
      xhr.setRequestHeader('X-Auth-UID',this.props.loggedInUID);
      xhr.setRequestHeader('X-Auth-Cookie',this.props.loggedInCookie);
      if(this.props.loggedInImpersonate)xhr.setRequestHeader('X-Auth-Impersonate',this.props.loggedInImpersonate);
      if(body && !(body instanceof FormData))xhr.setRequestHeader('Content-Type','application/json');
      const fail=()=>reject(new Error('The image library could not complete this request. Please retry.'));
      xhr.onloadend=()=>{this.requests=this.requests.filter(x=>x!==xhr);};
      xhr.onerror=xhr.ontimeout=xhr.onabort=fail;
      xhr.onload=()=>{
        try{const data=JSON.parse(xhr.responseText);if(xhr.status<200 || xhr.status>=300)throw new Error();resolve(data);}
        catch(e){fail();}
      };
      xhr.send(body instanceof FormData?body:body?JSON.stringify(body):null);
    });
  };
  importOlder=()=>{
    this.request('POST','/api/image-library/import',{}).then(result=>{
      if(!this.alive)return;
      if(result.added)this.load();
      if(!result.complete){this.importTimer=setTimeout(()=>{if(this.alive)this.importOlder();},150);return;}
      this.setState({importing:false});this.preparePreviews();this.load();
    }).catch(()=>{if(this.alive)this.setState({importing:false,error:'Some older images could not be organized. You can still use the library. Close and reopen it to retry.'});});
  };
  preparePreviews=()=>{
    this.request('POST','/api/image-library/prepare-previews',{}).then(result=>{
      if(!this.alive)return;
      this.load(this.state.offset);
      if(!result.complete)this.importTimer=setTimeout(()=>{if(this.alive)this.preparePreviews();},250);
    }).catch(()=>{if(this.alive)this.setState({error:'Some image previews are unavailable. You can still inspect the original when inserting.'});});
  };
  load=(offset=0)=>{
    const generation=++this.generation;
    this.setState({busy:true,error:null,offset});
    const s=this.state;
    const query=['q='+encodeURIComponent(s.q),'category='+encodeURIComponent(s.category),'tag='+encodeURIComponent(s.tag),'archived='+s.archived,'offset='+offset].join('&');
    return this.request('GET','/api/image-library?'+query).then(result=>{
      if(!this.alive || generation!==this.generation)return;
      this.setState({images:result.images,categories:result.categories,tags:result.tags,hasMore:result.has_more,busy:false});
      return result.images;
    }).catch(error=>{if(this.alive && generation===this.generation)this.setState({busy:false,error:error.message});});
  };
  filter=(field,value)=>{
    if(this.state.saving)return;
    ++this.generation;clearTimeout(this.searchTimer);
    this.setState({[field]:value,selected:null},()=>{
      if(field==='q')this.searchTimer=setTimeout(()=>this.load(),250);
      else this.load();
    });
  };
  select=image=>{if(this.state.saving)return;this.setState({selected:image,name:image.name,editCategory:image.category,editTags:image.tags.join(', '),alt:'',decorative:false});};
  save=()=>{
    const image=this.state.selected;
    if(!image)return;
    const tags=this.state.editTags.split(',').map(x=>x.trim()).filter(Boolean);
    if(tags.length>20 || tags.some(tag=>tag.length>40)){
      this.setState({error:'Use up to 20 tags, with no more than 40 characters each.'});return;
    }
    this.setState({saving:true,error:null});
    this.request('PATCH','/api/image-library/'+encodeURIComponent(image.key),{name:this.state.name,category:this.state.editCategory,tags})
      .then(result=>{if(this.alive){this.setState({selected:result,saving:false});this.load(this.state.offset);}})
      .catch(error=>{if(this.alive)this.setState({saving:false,error:error.message});});
  };
  archive=()=>{
    const image=this.state.selected;if(!image)return;
    this.setState({saving:true,error:null});
    this.request('PATCH','/api/image-library/'+encodeURIComponent(image.key),{archived:!image.archived})
      .then(()=>{if(this.alive){this.setState({selected:null,saving:false});this.load(this.state.offset);}})
      .catch(error=>{if(this.alive)this.setState({saving:false,error:error.message});});
  };
  upload=event=>{
    const file=event.target.files && event.target.files[0];event.target.value='';
    if(!file)return;
    if(file.size>10*1024*1024 || !file.size){this.setState({error:'Choose an image up to 10 MB.'});return;}
    const form=new FormData();form.append('file',file);
    this.setState({uploading:true,error:null});
    this.request('POST','/api/imageupload',form).then(result=>{
      if(!this.alive)return;
      this.setState({uploading:false,q:'',category:'',tag:'',archived:false,selected:null},()=>this.load().then(images=>{
        if(!this.alive)return;
        const image=(images || []).find(x=>x.url===result.link);if(image)this.select(image);
      }));
    }).catch(error=>{if(this.alive)this.setState({uploading:false,error:error.message});});
  };
  render(){
    const s=this.state,selected=s.selected;
    const standalone=this.props.standalone;
    const Container=standalone?'section':Modal, Body=standalone?'div':Modal.Body, Footer=standalone?'div':Modal.Footer;
    return <Container {...(standalone?{className:'ed-surface image-library-page','aria-label':'Image library'}:{show:true,onHide:this.props.onClose,bsSize:'large','aria-labelledby':'image-library-title'})}>
      {!standalone && <Modal.Header closeButton><Modal.Title id="image-library-title">Image library</Modal.Title></Modal.Header>}
      <Body>
        <p>Reuse an image or upload a new one. Archiving keeps images in previously sent emails working.</p>
        <div style={{display:'flex',gap:10,flexWrap:'wrap',marginBottom:15}}>
          <label>Search images<input className="form-control" type="search" value={s.q} maxLength={160} onChange={e=>this.filter('q',e.target.value)} /></label>
          <label>Category<AlphabeticalSelect className="form-control" value={s.category} onChange={e=>this.filter('category',e.target.value)}><option value="">All categories</option>{s.categories.map(c=><option key={c} value={c}>{c}</option>)}</AlphabeticalSelect></label>
          <label>Tag<AlphabeticalSelect className="form-control" value={s.tag} onChange={e=>this.filter('tag',e.target.value)}><option value="">All tags</option>{s.tags.map(t=><option key={t} value={t}>{t}</option>)}</AlphabeticalSelect></label>
          <label style={{alignSelf:'center',display:'inline-flex',alignItems:'center',gap:8}}><input type="checkbox" checked={s.archived} onChange={e=>this.filter('archived',e.target.checked)} /> Archived images</label>
          <label className="btn btn-default" style={{alignSelf:'center'}}>{s.uploading?'Uploading…':'Upload new image'}<input aria-label="Upload new image" type="file" accept="image/png,image/jpeg,image/gif,image/webp" disabled={s.uploading} style={{display:'block',maxWidth:210}} onChange={this.upload} /></label>
        </div>
        {s.error && <div className="alert alert-danger" role="alert">{s.error}<button className="btn btn-link" onClick={()=>this.load()}>Retry</button></div>}
        {s.importing && <p role="status">Organizing older images into Legacy images…</p>}
        {s.busy && <p role="status">Loading images…</p>}
        {!s.busy && !s.images.length && <p>No images match these filters. Try another search or upload an image.</p>}
        <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fill,minmax(140px,1fr))',gap:12,maxHeight:330,overflowY:'auto'}} aria-label="Library images">
          {s.images.map(image=><button type="button" key={image.key} className={'btn '+(selected && selected.key===image.key?'btn-primary':'btn-default')} onClick={()=>this.select(image)} style={{whiteSpace:'normal',padding:8}} aria-pressed={!!selected && selected.key===image.key}>
            {image.thumbnail_url?<img src={image.thumbnail_url} alt="" style={{display:'block',width:'100%',height:95,objectFit:'contain',background:'#f5f5f5'}} />:<span aria-hidden="true" style={{display:'grid',placeItems:'center',height:95,background:'#f5f5f5'}}>Image</span>}
            <span style={{display:'block',overflowWrap:'anywhere'}}>{image.name}</span><small>{image.category}</small>
            {image.width && <small style={{display:'block'}}>{image.width} × {image.height} · {Math.ceil(image.bytes/1024)} KB</small>}
          </button>)}
        </div>
        <div className="ed-button-row" style={{marginTop:16}}><button className="btn btn-default" disabled={s.busy || !s.offset} onClick={()=>this.load(Math.max(0,s.offset-48))}>Previous</button> <button className="btn btn-default" disabled={s.busy || !s.hasMore} onClick={()=>this.load(s.offset+48)}>Next</button></div>
        {selected && <div style={{marginTop:15,borderTop:'1px solid #ddd',paddingTop:12}}>
          <p>{selected.filename || selected.name}{selected.width?' · '+selected.width+' × '+selected.height+' · '+Math.ceil(selected.bytes/1024)+' KB':''}</p>
          <div style={{display:'flex',gap:10,flexWrap:'wrap'}}>
            <label>Name<input className="form-control" value={s.name} maxLength={160} onChange={e=>this.setState({name:e.target.value})}/></label>
            <label>Category<input className="form-control" value={s.editCategory} maxLength={80} onChange={e=>this.setState({editCategory:e.target.value})}/></label>
            <label>Tags (comma separated)<input className="form-control" value={s.editTags} onChange={e=>this.setState({editTags:e.target.value})}/></label>
          </div>
          <div className="ed-button-row" style={{marginTop:8}}><button className="btn btn-default" disabled={s.saving || !s.name.trim() || !s.editCategory.trim()} onClick={this.save}>Save image details</button>{' '}
          <button className="btn btn-link" disabled={s.saving} onClick={this.archive}>{selected.archived?'Restore to library':'Archive image'}</button></div>
          {!standalone && <label style={{display:'block',marginTop:10}}>Alternative text for this email<input className="form-control" value={s.alt} disabled={s.decorative} maxLength={500} onChange={e=>this.setState({alt:e.target.value})}/></label>}
          {!standalone && <label style={{display:'block',marginTop:10}}><input type="checkbox" checked={s.decorative} onChange={e=>this.setState({decorative:e.target.checked})}/> This image is decorative</label>}
          {!standalone && <small>Describe meaningful images, or explicitly mark decoration. Save image details before inserting if you changed them.</small>}
        </div>}
      </Body>
      {!standalone && <Footer><button className="btn btn-default" onClick={this.props.onClose}>Cancel</button><button className="btn btn-primary" disabled={!selected || selected.archived || s.saving || s.uploading || (!s.decorative && !s.alt.trim())} onClick={()=>this.props.onSelect(selected,s.decorative?'':s.alt.trim())}>Insert image</button></Footer>}
    </Container>;
  }
}
