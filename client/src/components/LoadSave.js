import React, { Component } from "react";
import {Alert, Button} from "react-bootstrap";
import parse from "../utils/parse";
import update from 'immutability-helper';
import _ from "underscore";

export default ({extend: ExtendedComponent, initial, get, extra, extramerge, post, patch, merge, autosave=false, changeIdentity}) => {
  return class extends Component {
    constructor(props) {
      super(props);

      const initialData = _.clone(initial || {});
      var p = this.mergeParams(initialData);

      this.state = {
        p: p,
        data: initialData,
        isLoading: true,
        isSaving: false,
        loadError: null,
        saveError: null,
        isDirty: false,
        saveMessage: 'Draft loaded',
      }

      this._hasLoaded = false;
      this._loadedCB = null;
      this._formRef = null;
      this._formClose = false;
    }

    mergeParams(obj) {
      var p = parse(this);
      _.extend(p, this.props.match ? this.props.match.params : {});

      _.each(p, (v, k) => {
        if (k !== 'id') {
          obj[k] = v;
        }
      });

      _.extend(obj, merge);

      return p;
    }

    componentWillMount() {
      this.reloadData().catch(() => {});
    }

    componentWillUnmount(){this.disposed=true;clearTimeout(this._autoSaveTimer);}

    setSavePreparation=callback=>{this._prepareSave=callback;};

    scheduleAutoSave=()=>{
      clearTimeout(this._autoSaveTimer);
      if(!autosave || !this.props.workspacePreview || this.disposed || !this._hasLoaded ||
        !this._editRevision || this.state.p.id==='new' || this.state.data.sent_at ||
        !this.state.isDirty || this.state.isSaving || this.state.saveError || this._autoSaving)return;
      this._autoSaveTimer=setTimeout(this.autoSaveNow,1800);
    };

    autoSaveNow=async()=>{
      if(this.disposed || this.state.isSaving || !this.state.isDirty || this.state.saveError)return;
      this._autoSaving=true;
      try{
        if(this._prepareSave)await this._prepareSave();
        if(!this.disposed)await this.saveData();
      }catch(e){if(!this.disposed && !this.state.saveError)this.setState({saveError:'The editor has not confirmed this save. Your changes are still in this window. Check the editor and try saving again.'});}
      finally{this._autoSaving=false;this.scheduleAutoSave();}
    };

    reloadExtra = async () => {
        if (extra) {
          var s = {
            extra: {}
          };
          var promises = [];
          var n;
          for (n in extra) {
            promises.push(extra[n]({...this.state.p,...(this.props.workspacePreview?{workspacePreview:true}:{})}));
          }
          var results = await Promise.all(promises);
          if(this.disposed)return;
          for (n in extra) {
            s.extra[n] = results.shift();
          }
          this.setState(s);
        }
    }

    reloadData = async () => {
      this.setState({isLoading: !this._hasLoaded, loadError: null});
      try {
        var s = {
          extra: {}
        };
        
        var promises = [];
        var n;
        if (extra) {
          for (n in extra) {
            promises.push(extra[n]({...this.state.p,...(this.props.workspacePreview?{workspacePreview:true}:{})}));
          }
        }
        if (this.state.p.id !== 'new' && get) {
          promises.push(get({...this.state.p,...(this.props.workspacePreview?{workspacePreview:true}:{})}));
        }

        var results = await Promise.all(promises);
        if(this.disposed)return;

        if (extra) {
          for (n in extra) {
            s.extra[n] = results.shift();
          }
        }

        if (this.state.p.id !== 'new') {
          if (get) {
            s.data = results.shift();
            this._editRevision = s.data && s.data._editRevision;
            this.mergeParams(s.data);
          }
        } else {
          s.data = _.clone(this.state.data);
        }

        function finddata(e, ex) {
          return ex.id === s.data[e];
        }

        for (var e in extramerge) {
          if (!s.data[e] || !_.find(s.extra[extramerge[e]], finddata.bind(null, e))) {
            if (s.extra[extramerge[e]].length)
              s.data[e] = s.extra[extramerge[e]][0].id;
            else
              s.data[e] = '';
          }
        }

        if (changeIdentity) {
          this._savedIdentity = this.changeIdentity(s.data);
          s.savedData = JSON.parse(JSON.stringify(s.data));
          s.isDirty = false;
        }
        this._hasLoaded = true;
        this.setState({...s, isLoading: false}, this._loadedCB);
      } catch (error) {
        if(this.disposed)return;
        const status = error && error.response && error.response.status;
        this.setState({
          isLoading: false,
          loadError: status === 403 || status === 404 ?
            'Unable to load this page. It may no longer exist, or you may not have access.' :
            'Unable to load this page. Please retry.',
        });
        throw error;
      }
    }

    retryLoad = () => this.reloadData().catch(() => {});

    setLoadedCB = cb => {
      this._loadedCB = cb;
    }

    changeIdentity = data => JSON.parse(JSON.stringify(changeIdentity(data)));

    markDirty = () => {
      this._editSequence=(this._editSequence || 0)+1;
      this.setState({isDirty:true},this.scheduleAutoSave);
    };

    updateData = (u, cb) => {
      this._editSequence = (this._editSequence || 0) + 1;
      this.setState(previous => {
        const data = update(previous.data, u);
        return {data, isDirty: changeIdentity ? !_.isEqual(this.changeIdentity(data), this._savedIdentity) : true};
      }, ()=>{if(cb)cb();this.scheduleAutoSave();});
    }

    saveData = async m => {
      if(this._currentSave){await this._currentSave;return this.saveData(m);}
      const operation=this.persistData(m);this._currentSave=operation;
      try{return await operation;}finally{this._currentSave=null;}
    }

    persistData = async m => {
      clearTimeout(this._autoSaveTimer);
      this.setState({ isSaving: true, saveError:null });

      const d = _.extend({}, this.state.data, m);
      const sequence = this._editSequence || 0;

      try {
          const saved = this.state.p.id==='new' ? await post({data:d,...this.state.p}) : await patch({data: d, ...this.state.p, ...(this._editRevision ? {revision:this._editRevision} : {}),...(this.props.workspacePreview?{workspacePreview:true}:{})});
          if (saved && saved.headers && saved.headers.etag) this._editRevision = saved.headers.etag;
          if (!this.disposed && changeIdentity) {
            this._savedIdentity = this.changeIdentity(d);
            const savedData = JSON.parse(JSON.stringify((saved && saved.data) || d));
            this.setState(previous => ({savedData,
              isDirty: !_.isEqual(this.changeIdentity(previous.data), this._savedIdentity), saveMessage:'All changes saved'}));
          } else if (!this.disposed && sequence === (this._editSequence || 0)) this.setState({isDirty:false,saveMessage:'All changes saved'});
          return saved;
      } catch (error) {
        if(!this.disposed)this.setState({saveError: error && error.response && error.response.status===412 ?
          'This draft changed in another window. Your changes have not been saved. Keep this window open and copy your changes before opening the latest version in another window.' :
          'Your changes could not be saved. They are still in this window. Check your connection and try saving again.'});
        throw error;
      } finally {
        if(!this.disposed)this.setState({ isSaving: false },this.scheduleAutoSave);
      }
    }

    formRef = r => {
      this._formRef = r;
    }

    formSubmit = close => {
      if (_.isBoolean(close) && close) {
        this._formClose = true;
      } else {
        this._formClose = false;
      }
      this._formRef.childNodes[0].click();
    }

    formClose = event => {
      event.preventDefault();

      return this._formClose;
    }

    render() {
      if (this.state.loadError && !this._hasLoaded) {
        return <div className="container space-top">
          <Alert bsStyle="danger">
            <p>{this.state.loadError}</p>
            <p className="ed-button-row">
              <Button onClick={this.retryLoad}>Retry</Button>{' '}
              {this.props.history && typeof this.props.history.goBack === 'function' &&
                <Button onClick={() => this.props.history.goBack()}>Back</Button>}
            </p>
          </Alert>
        </div>;
      }
      return <div>{this.state.saveError && <Alert bsStyle="danger" role="alert">{this.state.saveError}</Alert>}<ExtendedComponent id={this.state.p.id} data={this.state.data} update={this.updateData} markDirty={this.markDirty} save={this.saveData} reload={this.reloadData} reloadExtra={this.reloadExtra} isLoading={this.state.isLoading} isSaving={this.state.isSaving} isDirty={this.state.isDirty} savedData={this.state.savedData} setSavePreparation={this.setSavePreparation} saveStatus={this.state.isSaving?'Saving…':this.state.saveError?'Save failed':this.state.isDirty?'Unsaved changes':this.state.saveMessage} setLoadedCB={this.setLoadedCB} formRef={this.formRef} formSubmit={this.formSubmit} formClose={this.formClose} {...this.state.extra} {...this.props} /></div>
    }
  }
}
