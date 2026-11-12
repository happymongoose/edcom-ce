import React from 'react';
import ReactDOM from 'react-dom';
import AutomationWorkflowEditor, {automationWorkflowPreviewFlow, automationPreviewBranchWidth, automationPreviewPathWidth} from './AutomationWorkflowEditor';
import {removeStep, deleteCondition, insertOnPath, moveOnPath} from './automationStructure';
import fixture from './__fixtures__/complexAutomation.json';

const clone = value => JSON.parse(JSON.stringify(value));
const create = () => {
  let serial = 0;
  return type => ({id: 'generated-' + serial++, type, label: 'Generated ' + type,
    ...(type === 'wait_duration' ? {duration: {days: 1, hours: 0, minutes: 0}} : {})});
};
const branchFields = node => /^if_/.test(node.type) ? ['yes_node_id', 'no_node_id'] : node.type === 'split_traffic' ? ['path_a_node_id', 'path_b_node_id', 'path_c_node_id'].slice(0, node.path_count) : [];
const firstId = block => block.kind === 'node' ? block.item.id : block.target.id;
function verifyGraph(nodes) {
  const before = JSON.stringify(nodes), flow = automationWorkflowPreviewFlow(nodes);
  const seen = [], byId = new Map(nodes.map((node, index) => [node.id, {node, index}]));
  function branch(tree) {
    if (!tree) return;
    const fields = branchFields(tree.item.node);
    expect(tree.lanes.length).toBe(fields.length);
    expect(automationPreviewBranchWidth(tree)).toBe(tree.lanes.reduce((total, lane) => total + automationPreviewPathWidth(lane.blocks), 0) + 32);
    tree.lanes.forEach((lane, index) => {
      expect(firstId(lane.blocks[0])).toBe(tree.item.node[fields[index]]);
      path(lane.blocks);
    });
  }
  function path(blocks) {
    blocks.forEach((block, index) => {
      if (block.kind !== 'node') {expect(byId.has(block.target.id)).toBe(true); return;}
      const {node, index: canonicalIndex} = byId.get(block.item.id);
      seen.push(node.id);
      expect(block.item.node).toEqual(node);
      if (!branchFields(node).length && !['exit', 'unsubscribe_contact', 'go_to'].includes(node.type)) {
        const expected = nodes[canonicalIndex + 1];
        if (expected) expect(firstId(blocks[index + 1])).toBe(expected.id);
        else expect(block.item.terminal_label).toBe('Completes automation');
      }
      branch(block.branch);
    });
  }
  path(flow.main); branch(flow.branch); flow.extras.forEach(extra => path(extra.blocks));
  expect(seen.length).toBe(new Set(seen).size);
  expect(seen.slice().sort()).toEqual(nodes.map(node => node.id).sort());
  expect(JSON.stringify(nodes)).toBe(before);
  return flow;
}

it('keeps the complete 28-step nested/shared/backward graph faithful to canonical edges', () => {verifyGraph(clone(fixture));});
fixture.forEach(node => {
  const choices = branchFields(node).length ? ['yes', 'no', 'both'] : [undefined];
  choices.forEach(choice => it('preserves canonical paths after deleting ' + node.id + (choice ? ' keeping ' + choice : ''), () => {
    const original = clone(fixture), before = JSON.stringify(original);
    const draft = choice ? deleteCondition(original, node.id, choice, create()).nodes : removeStep(original, node.id, undefined, create());
    verifyGraph(draft);
    expect(draft.some(item => item.id === node.id)).toBe(false);
    expect(JSON.stringify(original)).toBe(before);
  }));
});

it('stays faithful after repeated deletion, reinsertion and movement around shared branch targets', () => {
  let nodes = clone(fixture), generate = create();
  ['step-2', 'step-5', 'step-4', 'step-15'].forEach(id => {nodes = removeStep(nodes, id, undefined, generate); verifyGraph(nodes);});
  const added = insertOnPath(nodes, {id: 'step-3', field: 'yes_node_id'}, 'wait_duration', generate);
  nodes = added.nodes; verifyGraph(nodes);
  nodes = moveOnPath(nodes, added.id, {id: 'step-19', field: 'no_node_id'}, generate).nodes;
  verifyGraph(nodes);
});

['step-2', 'step-5', 'both'].forEach(deletion => it('keeps pending-removal notes out of node/branch width allocation: ' + deletion, () => {
  const container = document.createElement('div'); document.body.appendChild(container);
  const published = clone(fixture), update = jest.fn();
  let nodes = published;
  (deletion === 'both' ? ['step-2', 'step-5'] : [deletion]).forEach(id => {nodes = removeStep(nodes, id, undefined, create());});
  const expected = verifyGraph(nodes);
  try {
    ReactDOM.render(<AutomationWorkflowEditor nodes={nodes} publishedNodes={published} update={update} pendingNodeContactCount={() => 1}
      renderNodeContactCount={() => null} />, container);
    const annotations = Array.from(container.querySelectorAll('.automation-pending-annotations'));
    expect(annotations.length).toBe(deletion === 'both' ? 2 : 1);
    annotations.forEach(note => {
      expect(note.textContent).not.toContain('Live steps near this');
      const connectors = note.querySelectorAll('.automation-pending-removal-connector');
      expect(connectors.length).toBe(note.querySelectorAll('.automation-pending-removal').length + 1);
      expect(note.firstElementChild.className).toBe('automation-pending-removal-connector');
      expect(note.lastElementChild.className).toBe('automation-pending-removal-connector');
      Array.from(connectors).forEach(line => {
        expect(line.style.width).toBe('2px'); expect(line.style.height).toBe('20px');
        expect(line.getAttribute('aria-hidden')).toBe('true');
      });
      expect(note.parentNode.className).toBe('automation-preview-block');
      expect(note.parentNode.style.display).not.toBe('flex');
      expect(note.nextElementSibling.className).toBe('automation-preview-block-path');
      expect(note.nextElementSibling.style.getPropertyValue('flex')).toBe('');
    });
    expect(container.querySelectorAll('[data-preview-node-id]').length).toBe(nodes.length);
    expect(container.querySelector('.automation-preview-canvas').style.width).toBe(Math.max(automationPreviewPathWidth(expected.main), automationPreviewBranchWidth(expected.branch), ...expected.extras.map(extra => automationPreviewPathWidth(extra.blocks))) + 'px');
    expect(update).not.toHaveBeenCalled();
  } finally {ReactDOM.unmountComponentAtNode(container); document.body.removeChild(container);}
}));

it('keeps consecutive published warnings before and after their surviving anchor in original order', () => {
  const container = document.createElement('div'); document.body.appendChild(container);
  const published = ['before-1', 'before-2', 'anchor', 'after'].map(id => ({id, type: 'wait_duration', label: id, duration: {days: 1, hours: 0, minutes: 0}}));
  try {
    ReactDOM.render(<AutomationWorkflowEditor nodes={[published[2]]} publishedNodes={published}
      update={jest.fn()} pendingNodeContactCount={() => 1} renderNodeContactCount={() => '1 live contact'} />, container);
    const notes = container.querySelectorAll('.automation-pending-annotations');
    expect(notes.length).toBe(2);
    expect(notes[0].querySelectorAll('.automation-pending-removal-connector').length).toBe(3);
    expect(notes[1].querySelectorAll('.automation-pending-removal-connector').length).toBe(2);
    const visibleOrder = Array.from(container.querySelectorAll('[data-node-id], [data-preview-node-id]'))
      .map(element => element.getAttribute('data-node-id') || element.getAttribute('data-preview-node-id'));
    expect(visibleOrder).toEqual(['before-1', 'before-2', 'anchor', 'after']);
  } finally {ReactDOM.unmountComponentAtNode(container); document.body.removeChild(container);}
});
