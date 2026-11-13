import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import {MemoryRouter} from 'react-router-dom';
import axios from 'axios';
import Automations from './Automations';
jest.mock('react-select2-wrapper', () => props => <select id={props.id} multiple value={props.value} onChange={props.onChange}>{props.data.map(option => <option key={option.id} value={option.id}>{option.text}</option>)}</select>);
jest.mock('axios', () => ({patch: jest.fn(), post: jest.fn()}));
jest.mock('../components/LoadSave', () => options => options.extend);
jest.mock('../components/MenuNavbar', () => ({children}) => <div>{children}</div>);
let root, page, props;
beforeEach(() => {
  root=document.createElement('div'); document.body.appendChild(root);
  props={data:[{id:'both',name:'Both tags',organisation_tags:['scorecard','nurture']},
    {id:'one',name:'One tag',organisation_tags:['nurture']},{id:'none',name:'Untagged'}], reload:jest.fn(() => Promise.resolve())};
  ReactDOM.render(<MemoryRouter><Automations ref={value => {page=value;}} {...props}/></MemoryRouter>,root);
  axios.patch.mockReset(); axios.patch.mockReturnValue(Promise.resolve({data:{}}));
});
afterEach(() => {ReactDOM.unmountComponentAtNode(root); root.remove();});
it('matches all tags and restores untagged automations when cleared', () => {
  page.setState({filterTags:['nurture','scorecard']});
  expect(root.textContent).toContain('Both tags'); expect(root.textContent).not.toContain('One tag');
  expect(root.textContent).not.toContain('Untagged');
  TestUtils.Simulate.click(Array.from(root.querySelectorAll('button')).find(button => button.textContent==='Clear tag filter'));
  expect(root.textContent).toContain('Untagged'); expect(root.textContent).toContain('One tag');
  page.setState({filterTags:['missing']});expect(root.textContent).toContain('No automations match all selected tags.');
});
it('saves only organisation metadata when editing tags and displays sorted choices', async () => {
  expect(Array.from(root.querySelectorAll('#automation-tag-filter option')).map(option=>option.textContent)).toEqual(['nurture','scorecard']);
  page.tagsClicked(props.data[0]); page.setState({tagInput:'follow-up'}); page.addOrganisationTag();
  await page.saveName({preventDefault:jest.fn()});
  expect(axios.patch).toHaveBeenCalledWith('/api/automations/both', {organisation_tags:['scorecard','nurture','follow-up']});
  expect(props.reload).toHaveBeenCalledTimes(1);
});

it('shows current enrolments separately from historical admissions', () => {
 props.data[0].active_enrolled_count=12; props.data[0].enrolled_count=999;
 ReactDOM.render(<MemoryRouter><Automations {...props}/></MemoryRouter>,root);
 expect(root.textContent).toContain('Currently enrolled');
 const row=Array.from(root.querySelectorAll('tr')).find(row=>row.textContent.includes('Both tags'));
 expect(row.children[2].textContent).toBe('12');
 expect(row.textContent).not.toContain('999');
});
