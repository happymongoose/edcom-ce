import AlphabeticalSelect from '../components/AlphabeticalSelect';
import React, { Component } from "react";
import { Button, FormControl, Table } from "react-bootstrap";
import axios from "axios";
import moment from "moment";
import qs from 'qs';
import {Link} from 'react-router-dom';
import LoaderPanel from "../components/LoaderPanel";
import LoaderButton from "../components/LoaderButton";
import MenuNavbar from "../components/MenuNavbar";
import TitlePage from "../components/TitlePage";
import { EDTableSection } from "../components/EDDOM";
import notify from "../utils/notify";
import { automationImpersonatedHref } from "./Automation";

function errorMessage(error, fallback) {
  const data = error && error.response && error.response.data;
  if (data) {
    return data.description || data.title || fallback;
  }
  return fallback;
}

export default class ContactsAll extends Component {
  constructor(props){
    super(props);
    if(props.workspacePreview && props.location){
      const query=qs.parse((props.location.search || '').replace(/^\?/,''));
      const page=Math.max(1,Math.min(100000,parseInt(query.page,10) || 1));
      const search=typeof query.search==='string'?query.search.slice(0,255):'';
      this.restoreScroll=Math.max(0,Math.min(100000,parseInt(query.scroll,10)||0));
      this.state={...this.state,page,search,appliedSearch:search,sort:['email','name','added'].includes(query.sort)?query.sort:'email',restriction:['all','unsubscribed','complained','bounced','excluded'].includes(query.restriction)?query.restriction:'all'};
    }
  }
  state = {
    sort:"email",
    restriction:"all",
    contacts: [],
    page: 1,
    pageSize: 50,
    total: 0,
    totalPages: 1,
    search: "",
    appliedSearch: "",
    isLoading: false,
    hasSearched: false,
  }

  componentDidMount() {
    if (!this.props.embedded) this.reload();
  }

  rememberList = () => {
    if(this.props.workspacePreview && this.props.history){
      this.props.history.replace('/contacts/all?'+qs.stringify({page:this.state.page,search:this.state.appliedSearch,sort:this.state.sort,restriction:this.state.restriction}));
    }
  };

  componentWillReceiveProps(next){
    if(next.workspacePreview && next.location && next.location.search!==this.props.location.search){
      const query=qs.parse((next.location.search || '').replace(/^\?/,''));
      const search=typeof query.search==='string'?query.search.slice(0,255):'';
      const values={page:Math.max(1,Math.min(100000,parseInt(query.page,10)||1)),search,appliedSearch:search,sort:['email','name','added'].includes(query.sort)?query.sort:'email',restriction:['all','unsubscribed','complained','bounced','excluded'].includes(query.restriction)?query.restriction:'all'};
      if(['page','appliedSearch','sort','restriction'].some(key=>values[key]!==this.state[key]))this.setState(values,this.reload);
    }
  }

  componentWillUnmount() { this.request = (this.request || 0) + 1; }

  componentDidUpdate(previousProps, previousState) {
    if (previousState.hasSearched !== this.state.hasSearched && this.props.onResultsVisibilityChange) {
      this.props.onResultsVisibilityChange(this.state.hasSearched);
    }
  }

  clearSearch = () => {
    this.request = (this.request || 0) + 1;
    this.setState({search: '', appliedSearch: '', contacts: [], page: 1, total: 0, totalPages: 1,
      hasSearched: false, isLoading: false});
  }

  contactHref(email) {
    const returnPath=this.props.workspacePreview?'/contacts/all?'+qs.stringify({page:this.state.page,search:this.state.appliedSearch,sort:this.state.sort,restriction:this.state.restriction,scroll:Math.round(window.scrollY || 0)}):'';
    return automationImpersonatedHref(
      "/contacts/editcontact?id=" + encodeURIComponent(email)+(returnPath?'&return='+encodeURIComponent(returnPath):''),
      this.props.loggedInImpersonate
    );
  }

  reload = async () => {
    const request = this.request = (this.request || 0) + 1;
    this.setState({isLoading: true});
    try {
      const data = (await axios.get("/api/contacts", {
        params: {
          page: this.state.page,
          page_size: this.state.pageSize,
          search: this.state.appliedSearch,
          ...((this.props.embedded || this.props.workspacePreview) ? {include_unlisted: true} : {}),
          ...(this.props.workspacePreview ? {include_status:true,sort:this.state.sort,restriction:this.state.restriction} : {}),
        },
      })).data;
      if (request !== this.request) return;
      this.setState({
        hasSearched: true,
        contacts: data.contacts || [],
        page: data.page || 1,
        pageSize: data.page_size || 50,
        total: data.total || 0,
        totalPages: data.total_pages || 1,
      },()=>{if(this.restoreScroll){window.scrollTo(0,this.restoreScroll);this.restoreScroll=0;}});
    } catch (error) {
      if (request !== this.request) return;
      this.setState({hasSearched: false});
      notify.show(errorMessage(error, "Unable to load contacts"), "error");
    } finally {
      if (request === this.request) this.setState({isLoading: false});
    }
  }

  searchChange = event => {
    this.setState({search: event.target.value});
  }

  submitSearch = event => {
    event.preventDefault();
    if (this.props.embedded && !this.state.search.trim()) return;
    this.setState({appliedSearch: this.state.search.trim(), page: 1}, ()=>{this.rememberList();this.reload();});
  }

  pageChange = page => {
    this.setState({page: page}, ()=>{this.rememberList();this.reload();});
  }

  renderRows() {
    if (!this.state.contacts.length) {
      return (
        <tr>
          <td colSpan={4} className="text-center">No contacts match this search.</td>
        </tr>
      );
    }
    return this.state.contacts.map(contact => (
      <tr key={contact.contact_id || contact.email}>
        <td>
          {this.props.workspacePreview?<Link to={this.contactHref(contact.email)}>{contact.email}</Link>:<a href={this.contactHref(contact.email)}>{contact.email}</a>}
        </td>
        <td>{contact.name || ''}</td>
        {this.props.workspacePreview && <td>{contact.sending_status ? contact.sending_status.label : 'Status unavailable'}</td>}
        {!this.props.workspacePreview && <td>{contact.contact_id}</td>}
        <td>{contact.added ? moment(contact.added).format("lll") : ""}</td>
      </tr>
    ));
  }

  renderSearch() {
    return (
        <EDTableSection className="white-table-section">
          <LoaderPanel isLoading={this.state.isLoading}>
            {this.props.embedded && <h4>Find a contact across all lists</h4>}
            <form className={this.props.workspacePreview?"ed-list-toolbar":"form-inline"} onSubmit={this.submitSearch} style={{marginBottom: "14px"}}>
              <FormControl
                type="search"
                aria-label="Search contacts by email or name"
                value={this.state.search}
                onChange={this.searchChange}
                placeholder="Search by email or name"
                style={{width: "280px"}}
              />
              {this.props.workspacePreview && <label>Sending restriction<AlphabeticalSelect aria-label="Sending restriction" className="form-control" value={this.state.restriction} onChange={e=>this.setState({restriction:e.target.value,page:1},()=>{this.rememberList();this.reload();})}>{[['all','All people'],['unsubscribed','Unsubscribed'],['complained','Complaint recorded'],['bounced','Hard bounce recorded'],['excluded','Excluded from sending']].map(([id,name])=><option key={id} value={id}>{name}</option>)}</AlphabeticalSelect></label>}
              {this.props.workspacePreview && <label>Sort<AlphabeticalSelect aria-label="Sort" className="form-control" value={this.state.sort} onChange={e=>this.setState({sort:e.target.value,page:1},()=>{this.rememberList();this.reload();})}><option value="email">Email A–Z</option><option value="name">Name A–Z</option><option value="added">Recently added</option></AlphabeticalSelect></label>}
              {" "}
              <LoaderButton
                type="submit"
                bsStyle="default"
                text="Search"
                loadingText="Searching..."
                isLoading={this.state.isLoading}
                disabled={this.props.embedded && !this.state.search.trim()}
              />
              {this.props.embedded && this.state.hasSearched && <Button type="button" onClick={this.clearSearch} style={{marginLeft: '8px'}}>Back to lists</Button>}
            </form>
            {this.state.hasSearched && <div>
            <p>
              Showing {this.state.total ? (((this.state.page - 1) * this.state.pageSize) + 1) : 0}
              -
              {Math.min(this.state.page * this.state.pageSize, this.state.total)}
              {' '}of {this.state.total} contacts
            </p>
            <Table className="space15 log-table" responsive>
              <thead>
                <tr>
                  <th>Email</th>
                  <th>Name</th>
                  {this.props.workspacePreview && <th>Sending status</th>}
                  {!this.props.workspacePreview && <th>Contact ID</th>}
                  <th>Added</th>
                </tr>
              </thead>
              <tbody>{this.renderRows()}</tbody>
            </Table>
            {
              this.state.totalPages > 1 ?
                <div className="flex-items space-between">
                  <Button
                    disabled={this.state.page <= 1}
                    onClick={this.pageChange.bind(this, this.state.page - 1)}
                  >
                    Previous
                  </Button>
                  <span>Page {this.state.page} of {this.state.totalPages}</span>
                  <Button
                    disabled={this.state.page >= this.state.totalPages}
                    onClick={this.pageChange.bind(this, this.state.page + 1)}
                  >
                    Next
                  </Button>
                </div>
              :
                null
            }
            </div>}
          </LoaderPanel>
        </EDTableSection>
    );
  }

  render() {
    if (this.props.embedded) return this.renderSearch();
    return (
      <MenuNavbar {...this.props}>
        <TitlePage title={this.props.workspacePreview?'People':'All Contacts'} />
        {this.renderSearch()}
      </MenuNavbar>
    );
  }
}
