import React, { Component } from "react";
import {loadBeefreeSDK} from "../utils/beefreeSDK";
import axios from "axios";
import { stringToColor } from "../utils/color";
import LoaderIcon from "./LoaderIcon";
import { Modal, Button } from "react-bootstrap";
import { FormControlLabel } from "./FormControls";
import LoaderButton from "../components/LoaderButton";

import "./TemplateBeefreeEditor.css";

export default class TemplateBeefreeEditor extends Component {
  constructor(props) {
    super(props);

    this.state = {
      loading: true,
      showMetadataModal: false,
      metadata: {name: ''},
      metadataModalCallback: null,
      metadataModalCancel: null,
      singleRowSave: false,
      showSingleRow: false,
      singleRowTemplate: null,
      token: null
    };

    this._bee = null;
    this._savePromiseResolve = null;
    this._isSavingRow = false;
    this._saveRowComplete = null;
  }

  componentWillReceiveProps(props) {
    this.create(props);
  }

  componentDidMount() {
    this.disposed = false;
    this.create(this.props);
  }

  componentWillUnmount() {
    this.disposed = true;
    clearTimeout(this._saveTimer);
    if(this._savePromiseReject)this._savePromiseReject(new Error("The editor closed before saving completed"));
    if(this._startReject)this._startReject(new Error("The editor closed"));
    this._bee = null;
  }

  getConfig(props, editSingleRow) {
    return {
      uid: props.loggedInImpersonate ? props.loggedInImpersonate : props.user.id,
      container: 'bee-plugin-container',
      workspace: { editSingleRow },
      disableLinkSanitize: true,
      userColor: stringToColor(props.user.id),
      username: props.user.fullname,
      userHandle: props.user.id,
      editorFonts: {
        showDefaultFonts: true,
        customFonts: [{
            name: "Poppins",
            fontFamily: "'Poppins', sans-serif",
            url: "https://fonts.googleapis.com/css?family=Poppins"
        }]
      },
      specialLinks: [
        {
          type: 'Unsubscribe',
          label: 'Unsubscribe URL',
          link: '{{!!unsublink}}',
        },
        {
          type: 'Unsubscribe',
          label: 'Unsubscribe and Redirect',
          link: '{{!!unsublink|url}}',
        },
        {
          type: 'Unsubscribe',
          label: 'Third Party Unsubscribe',
          link: '{{!!notrack|url}}',
        }
      ],
      mergeTags: this.props.transactional ?
        [{
          name: 'variable',
          value: '{{variable}}'
        }]
        :
        this.props.fields.map(field => {
          return {
            name: field.toString(),
            value: field === 'Email' ? `{{${field}}}` : `{{${field},default=}}`
          };
        }),
      onChange: () => {
        if(!this.disposed && this.props.onChange)this.props.onChange();
      },
      onSave: (jsonFile, htmlFile) => {
        if(this.disposed)return;
        if (this.state.singleRowSave) {
          axios.get('/api/savedrows').then(({data}) => {
            const footer = data.find(row => row.rowJson.metadata.type === 'sticky-footer');
            if (footer) {
              this.setState({singleRowSave: false, showSingleRow: true, singleRowTemplate: JSON.parse(jsonFile)}, () => {
                window.BeePlugin.create(this.state.token, this.getConfig(this.props, true), (instance) => {
                  this._bee = instance;

                  const template = JSON.parse(jsonFile);
                  template.page.rows = [footer.rowJson];
                  this._bee.start(template);
                });
              });
            }
          });
        } else if (this.state.showSingleRow) {
          const pageJson = JSON.parse(jsonFile);
          const rowJson = pageJson.page.rows[0];
          // merge jsonFile into template
          axios.post('/api/beefreemerge', {
            source: this.state.singleRowTemplate,
            replace: [{
                "path": "$..rows[?(@.metadata.type=='sticky-footer')]",
                "value": rowJson
            }]
          }).then(({data}) => {
            if (data.json) {
              // save jsonFile/htmlFile to sticky-footer on server
              axios.post('/api/savedrows', {
                rowHtml: htmlFile,
                rowJson,
                pageJson
              }).then(() => {
                // reload template
                window.BeePlugin.create(this.state.token, this.getConfig(this.props), (instance) => {
                  this._bee = instance;

                  this._bee.start(data.json);

                  this.setState({showSingleRow: false, singleRowTemplate: null});
                });
              });
            } else {
              window.BeePlugin.create(this.state.token, this.getConfig(this.props), (instance) => {
                this._bee = instance;

                this._bee.start(this.state.singleRowTemplate);

                this.setState({showSingleRow: false, singleRowTemplate: null});
              });
            }
          });
        } else {
          let document;
          try{document=JSON.parse(jsonFile);}catch(error){
            clearTimeout(this._saveTimer);this._exportPending=false;
            const reject=this._savePromiseReject;this._savePromiseResolve=null;this._savePromiseReject=null;
            if(reject)reject(new Error('The email editor returned invalid content. Keep this draft open and retry.'));
            return;
          }
          this.props.update({rawText: {$set: JSON.stringify({
            html: htmlFile,
            json: document
          })}}, () => {
            clearTimeout(this._saveTimer);this._exportPending=false;
            const resolve=this._savePromiseResolve;
            this._savePromiseResolve=null;this._savePromiseReject=null;
            if(resolve)resolve();
          });
        }
      },
      onSaveRow: async (jsonFile, htmlFile, pageJSON) => {
        this._isSavingRow = true;

        try {
          await axios.post('/api/savedrows', {
            rowHtml: htmlFile,
            rowJson: JSON.parse(jsonFile),
            pageJson: JSON.parse(pageJSON)
          });

          if (this._saveRowComplete) {
            this._saveRowComplete();
            this._saveRowComplete = null;
          }
        } finally {
          this._isSavingRow = false;
        }
      },
      saveRows: !editSingleRow && !this.props.disableSavedRows,
      contentDialog: editSingleRow ? undefined : {
        saveRow: {
          handler: (function (resolve, reject, args) {
              this.setState({showMetadataModal: true, metadata: {name: ''}, metadataModalCallback: () => {
                this.setState({showMetadataModal: false}, () => resolve(this.state.metadata));
              }, metadataModalCancel: () => {
                  this.setState({showMetadataModal: false}, () => reject());
              }});
          }).bind(this)
        },
        onDeleteRow: {
          handler: function (resolve, reject, args) {
            axios.delete(`/api/savedrows/${args.row.metadata.rowId}`).then(() => {
              resolve(true);
            }).catch(e => {
              reject();
              throw e;
            });
          }
        },
        onEditRow: {
          handler: (function (resolve, reject, args) {
            this.setState({showMetadataModal: true, metadata: args.row.metadata, metadataModalCallback: () => {
              args.row.metadata.name = this.state.metadata.name;

              axios.patch(`/api/savedrows/${args.row.metadata.rowId}`, {
                rowJson: args.row
              }).then(() => {
                this.setState({showMetadataModal: false}, () => resolve(true));
              }).catch(e => {
                this.setState({showMetadataModal: false}, () => { reject(); throw e; });
              });
            }, metadataModalCancel: () => {
                this.setState({showMetadataModal: false}, () => reject());
            }});
          }).bind(this)
        },
        editSyncedRow: {
          label: 'Edit Sticky Footer',
          description: 'You can edit the sticky footer here. New templates will automatically receive the updated footer.',
          handler: (function (resolve, reject, args) {
            resolve(true);
            this.setState({singleRowSave: true}, () => {
              this._bee.save();
            });
          }).bind(this)
        }
      },
      rowsConfiguration: editSingleRow ? undefined : {
        emptyRows: true,
        defaultRows: true,
        externalContentURLs: this.props.disableSavedRows ? undefined : [{
          name: 'Saved Rows',
          value: 'saved-rows',
          handle: 'saved-rows',
          isLocal: true,
          behaviors: {
            canEdit: true,
            canDelete: true,
          },
        }, {
          name: 'Sticky Footer',
          value: 'sticky-footer',
          handle: 'sticky-footer',
          isLocal: true,
          behaviors: {
            canEditSyncedRows: false,
            canDeleteSyncedRows: false,
          },
        }]
      },
      hooks: editSingleRow ? undefined : {
        getRows: {
          handler: (resolve, reject, args) => {
            const loader = async () => {
              try {
                const data = (await axios.get('/api/savedrows')).data;

                resolve(data.filter(row => {
                  return ((args.handle === 'saved-rows') !== (row.rowJson.metadata.type === 'sticky-footer'));
                }).map(row => row.rowJson));
              } catch (e) {
                reject();
                throw e;
              }
            };

            if (this._isSavingRow) {
              this._saveRowComplete = loader;
            } else {
              return loader();
            }
          }
        }
      }
    };
  }

  async create(props) {
    if(props.readOnly){if(!this.disposed)this.setState({loading:false});return;}
    if(this.disposed || this._creating || this._bee || !(props.transactional || props.fields) || !props.data || !props.user)return;
    this._creating=true;
    if(this.state.loadError){const container=document.getElementById('bee-plugin-container');if(container)while(container.firstChild)container.removeChild(container.firstChild);}
    this.setState({loading:true,loadError:null});
    try {
      const sdk=await loadBeefreeSDK();
      if(this.disposed)return;
      const auth=await axios.get('/api/beefreeauth',{timeout:20000});
      if(this.disposed)return;
      const token=auth.data;
      await new Promise((resolve,reject)=>{
        let active=true;
        const timer=setTimeout(()=>{active=false;this._startReject=null;reject(new Error('The email editor did not start. Retry or keep this draft open.'));},20000);
        const done=()=>{active=false;clearTimeout(timer);this._startReject=null;};
        this._startReject=error=>{done();reject(error);};
        try {
          sdk.create(token,this.getConfig(props),instance=>{
            if(!active)return;
            if(this.disposed){done();reject(new Error('The editor closed'));return;}
            try {
              this._bee=instance;
              instance.start(JSON.parse(props.data.rawText).json);
              props.setSaveCB(()=>new Promise((saveResolve,saveReject)=>{
                if(this.disposed || !this._bee){saveReject(new Error('The email editor is unavailable'));return;}
                if(this._exportPending){saveReject(new Error('The previous editor export is still pending. Keep this window open.'));return;}
                this._exportPending=true;
                this._savePromiseResolve=saveResolve;this._savePromiseReject=saveReject;
                clearTimeout(this._saveTimer);
                this._saveTimer=setTimeout(()=>{
                  this._savePromiseResolve=null;this._savePromiseReject=null;
                  saveReject(new Error('The email editor has not confirmed this save. Keep this draft open and retry.'));
                },20000);
                try{this._bee.save();}catch(error){clearTimeout(this._saveTimer);this._exportPending=false;this._savePromiseResolve=null;this._savePromiseReject=null;saveReject(error);}
              }));
              done();resolve();
            }catch(error){this._bee=null;done();reject(error);}
          });
        }catch(error){done();reject(error);}
      });
      if(!this.disposed)this.setState({loading:false,token});
    }catch(error){
      this._bee=null;
      if(!this.disposed)this.setState({loading:false,loadError:'The email editor could not be opened. Your stored content is unchanged. Check your connection and retry.'});
    }finally{this._creating=false;}
  }

  saveRowClicked = () => {
    this._bee.save();
  }

  cancelSaveRowClicked = () => {
    window.BeePlugin.create(this.state.token, this.getConfig(this.props), (instance) => {
      this._bee = instance;

      this._bee.start(this.state.singleRowTemplate);

      this.setState({showSingleRow: false, singleRowTemplate: null});
    });
  }

  render() {
    const {nospace, readOnly, data, fullScreen} = this.props;

    let style = {
      height: 'calc(100vh - 52px)'
    };
    if (!fullScreen) {
      style = {height: 'calc(100vh - 8px)', minHeight: '500px'};
    }

    if (this.state.showSingleRow) {
      style = {
        position: 'fixed',
        top: '52px',
        left: 0,
        right: 0,
        bottom: 0,
        zIndex: 200,
      };
    }

    return (
      <div>
        {
          this.state.showSingleRow &&
            <div className="single-row-toolbar" style={{
              position: 'fixed',
              top: 0,
              left: 0,
              right: 0,
              height: '52px',
              zIndex: 250,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'flex-end',
              gap: '12px',
              paddingRight: '12px',
            }}>
              <LoaderButton
                text="Cancel"
                loadingText="Canceling..."
                onClick={this.cancelSaveRowClicked}
              />
              <LoaderButton
                bsStyle="primary"
                text="Save Footer"
                loadingText="Saving..."
                onClick={this.saveRowClicked}
              />
            </div>
        }
        <Modal bsSize="large" show={this.state.showMetadataModal} onHide={this.state.metadataModalCancel}>
          <Modal.Header>
            <Modal.Title>
              Save Row
            </Modal.Title>
          </Modal.Header>
          <Modal.Body>
            <FormControlLabel
              id="name"
              label="Name"
              obj={this.state.metadata}
              onChange={e => this.setState({metadata: {name: e.target.value}})}
            />
          </Modal.Body>
          <Modal.Footer>
            <Button onClick={this.state.metadataModalCallback} bsStyle="primary" disabled={!this.state.metadata.name}>Save</Button>
            <Button onClick={this.state.metadataModalCancel}>Cancel</Button>
          </Modal.Footer>
        </Modal>
        { !nospace &&
          <div className="space40"></div>
        }
        {
          this.state.loading &&
          <div className="text-center">
            { nospace &&
              <div className="space40"></div>
            }
            <LoaderIcon />
          </div>
        }
        {this.state.loadError && <div role="alert" className="alert alert-danger"><p>{this.state.loadError}</p><button type="button" className="btn btn-default" onClick={()=>this.create(this.props)}>Retry editor</button></div>}
        <div id="bee-plugin-container" style={style}>
          { readOnly &&
            <iframe title="template" sandbox="" srcDoc={JSON.parse(data.rawText).html} style={{width: '100%', height: '100%', border: 'none'}} />
          }
        </div>
      </div>
    );
  }
}
