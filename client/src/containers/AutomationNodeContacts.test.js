import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import Automation from './Automation';
import AutomationWorkflowEditor from './AutomationWorkflowEditor';

jest.mock('../components/LoadSave', () => options => options.extend);

it('links occupied and empty graph nodes to their stable live IDs without opening an editor', () => {
  const root = document.createElement('div'); document.body.appendChild(root);
  const nodes = [
    {id: 'wait/live', type: 'wait_duration', label: 'Wait', duration: {days: 1}},
    {id: 'exit-live', type: 'exit', label: 'Exit'},
  ];
  const page = new Automation({id: 'owned', loggedInImpersonate: 'customer',
    data: {draft: {nodes: nodes.slice().reverse()}, published: {nodes}},
    enrolmentsData: {summary: {nodes: {'wait/live': 2}}}});
  const update = jest.fn();
  try {
    ReactDOM.render(<AutomationWorkflowEditor workspacePreview nodes={nodes} publishedNodes={nodes}
      update={update} nodeContactCount={node => node.id === 'wait/live' ? 2 : 0}
      renderNodeContactCount={page.renderNodeContactCount.bind(page)} />, root);
    const links = Array.from(root.querySelectorAll('a[aria-label^="View live contacts"]'));
    expect(links.map(link => link.textContent)).toEqual(['2 live contacts', '0 live contacts']);
    links.forEach((link, index) => {
      expect(link.getAttribute('href')).toBe('/automations/owned/enrolments?view=active&node_id=' +
        encodeURIComponent(nodes[index].id) + '&impersonate=customer');
      expect(link.target).toBe('_blank');
      for (let parent = link.parentElement; parent; parent = parent.parentElement) {
        expect(parent.tagName).not.toBe('BUTTON');
      }
      TestUtils.Simulate.click(link);
    });
    expect(document.querySelector('.modal')).toBe(null);
    expect(update).not.toHaveBeenCalled();
    TestUtils.Simulate.click(root.querySelector('[aria-label^="Edit Wait step"]'));
    expect(document.querySelector('.modal')).not.toBe(null);
  } finally {ReactDOM.unmountComponentAtNode(root); root.remove();}
});
