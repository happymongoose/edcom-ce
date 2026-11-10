"""Read-only, local all-route button geometry audit using the existing role fixtures."""
import json,os,sys
from pathlib import Path
import audit_ui_visual as audit

original=audit.GEOMETRY
BUTTONS=r'''() => {
 const result=ORIGINAL();
 const visible=e=>{const closed=e.closest('details:not([open])');const summary=closed&&closed.querySelector(':scope > summary');if(closed&&e!==closed&&(!summary||!summary.contains(e)))return false;const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden';};
 const label=e=>(e.getAttribute('aria-label')||e.innerText||e.title||e.tagName).trim().replace(/\s+/g,' ').slice(0,90);
 const buttons=[...document.querySelectorAll('main button,main a.btn,.ed-public button,.modal button')].filter(visible);
 result.buttons=buttons.map(e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return {label:label(e),classes:e.className,x:Math.round(r.x),y:Math.round(r.y+scrollY),width:Math.round(r.width),height:Math.round(r.height),padding:[s.paddingTop,s.paddingRight,s.paddingBottom,s.paddingLeft],margin:[s.marginTop,s.marginRight,s.marginBottom,s.marginLeft],joined:!!e.closest('.btn-group,.input-group,.automation-graph-tools,.CodeMirror')};});
 result.button_neighbor_leads=[];
 for(const button of buttons){
   if(!button.matches('.btn')||button.closest('.btn-group,.input-group,.automation-preview-canvas,.edit-toolbar'))continue;
   const x=button.getBoundingClientRect();
   let target=button;
   for(let level=0;level<2 && target.parentElement;level++,target=target.parentElement){
     for(const peer of [target.previousElementSibling,target.nextElementSibling]){
       if(!peer || peer.matches('.btn,.btn-group,.confirm-button') || peer.querySelector('button') || !visible(peer))continue;
       if(!peer.matches('p,small,label,input,select,textarea,.form-group,.help-block'))continue;
       const y=peer.getBoundingClientRect(),overlap=Math.min(x.right,y.right)-Math.max(x.left,y.left);
       const gap=Math.max(x.top,y.top)-Math.min(x.bottom,y.bottom);
       if(overlap>Math.min(x.width,y.width)/2 && gap>=-1 && gap<7)result.button_neighbor_leads.push({button:label(button),neighbor:peer.tagName,gap:Math.round(gap)});
     }
   }
 }
 result.button_spacing_leads=[];
 for(let i=0;i<buttons.length;i++)for(let j=i+1;j<buttons.length;j++){
   const a=buttons[i],b=buttons[j];if(a.contains(b)||b.contains(a)||a.closest('.btn-group')===b.closest('.btn-group')&&a.closest('.btn-group'))continue;
   if(a.closest('.dropdown-menu,.CodeMirror,.automation-canvas,.automation-visual-canvas')||b.closest('.dropdown-menu,.CodeMirror,.automation-canvas,.automation-visual-canvas'))continue;
   const x=a.getBoundingClientRect(),y=b.getBoundingClientRect();
   const vertical=Math.min(x.bottom,y.bottom)-Math.max(x.top,y.top);
   const gap=Math.max(x.left,y.left)-Math.min(x.right,y.right);
   if(vertical>Math.min(x.height,y.height)/2 && gap>=-1 && gap<7)result.button_spacing_leads.push({a:label(a),b:label(b),gap:Math.round(gap)});
   const horizontal=Math.min(x.right,y.right)-Math.max(x.left,y.left),verticalGap=Math.max(x.top,y.top)-Math.min(x.bottom,y.bottom);
   if(horizontal>Math.min(x.width,y.width)/2 && verticalGap>=-1 && verticalGap<7)result.button_spacing_leads.push({a:label(a),b:label(b),gap:Math.round(verticalGap),direction:'vertical'});
 }
 return result;
}'''
audit.GEOMETRY=BUTTONS.replace('ORIGINAL', '('+original+')')
if __name__=='__main__':
 auth=json.loads(Path('/results/edcom-ui-button-admin.json').read_text());assert auth['local_only'] and auth['username'].endswith('@fixture.invalid')
 os.environ['EDCOM_UI_ADMIN_EMAIL']=auth['username'];os.environ['EDCOM_UI_ADMIN_PASSWORD']=auth['password']
 if '--states' in sys.argv:
  sys.argv.remove('--states')
  import audit_ui_states as states
  states.GEOMETRY=audit.GEOMETRY
  states.main()
 else:audit.main()
