import adminOnly from '../components/AdminOnly';
import React, { Component } from "react";
import { sendGA4Event } from "../utils/tracking";
import axios from "axios";
import LoaderPanel from "../components/LoaderPanel";
import LoaderButton from "../components/LoaderButton";
import withLoadSave from "../components/LoadSave";
import { FormControlLabel } from "../components/FormControls";
import SaveNavbar from "../components/SaveNavbar";
import { EDFormSection, EDFormBox } from "../components/EDDOM";
import getvalue from "../utils/getvalue";

class DomainThrottle extends Component {
  handleChange = event => {
    const id = event.target.id;
    const value = getvalue(event);
    this.props.update({[id]: {$set: ['minlimit', 'hourlimit', 'daylimit'].includes(id) && value === '' ? null : value}})
  }

  handleSubmit = async event => {
    var isclose = this.props.formClose(event);

    await this.props.save();

    if (isclose) {
      this.goBack();
    }
  }

  handleSave = async () => {
    await this.props.save();
  }

  goBack = () => {
    this.props.history.push("/domainthrottles");
  }

  navbarButtons = () => {
    return (
      <LoaderButton
        id="domain-group-buttons-dropdown"
        text="Save and Close"
        loadingText="Saving..."
        className="green"
        disabled={this.props.isSaving}
        onClick={(e) => {
          sendGA4Event('Domain Throttles', 'Saved Domain Throttle', 'Save a Domain Throttle');
          return this.props.formSubmit(true, e);
        }}
        splitItems={[
          { text: 'Save', onClick: () => { sendGA4Event('Domain Throttles', 'Saved Domain Throttle', 'Save a Domain Throttle'); return this.props.formSubmit(); } },
          { text: 'Cancel', onClick: this.goBack }
        ]}
      />
    )
  }

  render() {
    const caps = {...this.props.data};
    ['minlimit', 'hourlimit', 'daylimit'].forEach(key => {
      if (caps[key] == null) caps[key] = '';
    });
    return (
      <LoaderPanel isLoading={this.props.isLoading}>
        <SaveNavbar isAdmin={true} title={this.props.id === 'new'?'Create Domain Throttle':'Edit Domain Throttle'}
          isSaving={this.props.isSaving} onBack={this.goBack} buttons={this.navbarButtons()} id={this.props.id}>
          <EDFormSection onSubmit={this.handleSubmit} formRef={this.props.formRef}>
            <div style={{ textAlign: 'center', padding: '10px', fontWeight: '500'}}>
                Daily domain counters reset at 07:00 UTC. Minute and hour counters reset at UTC minute and hour boundaries.
            </div>
            <br/>
            <EDFormBox>
              <p>These shared limits combine marketing emails from every customer and every sending route, including broadcasts, legacy funnels and automations. Transactional emails bypass these limits and still respect receiving-server backoff.</p>
              <FormControlLabel
                id="domains"
                label="Receiving Domains"
                obj={this.props.data}
                componentClass="textarea"
                rows="4"
                onChange={this.handleChange}
                help="Wildcards accepted. Example: yahoo.* (do not use @)"
                required={true}
                space
              />
              <FormControlLabel
                id="minlimit"
                label="Limit per Minute"
                obj={caps}
                type="number"
                min="0"
                onChange={this.handleChange}
                space
                style={{width:'100px'}}
                help={this.props.data.minlimit === 0 ? 'Warning: a value of 0 stops marketing emails to these domains.' : 'Leave blank for unlimited.'}
              />
              <FormControlLabel
                id="hourlimit"
                label="Limit per Hour"
                obj={caps}
                type="number"
                min="0"
                onChange={this.handleChange}
                space
                style={{width:'100px'}}
                help={this.props.data.hourlimit === 0 ? 'Warning: a value of 0 stops marketing emails to these domains.' : 'Leave blank for unlimited.'}
              />
              <FormControlLabel
                id="daylimit"
                label="Limit per Day"
                obj={caps}
                type="number"
                min="0"
                onChange={this.handleChange}
                space
                style={{width:'100px'}}
                help={this.props.data.daylimit === 0 ? 'Warning: a value of 0 stops marketing emails to these domains.' : 'Leave blank for unlimited.'}
              />
            </EDFormBox>
          </EDFormSection>
        </SaveNavbar>
      </LoaderPanel>
    );
  }
}

export default adminOnly(withLoadSave({
  extend: DomainThrottle,
  initial: { domains: '*', minlimit: null, hourlimit: null, daylimit: null, active: true },
  get: async ({id}) => (await axios.get('/api/domainthrottles/' + id)).data,
  post: ({data}) => axios.post('/api/domainthrottles', data),
  patch: ({id, data}) => axios.patch('/api/domainthrottles/' + id, data),
}));
