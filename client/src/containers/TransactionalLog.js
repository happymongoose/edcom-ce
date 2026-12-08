import React, { Component } from "react";
import { Nav, NavItem, Button, FormControl } from "react-bootstrap";
import axios from "axios";
import LoaderPanel from "../components/LoaderPanel";
import TitlePage from "../components/TitlePage";
import MenuNavbar from "../components/MenuNavbar";
import { EDTableSection, EDTabs } from "../components/EDDOM";
import notify from "../utils/notify";
import { serializeDatetimeFilterValue } from "../utils/transactionalLog";
import TransactionalLogMessages from "../components/TransactionalLogMessages";

import "./TransactionalLog.css";

export default class TransactionalLog extends Component {
  constructor(props) {
    super(props);
    this.reloadRequest = 0;
    this.state = {
      isLoading: false,
      data: null,
      page: 1,
      search: "",
      start: "",
      end: "",
      source: "",
      error: false
    };
  }

  logTitle() { return this.props.logKind ? ({broadcast:'Broadcast',automation:'Automation',funnel:'Funnel'}[this.props.logKind] + ' Log') : 'Transactional Log'; }
  endpoint() { return this.props.logKind ? '/api/message-logs/'+this.props.logKind : '/api/transactional/log'; }

  async reload() {
    const requestId = ++this.reloadRequest;
    const start=serializeDatetimeFilterValue(this.state.start),end=serializeDatetimeFilterValue(this.state.end);
    if(start && end && Date.parse(start)>Date.parse(end)) {
      this.setState({isLoading:false,data:null,error:'The From date/time must be before the To date/time.'});
      return;
    }
    this.setState({isLoading: true,error:false});
    try {
      var data = await axios.get(this.endpoint(), {
        params: {
          page: this.state.page,
          search: this.state.search,
          source: this.state.source,
          start: serializeDatetimeFilterValue(this.state.start),
          end: serializeDatetimeFilterValue(this.state.end)
        }
      });
      if (requestId === this.reloadRequest) {
        this.setState({data: data.data});
      }
    } catch (error) {
      if (requestId === this.reloadRequest) {
        this.setState({data:null,error:true});
        notify.show('Unable to load the '+this.logTitle().toLowerCase(), 'error');
      }
    } finally {
      if (requestId === this.reloadRequest) {
        this.setState({isLoading: false});
      }
    }
  }

  previous = () => {
    if (this.state.page <= 1) return;
    this.setState({page: this.state.page - 1}, () => this.reload());
  }

  next = () => {
    if (this.state.page >= this.maxPage()) return;
    this.setState({page: this.state.page + 1}, () => this.reload());
  }

  componentDidMount() {
    this.reload();
  }

  updatePage = e => {
    const num = parseInt(e.target.value, 10);
    if (isNaN(num)) return;
    if (num < 1) return;
    if (num > this.maxPage()) return;
    this.setState({page: num}, () => this.reload());
  }

  updateSearch = e => {
    this.setState({search: e.target.value, page: 1}, () => this.reload());
  }

  updateStart = e => {
    this.setState({start: e.target.value, page: 1}, () => this.reload());
  }

  updateEnd = e => {
    this.setState({end: e.target.value, page: 1}, () => this.reload());
  }

  clearFilters = () => {
    this.setState({search: '', start: '', end: '', source:'', page: 1}, () => this.reload());
  }

  switchView = url => {
    this.props.history.push(url);
  }

  exportClicked = async () => {
    try {
      await axios.post(this.endpoint()+'/export',null,{params:this.props.logKind ? {
        search:this.state.search,source:this.state.source,start:serializeDatetimeFilterValue(this.state.start),end:serializeDatetimeFilterValue(this.state.end)
      } : {}});
    } catch(e) { notify.show('Unable to export the log','error');return; }

    notify.show('Download your export file from the Data Exports page', "success");
  }

  maxPage = () => {
    if (!this.state.data || !this.state.data.total) return 1;
    return Math.ceil(this.state.data.total / this.state.data.page_size);
  }

  render() {
    return (
      <MenuNavbar {...this.props}>
        <TitlePage title={this.logTitle()}
          button={
            <Button bsStyle="primary" onClick={this.exportClicked}>Export to CSV</Button>
          }
          tabs={
            <EDTabs>
              {this.props.logKind ? <Nav className="nav-tabs space15" activeKey={this.props.logKind}>
                {[['broadcast','Broadcast','/broadcasts/log'],['automation','Automation','/automations/log'],['funnel','Funnel','/funnels/log'],['transactional','Transactional','/transactional/log']].map(item=><NavItem key={item[0]} eventKey={item[0]} onClick={()=>this.switchView(item[2])}>{item[1]} log</NavItem>)}
              </Nav> : <Nav className="nav-tabs space15" activeKey="3">
                <NavItem eventKey="1" onClick={this.switchView.bind(null, '/transactional')}>Dashboard</NavItem>
                <NavItem eventKey="2" onClick={this.switchView.bind(null, '/transactional/templates')}>Templates</NavItem>
                <NavItem eventKey="3" disabled>Log</NavItem>
                <NavItem eventKey="4" onClick={this.switchView.bind(null, '/transactional/settings')}>Settings</NavItem>
              </Nav>}
            </EDTabs>
          }
        />
        <EDTableSection className="white-table-section">
            <div className="log-toolbar">
              {this.props.logKind && <div className="log-search-field"><label className="control-label" htmlFor="message-log-source">Campaign or sequence</label>
                <FormControl id="message-log-source" componentClass="select" value={this.state.source} onChange={e=>this.setState({source:e.target.value,page:1},()=>this.reload())}>
                  <option value="">All campaigns or sequences</option>{((this.state.data || {}).sources || []).map(s=><option key={s.id} value={s.id}>{s.name}</option>)}
                </FormControl></div>}
              <div className="log-search-field">
                <label className="control-label">Search</label>
                <FormControl
                  type="text"
                  value={this.state.search}
                  placeholder={this.props.logKind ? 'Search by email, subject, or sequence' : 'Search by to, from, or subject'}
                  onChange={this.updateSearch}
                />
              </div>
              <div className="log-date-field">
                <label className="control-label">From</label>
                <FormControl
                  type="datetime-local"
                  value={this.state.start}
                  onChange={this.updateStart}
                  placeholder="YYYY-MM-DD HH:MM"
                />
              </div>
              <div className="log-date-field">
                <label className="control-label">To</label>
                <FormControl
                  type="datetime-local"
                  value={this.state.end}
                  onChange={this.updateEnd}
                  placeholder="YYYY-MM-DD HH:MM"
                />
              </div>
              <Button className="log-clear-button" onClick={this.clearFilters} disabled={!this.state.search && !this.state.start && !this.state.end && !this.state.source}>Clear</Button>
            </div>
          <LoaderPanel isLoading={this.state.isLoading}>
          {
            this.state.error ? <div role="alert"><p>{typeof this.state.error==='string' ? this.state.error : 'The log could not be loaded. Delivery status is unavailable.'}</p><Button onClick={()=>this.reload()}>Retry</Button></div> : (this.state.data && this.state.data.records && this.state.data.records.length) ?
              <div>
                <TransactionalLogMessages records={this.state.data.records} title={this.props.logKind ? this.logTitle().replace(' Log','')+' message details' : undefined} />
                {
                  this.maxPage() > 1 &&
                  <div className="form-inline space-bottom" style={{display: 'flex', gap: '16px', alignItems: 'center'}}>
                    <Button style={{width: '120px'}} onClick={this.previous} disabled={this.state.page <= 1}>Previous</Button>
                    <span>
                      Page{' '}
                      <FormControl
                        className="table-page-input"
                        type="number"
                        min={1}
                        max={this.maxPage()}
                        step="1"
                        value={this.state.page}
                        onChange={this.updatePage}
                        style={{width: '75px', textAlign: 'right'}}
                      />
                      {' '}of {this.maxPage()}
                    </span>
                    <Button style={{width: '120px'}} onClick={this.next} disabled={this.state.page >= this.maxPage()}>Next</Button>
                  </div>
                }
              </div>
              :
              <div className="text-center space-top-sm">
                <h4>{this.state.search.trim() || this.state.start || this.state.end || this.state.source ? 'No messages matched your filters.' : 'No messages found.'}</h4>
                <h5>{this.state.search.trim() || this.state.start || this.state.end || this.state.source ? 'Try a different email address, subject, sequence, or date/time range.' : 'Recorded messages will appear here.'}</h5>
              </div>
          }
          </LoaderPanel>
        </EDTableSection>
      </MenuNavbar>
    );
  }
}
