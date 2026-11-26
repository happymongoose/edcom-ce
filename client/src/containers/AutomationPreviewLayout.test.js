import React from 'react';
import ReactDOM from 'react-dom';
import AutomationViewport from './AutomationViewport';
import AutomationWorkflowEditor, {
  automationWorkflowPreviewFlow, automationPreviewBranchWidth, automationPreviewPathWidth,
} from './AutomationWorkflowEditor';

// Every binary nesting shape up to three conditions deep, including both sides
// expanding and asymmetric trees. Each leaf is an explicit terminal branch.
const shapes = depth => depth ? [null, ...shapes(depth - 1).reduce((all, left) =>
  all.concat(shapes(depth - 1).map(right => [left, right])), [])] : [null];
function workflow(shape) {
  const nodes = [];
  function add(tree) {
    const id = 'node-' + nodes.length;
    const node = tree ? {id, label: 'If conditions', type: 'if_conditions',
      condition: {mode: 'all', items: [{type: 'has_tag', tag: 'vip'}]}} : {id, type: 'exit', label: 'Exit'};
    nodes.push(node);
    if (tree) { node.yes_node_id = add(tree[0]); node.no_node_id = add(tree[1]); }
    return id;
  }
  add(shape);
  return nodes;
}
const leafCount = shape => shape ? leafCount(shape[0]) + leafCount(shape[1]) : 1;

shapes(3).forEach((shape, index) => {
  it('reserves nonoverlapping horizontal space for nesting permutation ' + index, () => {
    const nodes = workflow(shape);
    const original = JSON.stringify(nodes);
    const flow = automationWorkflowPreviewFlow(nodes);
    const leaves = leafCount(shape);
    expect(automationPreviewBranchWidth(flow.branch)).toBe(leaves * 340 + (leaves - 1) * 32);
    function verify(branch) {
      if (!branch) return;
      const widths = branch.lanes.map(lane => automationPreviewPathWidth(lane.blocks));
      expect(automationPreviewBranchWidth(branch)).toBe(widths[0] + widths[1] + 32);
      branch.lanes.forEach((lane, laneIndex) => lane.blocks.forEach(block => {
        expect(automationPreviewBranchWidth(block.branch)).toBeLessThanOrEqual(widths[laneIndex]);
        verify(block.branch);
      }));
    }
    verify(flow.branch);
    expect(JSON.stringify(nodes)).toBe(original);
  });
});

it('renders nested Yes and No subtrees at their reserved widths without changing draft data', () => {
  const container = document.createElement('div'); document.body.appendChild(container);
  const nodes = workflow([[null, [null, null]], [[null, null], null]]);
  const update = jest.fn();
  try {
    ReactDOM.render(<AutomationWorkflowEditor nodes={nodes} update={update}
      renderNodeContactCount={() => '0 live contacts'} />, container);
    const canvas = container.querySelector('.automation-preview-canvas');
    expect(canvas.style.width).toBe((6 * 340 + 5 * 32) + 'px');
    const subtrees = Array.from(container.querySelectorAll('.automation-branch-subtree'));
    expect(subtrees.length).toBe(5);
    subtrees.forEach(subtree => {
      const grid = Array.from(subtree.querySelectorAll('div')).find(el => el.style.gridTemplateColumns);
      const widths = grid.style.gridTemplateColumns.split(' ').map(parseFloat);
      expect(parseFloat(subtree.style.width)).toBe(widths[0] + widths[1] + 32);
      expect(grid.style.gridTemplateColumns).not.toContain('auto-fit');
    });
    expect(update).not.toHaveBeenCalled();
  } finally {
    ReactDOM.unmountComponentAtNode(container); document.body.removeChild(container);
  }
});

it('keeps shared targets and backward jumps finite instead of duplicating subtrees', () => {
  const nodes = workflow([[null, null], null]);
  nodes[1].no_node_id = nodes[0].no_node_id;
  const last = nodes[nodes.length - 1];
  last.type = 'go_to'; last.target_node_id = nodes[0].id;
  const flow = automationWorkflowPreviewFlow(nodes);
  expect(automationPreviewBranchWidth(flow.branch)).toBe(1084);
  expect(flow.branch.lanes[1].blocks[0].kind).toBe('reference');
});

it('starts centred and preserves user scrolling on ordinary updates and subtree expansion', () => {
  const editor = new AutomationViewport({width: 2152});
  const viewport = document.createElement('div');
  Object.defineProperty(viewport, 'clientWidth', {value: 1000});
  editor.viewport = viewport;
  editor.align();
  expect(viewport.scrollLeft).toBe(600);
  viewport.scrollLeft = 800;
  editor.align();
  expect(viewport.scrollLeft).toBe(800);
  editor.props = {width: 2552};
  editor.align();
  expect(viewport.scrollLeft).toBe(1000);
});

it('groups saved Go to continuations and genuine orphan paths without duplicating steps', () => {
  const nodes = [
    {id:'jump',type:'go_to',target_node_id:'a'},
    {id:'a',type:'wait_duration'}, {id:'b',type:'wait_duration'}, {id:'end',type:'exit'},
    {id:'orphan',type:'wait_duration'}, {id:'orphan-end',type:'exit'},
  ];
  const before = JSON.stringify(nodes);
  const flow = automationWorkflowPreviewFlow(nodes);
  expect(flow.extras.map(path=>({reachable:path.reachable,ids:path.blocks.map(block=>block.item.id)}))).toEqual([
    {reachable:true,ids:['a','b','end']}, {reachable:false,ids:['orphan','orphan-end']},
  ]);
  expect(JSON.stringify(nodes)).toBe(before);
});

it('keeps loop continuations finite and every saved node discoverable after a depth limit', () => {
  const nodes = [{id:'jump',type:'go_to',target_node_id:'a'},
    {id:'a',type:'wait_duration'}, {id:'b',type:'wait_duration'},
    {id:'back',type:'go_to',target_node_id:'a'}];
  const flow = automationWorkflowPreviewFlow(nodes,{maxDepth:2});
  const rendered = flow.main.concat(...flow.extras.map(path=>path.blocks)).filter(block=>block.kind==='node');
  expect(rendered.map(block=>block.item.id).sort()).toEqual(['a','b','back','jump'].sort());
  expect(new Set(rendered.map(block=>block.item.id)).size).toBe(4);
  expect(flow.extras.every(path=>path.reachable)).toBe(true);
});

const replyWorkflow = () => [
  {id:'normal',type:'wait_duration',label:'Normal wait'}, {id:'normal-end',type:'exit'},
  {id:'reply',type:'enrol_automation',label:'Reply follow-up',automation_id:'follow-up'},
  {id:'reply-end',type:'exit'}, {id:'orphan',type:'exit'},
];

it('keeps additional-path cards inside their reserved width under the real global section styles', () => {
  const container=document.createElement('div'), stylesheet=document.createElement('style');
  stylesheet.textContent=require('fs').readFileSync(require('path').resolve(__dirname,'../../public/index.css'),'utf8');
  document.head.appendChild(stylesheet); document.body.appendChild(container);
  const update=jest.fn(), nodes=replyWorkflow(), before=JSON.stringify(nodes);
  try {
    ReactDOM.render(<AutomationWorkflowEditor nodes={nodes} stopOnReply replyNodeId="reply" update={update} />,container);
    const extras=container.querySelector('[aria-label="Other draft steps"]');
    [extras,...extras.querySelectorAll('[data-extra-path]')].forEach(section=>{
      expect(window.getComputedStyle(section).paddingLeft).toBe('0px');
      expect(window.getComputedStyle(section).paddingRight).toBe('0px');
    });
    const reply=container.querySelector('[aria-label="Reply path"]');
    expect(reply.querySelectorAll('.automation-path-add').length).toBe(1);
    expect(reply.querySelector('.automation-path-add').getAttribute('aria-label')).toBe('Add after step 3');
    const standaloneExit=container.querySelector('[data-extra-path="orphan"]');
    expect(standaloneExit.querySelector('.automation-path-add').getAttribute('aria-label')).toBe('Add before Exit step 5');
    expect(JSON.stringify(nodes)).toBe(before);
    expect(update).not.toHaveBeenCalled();
  } finally {ReactDOM.unmountComponentAtNode(container);container.remove();stylesheet.remove();}
});

it('recognises the configured reply entry without connecting it to the normal path or mutating nodes', () => {
  const nodes=replyWorkflow(), before=JSON.stringify(nodes);
  const flow=automationWorkflowPreviewFlow(nodes,{stopOnReply:true,replyNodeId:'reply'});
  expect(flow.main.map(block=>block.item.id)).toEqual(['normal','normal-end']);
  expect(flow.extras.map(path=>({id:path.id,reachable:path.reachable,reply:!!path.reply}))).toEqual([
    {id:'reply',reachable:true,reply:true}, {id:'orphan',reachable:false,reply:false},
  ]);
  expect(flow.extras[0].blocks.map(block=>block.item.id)).toEqual(['reply','reply-end']);
  expect(JSON.stringify(nodes)).toBe(before);
});

it('does not invent a reply path for Stop immediately, disabled reply handling or a missing destination', () => {
  [{stopOnReply:true,replyNodeId:null},{stopOnReply:false,replyNodeId:'reply'},
    {stopOnReply:true,replyNodeId:'deleted'}].forEach(options=>{
    const flow=automationWorkflowPreviewFlow(replyWorkflow(),options);
    expect(flow.extras.every(path=>!path.reply && !path.reachable)).toBe(true);
    expect(flow.extras[0].blocks.map(block=>block.item.id)).toEqual(['reply','reply-end']);
  });
});

it('labels reply paths honestly and updates immediately when reply handling changes', () => {
  const container=document.createElement('div');document.body.appendChild(container);
  const nodes=replyWorkflow(), update=jest.fn();
  const render=replyNodeId=>ReactDOM.render(<AutomationWorkflowEditor nodes={nodes} stopOnReply replyNodeId={replyNodeId}
    automations={[{id:'follow-up',name:'Reply follow-up',status:'published',published:{nodes:[{id:'end',type:'exit'}]}}]}
    update={update} renderNodeContactCount={()=>'0 live contacts'} />,container);
  try {
    render('reply');
    expect(container.querySelector('[aria-label="Reply path"]').textContent).toContain('Reply follow-up');
    expect(container.querySelectorAll('[aria-label="Unconnected path"]').length).toBe(1);
    expect(container.textContent).toContain('Go to reply destination');
    render(null);
    expect(container.querySelector('[aria-label="Reply path"]')).toBe(null);
    expect(container.querySelectorAll('[aria-label="Unconnected path"]').length).toBe(2);
    expect(container.textContent).not.toContain('Go to reply destination');
    render('reply');
    expect(container.querySelectorAll('[aria-label="Reply path"]').length).toBe(1);
    expect(update).not.toHaveBeenCalled();
  } finally {ReactDOM.unmountComponentAtNode(container);container.remove();}
});
