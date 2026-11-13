import React, {Component} from 'react';
import {Alert, Button, Modal} from 'react-bootstrap';
import axios from 'axios';
import download from 'js-file-download';
const limit=8*1024*1024;
const message=error=>(error.response && error.response.data && (error.response.data.description || error.response.data.title)) || 'Unable to transfer email text. Check your connection and try again.';
export default class AutomationEmailTextTransfer extends Component {
  state={busy:false,file:null,markdown:'',error:'',success:'',confirm:false};
  componentWillUnmount(){this.disposed=true;this.generation=(this.generation || 0)+1;}
  url=()=>'/api/automations/'+encodeURIComponent(this.props.automationId)+'/email-text';
  export=async()=>{
    if(this.state.busy || this.props.disabled)return;
    this.setState({busy:true,error:'',success:''});
    try{const result=(await axios.get(this.url())).data;if(!this.disposed)download(result.markdown,result.filename,'text/markdown;charset=utf-8');}
    catch(error){if(!this.disposed)this.setState({error:message(error)});}
    finally{if(!this.disposed)this.setState({busy:false});}
  };
  choose=event=>{
    const file=event.target.files && event.target.files[0];const generation=this.generation=(this.generation || 0)+1;
    this.setState({file:null,markdown:'',confirm:false,error:'',success:''});
    if(!file)return;
    if(file.size>limit){this.setState({error:'Choose an editable Markdown file of at most 8 MB.'});event.target.value='';return;}
    const reader=new FileReader();
    reader.onload=()=>{if(!this.disposed && generation===this.generation)this.setState(String(reader.result).trim()?{file,markdown:String(reader.result),confirm:true}:{confirm:false,file:null,markdown:'',error:'The selected file is empty. Choose an editable email export.'});};
    reader.onerror=()=>{if(!this.disposed && generation===this.generation)this.setState({error:'The file could not be read. Choose it again.'});};
    reader.readAsText(file);
  };
  cancel=()=>{if(!this.state.busy){this.setState({confirm:false,file:null,markdown:''});if(this.input)this.input.value='';}};
  import=async()=>{
    if(this.state.busy || this.props.disabled || !this.state.file || !this.state.markdown)return;
    this.setState({busy:true,error:'',success:''});
    try{
      const result=(await axios.post(this.url(),{markdown:this.state.markdown,confirm_overwrite:true})).data;
      if(this.disposed)return;
      this.setState({confirm:false,file:null,markdown:'',success:result.copied+' copied, '+result.updated+' updated, '+result.unchanged+' unchanged. '+result.message});
      if(this.input)this.input.value='';
      try{if(this.props.onImported)await this.props.onImported();}
      catch(error){if(!this.disposed)this.setState({error:'The import succeeded, but the email list could not refresh. Refresh the page after saving any unsaved workflow changes.'});}
    }catch(error){if(!this.disposed)this.setState({error:message(error)});}
    finally{if(!this.disposed)this.setState({busy:false});}
  };
  render(){const {busy,error,success,confirm,file}=this.state;const disabled=busy || this.props.disabled;
    return <div className="automation-text-transfer" style={{margin:'20px 0'}}>
      <div className="ed-button-row"><Button type="button" disabled={disabled} onClick={this.export}>{busy && !confirm?'Preparing…':'Export editable text'}</Button>{' '}<Button type="button" disabled={disabled || this.props.archived} onClick={()=>this.input && this.input.click()}>Import edited text</Button></div>
      {!this.props.archived && <input ref={el=>{this.input=el;}} aria-label="Editable email Markdown file" type="file" accept=".md,.markdown,text/markdown,text/plain" style={{display:'none'}} disabled={disabled || this.props.archived} onChange={this.choose}/>}
      <p className="help-block">Edit subjects, preheaders and body text in the downloaded file, then import it here. Full designs and links are preserved. Imports save email drafts; publish when ready. Workflow changes in this window stay intact.</p>
      {success && <Alert bsStyle="success" role="status">{success}</Alert>}{error && !confirm && <Alert bsStyle="danger" role="alert">{error}</Alert>}
      <Modal show={confirm} onHide={this.cancel} keyboard={!busy} backdrop={busy?'static':true} aria-labelledby="email-text-import-title">
        <Modal.Header closeButton={!busy}><Modal.Title id="email-text-import-title">Overwrite email drafts?</Modal.Title></Modal.Header>
        <Modal.Body><p>Import <strong>{file && file.name}</strong>? This overwrites the matching email drafts in this automation. Emails from another automation are copied here. Emails omitted from the file stay intact.</p><p>The automation’s steps and enrolments stay unchanged. Nothing is sent or published.</p>{error && <Alert bsStyle="danger" role="alert">{error}</Alert>}</Modal.Body>
        <Modal.Footer><Button type="button" autoFocus disabled={busy} onClick={this.cancel}>Cancel</Button><Button type="button" bsStyle="primary" disabled={disabled} onClick={this.import}>{busy?'Importing…':'Overwrite email drafts'}</Button></Modal.Footer>
      </Modal>
    </div>;
  }
}
