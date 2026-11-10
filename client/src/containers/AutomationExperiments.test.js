import AutomationWorkflowEditor,{createAutomationNode,createAutomationConditionItem,automationWorkflowPreviewFlow,automationNodeSummary,automationBranchLanes} from './AutomationWorkflowEditor';
import {insertOnPath,targetFields,fallsThrough,deleteCondition,incomingTargets} from './automationStructure';

it('creates random traffic with two distinct editable paths and three independent preview lanes',()=>{
 let serial=0;const create=type=>createAutomationNode(type,{generateId:()=>String(++serial)});
 const result=insertOnPath([],{},'split_traffic',create),node=result.nodes[0];
 expect(node.path_count).toBe(2);expect(fallsThrough(node)).toBe(false);
 expect(targetFields(node)).toEqual(['path_a_node_id','path_b_node_id']);
 expect(node.path_a_node_id).not.toBe(node.path_b_node_id);
 const third={id:'third',type:'exit',label:'Third exit'};
 const nodes=[{...node,path_count:3,path_c_node_id:third.id},...result.nodes.slice(1),third];
 const flow=automationWorkflowPreviewFlow(nodes);
 expect(flow.branch.lanes.map(lane=>lane.label)).toEqual(['Path A','Path B','Path C']);
 expect(flow.branch.lanes[2].blocks[0].item.id).toBe('third');
 expect(automationNodeSummary(nodes[0],{nodes})).toContain('Random split across 3 paths');
 expect(incomingTargets(nodes,'third')[0].field).toBe('path_c_node_id');
});
it('deleting a split can keep any one path without deleting its continuation',()=>{
 const split={id:'split',type:'split_traffic',label:'Split',path_count:3,path_a_node_id:'a',path_b_node_id:'b',path_c_node_id:'c'};
 const nodes=[split,...'abc'.split('').map(id=>({id,type:'exit',label:id}))];
 for(const lane of automationBranchLanes(split)){
  const result=deleteCondition(nodes,'split',lane.field,()=>({id:'replacement',type:'exit'}));
  expect(result.nodes.map(node=>node.id)).toContain(split[lane.field]);
  expect(result.nodes.some(node=>node.id==='split')).toBe(false);
 }
});
it('creates either any-email condition without binding it to one email',()=>{
 for(const type of ['clicked_any_automation_email','not_clicked_any_automation_email'])expect(createAutomationConditionItem(type,{emails:[{id:'irrelevant'}]})).toEqual({type});
});
it('rejects duplicate traffic destinations before saving the draft',()=>{
 const editor=new AutomationWorkflowEditor({nodes:[]});
 const node={id:'split',type:'split_traffic',label:'Split',path_count:2,path_a_node_id:'end',path_b_node_id:'end'};
 expect(editor.structureFieldError({mode:'edit',id:'split',nodes:[node,{id:'end',type:'exit',label:'Exit'}]})).toContain('different target');
});
it('retains an explicitly chosen narrow visual preview on height-only resizes',()=>{
 const editor=new AutomationWorkflowEditor({nodes:[]});editor.layoutWidth=1000;
 editor.setState=jest.fn();const original=window.innerWidth;
 try{
  window.innerWidth=768;editor.narrowLayout();expect(editor.setState).toHaveBeenCalledWith({workflowView:'edit'});
  editor.setState.mockClear();editor.narrowLayout();expect(editor.setState).not.toHaveBeenCalled();
  editor.workflowViewChosen=true;editor.layoutWidth=1000;editor.narrowLayout();expect(editor.setState).not.toHaveBeenCalled();
 }finally{window.innerWidth=original;}
});
