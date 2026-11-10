import {linkActionTags,installLinkActions} from './linkActions';

it('normalizes, deduplicates and bounds contact tag names without accepting code',()=>{
 expect(linkActionTags(' VIP, interested , vip')).toEqual(['vip','interested']);
 expect(linkActionTags('')).toEqual([]);
 for(const value of [['x'.repeat(129)],Array(21).fill('x'),['<script>'],['a-b'],[null]])expect(()=>linkActionTags(value)).toThrow();
});

function fixture(lite=false){
 const container=document.createElement('div');container.innerHTML='<div class="'+(lite?'note-modal-body':'modal-body')+'"></div><button class="note-link-btn"><span>Insert link</span></button>';
 document.body.appendChild(container);
 const anchor=document.createElement('a');anchor.href='https://example.com';anchor.textContent='Offer';
 const range={nodes:()=>[anchor]};let revision=1,editable=true;
 const after=jest.fn(),create=jest.fn(function(){this.afterCommand();});
 const context={modules:{editor:{createLink:create,afterCommand:after,getLastRange:()=>range},linkDialog:{$dialog:[container],showLinkDialog:info=>Promise.resolve(info)}}};
 installLinkActions(context,linkActionTags,()=>editable,()=>revision);
 return {container,anchor,range,context,after,create,revision:value=>{revision=value;},editable:value=>{editable=value;},close:()=>container.remove()};
}
it('uses the actual Summernote Lite dialog body and form controls',()=>{
 const f=fixture(true);
 try{expect(f.container.querySelector('.note-modal-body #edcom-link-add.note-input')).not.toBe(null);}
 finally{f.close();}
});
it('round-trips actions and commits URL and tag metadata in one editor command',async()=>{
 const f=fixture();f.anchor.setAttribute('data-edcom-add-tags','["existing"]');
 try{
  const pending=f.context.modules.linkDialog.showLinkDialog({range:f.range,url:'https://example.com',text:'Offer'});
  expect(f.container.querySelector('#edcom-link-add').value).toBe('existing');
  f.container.querySelector('#edcom-link-add').value='VIP, interested';
  f.container.querySelector('#edcom-link-remove').value='old';
  const info=await pending;
  f.context.modules.editor.createLink(info);
  expect(f.anchor.getAttribute('data-edcom-add-tags')).toBe('["vip","interested"]');
  expect(f.anchor.getAttribute('data-edcom-remove-tags')).toBe('["old"]');
  expect(f.after).toHaveBeenCalledTimes(1);
  const cleared=f.context.modules.linkDialog.showLinkDialog({range:f.range});
  f.container.querySelector('#edcom-link-add').value='';f.container.querySelector('#edcom-link-remove').value='';
  f.context.modules.editor.createLink(await cleared);
  expect(f.anchor.hasAttribute('data-edcom-add-tags')).toBe(false);expect(f.anchor.hasAttribute('data-edcom-remove-tags')).toBe(false);
 }finally{f.close();}
});
it('opening without saving does not rewrite content, and invalid overlap prevents the vendor click',()=>{
 const f=fixture();
 try{
  f.context.modules.linkDialog.showLinkDialog({range:f.range}).catch(()=>{});
  expect(f.create).not.toHaveBeenCalled();expect(f.anchor.hasAttribute('data-edcom-add-tags')).toBe(false);
  f.container.querySelector('#edcom-link-add').value='vip';f.container.querySelector('#edcom-link-remove').value='vip';
  const vendor=jest.fn();f.container.querySelector('button').addEventListener('click',vendor);
  f.container.querySelector('button span').dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));
  expect(vendor).not.toHaveBeenCalled();expect(f.container.querySelector('[role=alert]').textContent).toContain('both added and removed');
 }finally{f.close();}
});
it('cannot insert an old dialog into a replaced document or a read-only editor',async()=>{
 const f=fixture();
 try{
  const pending=f.context.modules.linkDialog.showLinkDialog({range:f.range});
  f.container.querySelector('#edcom-link-add').value='vip';
  const info=await pending;f.revision(2);f.context.modules.editor.createLink(info);
  expect(f.create).not.toHaveBeenCalled();expect(f.anchor.hasAttribute('data-edcom-add-tags')).toBe(false);
  f.revision(1);f.editable(false);f.context.modules.editor.createLink(info);expect(f.create).not.toHaveBeenCalled();
 }finally{f.close();}
});
