import React, { Component } from "react";
import { Button, FormControl, MenuItem, Modal, Nav, NavItem } from "react-bootstrap";
import { Link } from "react-router-dom";
import axios from "axios";
import _ from "underscore";
import moment from "moment";
import Select2 from "../components/AlphabeticalSelect2";

import ConfirmDropdown from "../components/ConfirmDropdown";
import LoaderPanel from "../components/LoaderPanel";
import MenuNavbar from "../components/MenuNavbar";
import TitlePage from "../components/TitlePage";
import withLoadSave from "../components/LoadSave";
import { EDFormGroup, EDTableSection, EDTable, EDTableRow } from "../components/EDDOM";
import notify from "../utils/notify";

const tagFilterOptions = {placeholder: "Search automation tags", closeOnSelect: false};

function errorMessage(error, fallback) {
  const data = error && error.response && error.response.data;
  if (data) {
    return data.description || data.title || fallback;
  }
  return fallback;
}

function statusLabel(automation) {
  if (automation.archived) return 'Archived';
  if (automation.status === 'paused') {
    return 'Paused';
  }
  if (automation.status === 'published' || automation.published_at) {
    return 'Published';
  }
  return 'Draft';
}

class Automations extends Component {
  constructor(props) {
    super(props);

    this.state = {
      showNameModal: false,
      modalMode: 'create',
      automationId: null,
      name: '',
      isSaving: false,
      cloningId: null,
      showArchived: false,
      archiveTarget: null,
      archiving: false,
      restoringId: null,
      organisationTags: [],
      tagInput: '',
      filterTags: [],
    };
  }

  createClicked = () => {
    this.setState({
      showNameModal: true,
      modalMode: 'create',
      automationId: null,
      name: '',
      organisationTags: [],
      tagInput: '',
    });
  }

  componentDidMount() { this.mounted = true; }
  componentWillUnmount() { this.mounted = false; }

  renameClicked = automation => {
    this.setState({
      showNameModal: true,
      modalMode: 'rename',
      automationId: automation.id,
      name: automation.name,
      organisationTags: (automation.organisation_tags || []).slice(),
      tagInput: '',
    });
  }

  tagsClicked = automation => {
    this.renameClicked(automation);
    this.setState({modalMode: 'tags'});
  }

  addOrganisationTag = () => {
    const tag = this.state.tagInput.trim();
    if (tag && tag.length <= 100 && this.state.organisationTags.length < 100) {
      this.setState({organisationTags: Array.from(new Set(this.state.organisationTags.concat(tag))), tagInput: ''});
    }
  }

  openClicked = automation => {
    this.props.history.push('/automations/' + automation.id);
  }

  cloneClicked = async automation => {
    if (this.state.cloningId) return;
    this.setState({cloningId:automation.id});
    try {
      const result = await axios.post('/api/automations/' + automation.id + '/duplicate');
      if (!this.mounted) return;
      this.setState({cloningId:null});
      this.props.history.push('/automations/' + result.data.id);
    } catch (error) {
      if (!this.mounted) return;
      this.setState({cloningId:null});
      notify.show(errorMessage(error, 'Unable to clone automation'), 'error');
    }
  }

  closeNameModal = () => {
    if (this.state.isSaving) {
      return;
    }

    this.setState({
      showNameModal: false,
      automationId: null,
      name: '',
    });
  }

  nameChanged = event => {
    this.setState({name: event.target.value});
  }

  saveName = async event => {
    event.preventDefault();

    if (this.state.isSaving) return;
    const name = this.state.name.trim();
    if (!name) {
      return;
    }

    this.setState({isSaving: true});
    try {
      if (this.state.modalMode === 'create') {
        await axios.post('/api/automations', {name: name, organisation_tags: this.state.organisationTags});
      } else {
        await axios.patch('/api/automations/' + this.state.automationId, this.state.modalMode === 'tags' ? {organisation_tags: this.state.organisationTags} : {name: name});
      }

      this.setState({
        showNameModal: false,
        automationId: null,
        name: '',
      });
      await this.props.reload();
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to save automation'), 'error');
    } finally {
      this.setState({isSaving: false});
    }
  }

  deleteConfirmClicked = async automation => {
    try {
      await axios.delete('/api/automations/' + automation.id);
      await this.props.reload();
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to delete automation'), 'error');
    }
  }

  archiveConfirmed = async () => {
    if(this.state.archiving || !this.state.archiveTarget)return;
    this.setState({archiving:true});
    try {
      await axios.post('/api/automations/'+this.state.archiveTarget.id+'/archive');
      if(!this.mounted)return;
      this.setState({archiveTarget:null});
      await this.props.reload();
    } catch(error) {if(this.mounted)notify.show(errorMessage(error,'Unable to archive automation'),'error');}
    finally {if(this.mounted)this.setState({archiving:false});}
  }

  restoreClicked = async automation => {
    if(this.state.restoringId)return;
    this.setState({restoringId:automation.id});
    try {
      await axios.post('/api/automations/'+automation.id+'/restore');
      if(!this.mounted)return;
      await this.props.reload();
      if(this.mounted)this.setState({showArchived:false});
    } catch(error) {if(this.mounted)notify.show(errorMessage(error,'Unable to restore automation'),'error');}
    finally {if(this.mounted)this.setState({restoringId:null});}
  }

  renderNameModal() {
    const creating = this.state.modalMode === 'create';

    return (
      <Modal show={this.state.showNameModal}>
        <form onSubmit={this.saveName}>
          <Modal.Header>
            <Modal.Title>{creating ? 'Create Automation' : this.state.modalMode === 'tags' ? 'Edit automation tags' : 'Rename Automation'}</Modal.Title>
          </Modal.Header>
          <Modal.Body>
            {this.state.modalMode !== 'tags' && <EDFormGroup space>
              <label htmlFor="name">Name</label>
              {' '}
              <FormControl
                id="name"
                autoFocus
                value={this.state.name}
                onChange={this.nameChanged}
                required={true}
              />
            </EDFormGroup>}
            {(creating || this.state.modalMode === 'tags') && <div>
              <label htmlFor="automation-organisation-tag">Automation tags</label>
              <p>Organise automations. These tags do not change contacts or send emails.</p>
              <FormControl id="automation-organisation-tag" value={this.state.tagInput} maxLength={100}
                list="automation-organisation-tag-options" placeholder="Select or create tag"
                onChange={event => this.setState({tagInput: event.target.value})}
                onKeyDown={event => {if (event.key === 'Enter') {event.preventDefault(); this.addOrganisationTag();}}} />
              <datalist id="automation-organisation-tag-options">
                {Array.from(new Set((this.props.data || []).reduce((tags, item) => tags.concat(item.organisation_tags || []), [])))
                  .sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase())).map(tag => <option key={tag} value={tag} />)}
              </datalist>
              <Button type="button" disabled={!this.state.tagInput.trim() || this.state.organisationTags.length >= 100} onClick={this.addOrganisationTag}>Add tag</Button>
              <ul className="list-inline color_tag" style={{marginTop: 12}}>
                {this.state.organisationTags.slice().sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase())).map(tag => <li key={tag}>
                  <button type="button" className="gray_tag" aria-label={'Remove automation tag ' + tag}
                    onClick={() => this.setState({organisationTags: this.state.organisationTags.filter(value => value !== tag)})}>{tag} ×</button>
                </li>)}
              </ul>
              {!!this.state.tagInput.trim() && <p className="help-block">Choose Add tag before saving.</p>}
            </div>}
          </Modal.Body>
          <Modal.Footer>
            <Button
              type="submit"
              bsStyle="primary"
              disabled={this.state.isSaving || !this.state.name.trim() || !!this.state.tagInput.trim()}
            >
              {this.state.isSaving ? 'Saving...' : 'Save'}
            </Button>
            <Button onClick={this.closeNameModal} disabled={this.state.isSaving}>Cancel</Button>
          </Modal.Footer>
        </form>
      </Modal>
    );
  }

  render() {
    let minWidth = '600px';
    let maxWidth = '1024px';
    const all=this.props.data || [], archived=all.filter(automation=>automation.archived);
    const current=all.filter(automation=>!automation.archived);
    const automations=(this.state.showArchived?archived:current).filter(automation => this.state.filterTags.every(tag => (automation.organisation_tags || []).includes(tag)));
    const tags=Array.from(new Set(all.reduce((values, automation) => values.concat(automation.organisation_tags || []), [])))
      .sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()));

    return (
      <MenuNavbar {...this.props}>
        <TitlePage title="Automations" button={
          <Button bsStyle="primary" onClick={this.createClicked}>Create New Automation</Button>
        } />
        <LoaderPanel isLoading={this.props.isLoading}>
          <Nav bsStyle="tabs" activeKey={this.state.showArchived?'archived':'current'} role="tablist" aria-label="Automation lists"
            onSelect={key=>this.setState({showArchived:key==='archived'})}>
            <NavItem eventKey="current" role="tab" aria-selected={!this.state.showArchived}>Automations ({current.length})</NavItem>
            <NavItem eventKey="archived" role="tab" aria-selected={this.state.showArchived}>Archived ({archived.length})</NavItem>
          </Nav>
          <div className="form-group" style={{marginTop: 16}}>
            <label htmlFor="automation-tag-filter">Filter by automation tags</label>
            <Select2 multiple id="automation-tag-filter" value={this.state.filterTags}
              data={tags.map(tag => ({id: tag, text: tag}))} options={tagFilterOptions} style={{width: '100%'}}
              onChange={event => this.setState({filterTags: Array.from(event.target.options).filter(option => option.selected).map(option => option.value)})} />
            <p className="help-block">Search and select tags. Automations must match all selected tags.</p>
            {!!this.state.filterTags.length && <div><p>Matching all: {this.state.filterTags.join(', ')}</p>
              <Button onClick={() => this.setState({filterTags: []})}>Clear tag filter</Button></div>}
            {!tags.length && <p className="help-block">Use an automation’s Actions menu to add organisation tags.</p>}
          </div>
          <EDTableSection className="contact drop-blue">
            {
              automations.length ?
                <EDTable className="growing-margin-left" minWidth={minWidth} maxWidth={maxWidth}>
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Status</th>
                      <th>Currently enrolled</th>
                      <th>Modified</th>
                      <th></th>
                    </tr>
                  </thead>
                  {
                    _.map(automations, (automation, index) =>
                      <EDTableRow key={automation.id} index={index}>
                        <td>
                          <ul className="list-inline first-tr">
                            <li>
                              <h4 style={{whiteSpace: 'nowrap'}}>
                                <Link to={'/automations/' + automation.id}>
                                  {automation.name}
                                </Link>
                              </h4>
                            </li>
                          </ul>
                          <ul className="list-inline color_tag" aria-label="Automation tags">
                            {(automation.organisation_tags || []).slice().sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase())).map(tag => <li key={tag}><span className="gray_tag">{tag}</span></li>)}
                          </ul>
                        </td>
                        <td>
                          <h4 style={{whiteSpace: 'nowrap'}}>
                            {statusLabel(automation)}
                          </h4>
                        </td>
                        <td><h4>{Number(automation.active_enrolled_count || 0).toLocaleString()}</h4></td>
                        <td>
                          <h4 style={{whiteSpace: 'nowrap'}}>
                            {automation.modified ? moment(automation.modified).format('lll') : ''}
                          </h4>
                        </td>
                        <td style={{minWidth:'112px'}} className="last-cell">
                          <ConfirmDropdown
                            id={automation.id + '-split'}
                            text="Actions"
                            menu={automation.can_delete ? 'Delete' : null}
                            extra={true}
                            title="Delete Automation Confirmation"
                            prompt={`Are you sure you wish to delete '${automation.name}'?`}
                            onConfirm={this.deleteConfirmClicked.bind(this, automation)}
                          >
                            {!automation.archived && <MenuItem onClick={()=>this.setState({archiveTarget:automation})}>Archive automation</MenuItem>}
                            <MenuItem disabled={!!this.state.cloningId} onClick={this.cloneClicked.bind(this, automation)}>{this.state.cloningId === automation.id ? 'Cloning...' : 'Clone automation'}</MenuItem>
                            {!automation.archived && <MenuItem onClick={() => this.tagsClicked(automation)}>Edit tags</MenuItem>}
                            <MenuItem onClick={this.openClicked.bind(this, automation)}>Open</MenuItem>
                            {!automation.archived && <MenuItem onClick={this.renameClicked.bind(this, automation)}>Rename</MenuItem>}
                            {automation.archived && <MenuItem disabled={!!this.state.restoringId} onClick={()=>this.restoreClicked(automation)}>Restore automation</MenuItem>}
                          </ConfirmDropdown>
                        </td>
                      </EDTableRow>
                    )
                  }
                </EDTable>
              :
                <div className="text-center space-top-sm">
                  <h4>{this.state.filterTags.length ? 'No automations match all selected tags.' : this.state.showArchived?'No archived automations.':'No automations in this list.'}</h4>
                </div>
            }
          </EDTableSection>
        </LoaderPanel>
        {this.renderNameModal()}
        <Modal show={!!this.state.archiveTarget} aria-labelledby="automation-archive-title" onHide={()=>!this.state.archiving && this.setState({archiveTarget:null})}>
          <Modal.Header><Modal.Title id="automation-archive-title">Archive automation</Modal.Title></Modal.Header>
          <Modal.Body><p>Archive “{this.state.archiveTarget && this.state.archiveTarget.name}”?</p>
            <p>This pauses a published automation and blocks new enrolments. Emails and activity history are retained in the Archived tab.</p>
            <p>Restoring a previously published automation leaves it paused until you deliberately resume it.</p>
          </Modal.Body>
          <Modal.Footer><Button disabled={this.state.archiving} onClick={()=>this.setState({archiveTarget:null})}>Cancel</Button>
            <Button bsStyle="primary" disabled={this.state.archiving} onClick={this.archiveConfirmed}>{this.state.archiving?'Archiving…':'Archive automation'}</Button></Modal.Footer>
        </Modal>
      </MenuNavbar>
    );
  }
}

export default withLoadSave({
  extend: Automations,
  initial: [],
  get: async () => {
    try {
      return _.sortBy((await axios.get('/api/automations?archived=all')).data, automation => automation.name.toLowerCase());
    } catch (error) {
      notify.show(errorMessage(error, 'Unable to load automations'), 'error');
      return [];
    }
  },
});
