// These functions are serialized into the credential-free, opaque editor frame.
export function linkActionTags(value) {
  var values=Array.isArray(value) ? value : String(value || '').split(',').filter(function(tag){return tag.trim();});
  if(values.length>20)throw new Error('Use up to 20 tags per action.');
  var result=[];
  values.forEach(function(tag){
    if(typeof tag!=='string')throw new Error('Enter tag names.');
    tag=tag.trim().toLowerCase();
    if(!tag || tag.length>128 || /[^a-z0-9_ .#]/.test(tag))throw new Error('Tags may use letters, numbers, spaces, _, . and #, up to 128 characters.');
    if(result.indexOf(tag)<0)result.push(tag);
  });
  return result;
}

// Shared by the block editor's text, image and button links. React and the
// Draft HTML exporter escape these attribute values before rendering them.
export function linkActionAttributes(data) {
  const attributes={};
  ['add','remove'].forEach(kind=>{
    const tags=data[kind+'Tags'];
    if(Array.isArray(tags) && tags.length)attributes['data-edcom-'+kind+'-tags']=JSON.stringify(tags);
  });
  return attributes;
}

export function installLinkActions(context,parseTags,canEdit,getRevision) {
  var module=context.modules.editor,dialog=context.modules.linkDialog;
  if(!module || !dialog || !dialog.$dialog || dialog.edcomActionsInstalled)return;
  dialog.edcomActionsInstalled=true;
  var container=dialog.$dialog[0],body=container.querySelector('.modal-body,.note-modal-body');
  var fields={},activeAttempt=null;
  ['add','remove'].forEach(function(kind){
    var wrapper=document.createElement('div');wrapper.className='note-form-group form-group';
    var label=document.createElement('label');label.className='note-form-label';label.htmlFor='edcom-link-'+kind;label.textContent=kind==='add'?'Tags to add on click':'Tags to remove on click';
    var input=document.createElement('input');input.id=label.htmlFor;input.className='note-input form-control';input.type='text';input.maxLength=4096;input.placeholder='Comma-separated tag names';
    wrapper.appendChild(label);wrapper.appendChild(input);body.appendChild(wrapper);fields[kind]=input;
  });
  var help=document.createElement('p');help.className='help-block';help.textContent='Optional. Applied when this tracked link is clicked. Saving this email does not change any contact tags.';body.appendChild(help);
  var error=document.createElement('p');error.setAttribute('role','alert');error.style.color='#a00';body.appendChild(error);
  function values(){
    var result={add:parseTags(fields.add.value),remove:parseTags(fields.remove.value)};
    if(result.add.some(function(tag){return result.remove.indexOf(tag)>=0;}))throw new Error('A tag cannot be both added and removed.');
    return result;
  }
  container.addEventListener('click',function(event){
    var button=event.target;
    while(button && button!==container && !(button.classList && button.classList.contains('note-link-btn')))button=button.parentNode;
    if(button && button!==container) {
      try{if(!canEdit())throw new Error('This email is read-only.');var actions=values();if(activeAttempt)activeAttempt.actions=actions;error.textContent='';}
      catch(e){event.preventDefault();event.stopImmediatePropagation();error.textContent=e.message;}
    }
  },true);
  var show=dialog.showLinkDialog;
  dialog.showLinkDialog=function(info){
    var dialogRevision=getRevision();
    var attempt={};activeAttempt=attempt;
    error.textContent='';
    var anchors=info.range && info.range.nodes(function(node){return node.nodeName==='A';});
    var anchor=anchors && anchors[0];
    ['add','remove'].forEach(function(kind){
      var raw=anchor && anchor.getAttribute('data-edcom-'+kind+'-tags');
      try{fields[kind].value=raw?parseTags(JSON.parse(raw)).join(', '):'';}
      catch(e){fields[kind].value=raw || '';error.textContent='Repair the saved link tag names before updating this link.';}
    });
    return show.call(dialog,info).then(function(result){result.edcomActions=attempt.actions || values();result.edcomRevision=dialogRevision;return result;});
  };
  var create=module.createLink;
  module.createLink=function(info){
    if(!canEdit() || (info.edcomRevision!==undefined && info.edcomRevision!==getRevision()))return;
    if(!info.edcomActions)return create.call(module,info);
    // Keep URL, link text and action attributes in one undo/save command.
    var after=module.afterCommand,args=[];
    module.afterCommand=function(){args=arguments;};
    try{
      create.call(module,info);
      var range=module.getLastRange();
      range.nodes(function(node){return node.nodeName==='A';}).forEach(function(anchor){
        ['add','remove'].forEach(function(kind){
          var name='data-edcom-'+kind+'-tags',tags=info.edcomActions[kind];
          if(tags.length)anchor.setAttribute(name,JSON.stringify(tags));else anchor.removeAttribute(name);
        });
      });
    }finally{module.afterCommand=after;}
    after.apply(module,args);
  };
}
