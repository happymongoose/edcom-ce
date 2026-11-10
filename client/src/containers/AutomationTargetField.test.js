import {automationTargetOptions} from './AutomationTargetField';

it('excludes archived targets even when an older collection includes their paused definition',()=>{
 expect(automationTargetOptions([{id:'archived',name:'Archived',status:'paused',archived:true,published:{nodes:[{id:'end',type:'exit'}]}}],'source')).toEqual([]);
});
