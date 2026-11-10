/* Trusted runtime for the opaque-origin editor frame. No account credentials enter this document. */
export function htmlSession(source, sanitize) {
  var initial = String(source || '');
  var doc = new DOMParser().parseFromString(initial, 'text/html');
  var whole = /<!doctype\s|<html[\s>]|<head[\s>]|<body[\s>]/i.test(initial);
  var baseline = sanitize(doc.body.innerHTML);
  var vendorBaseline = baseline;
  var lastBody = baseline;
  var lastOutput = initial;
  return {
    body: baseline,
    acceptBaseline: function(html) { vendorBaseline=sanitize(html);lastBody=vendorBaseline; },
    changed: function (html) {
      var clean = sanitize(String(html));
      if (clean === lastBody) return null;
      lastBody = clean;
      // Opening the editor and its empty-document cursor must not rewrite saved HTML.
      if (!baseline.trim() && (clean === '<p><br></p>' || !clean)) {
        var restored = lastOutput !== initial; lastOutput = initial; return restored ? initial : null;
      }
      if (clean === vendorBaseline || clean === baseline) { lastOutput = initial; return initial; }
      if (!whole) { lastOutput = clean; return clean; }
      doc.body.innerHTML = clean;
      var type = doc.doctype;
      var quote = function(value) { var delimiter = value.indexOf('"') < 0 ? '"' : "'"; return delimiter + value + delimiter; };
      var prefix = type ? '<!DOCTYPE ' + type.name + (type.publicId ? ' PUBLIC ' + quote(type.publicId) + (type.systemId ? ' ' + quote(type.systemId) : '') : type.systemId ? ' SYSTEM ' + quote(type.systemId) : '') + '>\n' : '';
      lastOutput = prefix + doc.documentElement.outerHTML;
      return lastOutput;
    },
    current: function () { return lastOutput; }
  };
}

export function frameRuntime(makeSession,installActions,parseTags) {
  var channel = 'edcom-summernote-v1';
  var parentWindow = window.parent;
  var editor = window.jQuery('#editor');
  var initialized = false, loading = false, readOnly = true, revision = 0, session, lastPublished, uploadSequence = 0;
  var status = document.getElementById('status');
  var pending = Object.create(null);
  function send(type, value) { parentWindow.postMessage({channel:channel, type:type, value:value, revision:revision}, '*'); }
  function sanitize(html) {
    return window.DOMPurify.sanitize(html, {
      USE_PROFILES: {html:true},
      ADD_TAGS: ['#comment'],
      FORBID_TAGS: ['script','iframe','object','embed','form','input','textarea','select','button','base','meta','link'],
      FORBID_ATTR: ['nonce','srcdoc','autofocus']
    });
  }
  function publish(html) {
    if (loading || readOnly || !session) return;
    var output = session.changed(html);
    if (output !== null && output !== lastPublished) {
      lastPublished = output;
      send('change', output);
    }
  }
  function options(select, entries) {
    select.textContent = '';
    entries.forEach(function (entry) {
      var option = document.createElement('option');
      option.value = entry.value;
      option.textContent = entry.label;
      select.appendChild(option);
    });
  }
  function initialize(value) {
    loading = true;
    pending = Object.create(null);
    readOnly = !!value.readOnly;
    revision = value.revision;
    session = makeSession(value.html, sanitize);
    lastPublished = value.html;
    if (!initialized) {
      editor.summernote({
        height:480, minHeight:300, dialogsInBody:true, disableResizeEditor:true,
        shortcuts:true, tabDisable:true,
        onCreateLink:function(url) {
          url=String(url || '').trim();
          if (/^(https?:|mailto:|tel:|\{\{|#|\/)/i.test(url)) return url;
          if (/^[a-z][a-z0-9+.-]*:/i.test(url)) return '#';
          return 'https://'+url;
        },
        toolbar:[
          ['history',['undo','redo']],
          ['style',['style']],
          ['font',['bold','italic','underline','clear']],
          ['color',['color']],
          ['para',['ul','ol','paragraph']],
          ['insert',['link','library','table']],
          ['view',['codeview']]
        ],
        buttons:{library:function(context){
          return window.jQuery.summernote.ui.button({
            contents:'Image library',tooltip:'Insert image from library',
            container:document.body,
            click:function(){
              if(readOnly)return;
              context.invoke('editor.saveRange');
              var id=String(++uploadSequence);pending[id]=true;
              send('library',{id:id});
            }
          }).render();
        }},
        // Our parser and nonce CSP apply independently of this vendor option.
        codeviewFilter:true, codeviewIframeFilter:true,
        callbacks:{
          onChange:function(html) { publish(html); },
          onChangeCodeview:function(html) { publish(sanitize(html)); },
          onBlurCodeview:function() {
            if (!readOnly) {
              var clean = sanitize(editor.summernote('code'));
              loading = true; editor.summernote('code',clean); loading = false;
              publish(clean);
            }
          },
          onPaste:function(event) {
            var clipboard = event.originalEvent && event.originalEvent.clipboardData;
            if (!clipboard || readOnly) return;
            event.preventDefault();
            var html = clipboard.getData('text/html');
            if (html) editor.summernote('pasteHTML',sanitize(html));
            else editor.summernote('insertText',clipboard.getData('text/plain'));
          },
          onImageUpload:function(files) {
            if (readOnly) return;
            Array.prototype.forEach.call(files,function(file) {
              if (file.size > 10 * 1024 * 1024) { status.textContent='Image exceeds the 10 MB limit.'; return; }
              var id = String(++uploadSequence);
              if(Object.keys(pending).length>=4){status.textContent='Wait for current image uploads, then retry.';return;}
              pending[id] = true;
              status.textContent='Uploading image…';
              var uploadRevision=revision;
              var reader=new FileReader();
              reader.onload=function(){
                if(uploadRevision===revision && pending[id])send('upload',{id:id,bytes:reader.result,name:file.name,mime:file.type});
              };
              reader.onerror=function(){
                if(uploadRevision===revision){delete pending[id];status.textContent='The selected image could not be read. Please retry.';}
              };
              reader.readAsArrayBuffer(file);
            });
          }
        }
      });
      initialized = true;
      // Source view must be sanitized before the vendor copies it into live DOM.
      var context=editor.data('summernote');
      if(installActions)installActions(context,parseTags,function(){return !readOnly;},function(){return revision;});
      var view=context.modules.codeview;
      var sync=view.sync;
      view.sync=function(html) {
        if (typeof html==='string') html=sanitize(html);
        if (view.isActivated()) context.layoutInfo.codable.val(sanitize(context.layoutInfo.codable.val()));
        return sync.call(view,html);
      };
      var deactivate=view.deactivate;
      view.deactivate=function() {
        context.layoutInfo.codable.val(sanitize(context.layoutInfo.codable.val()));
        return deactivate.apply(view,arguments);
      };
    }
    var linkDialog=editor.data('summernote').modules.linkDialog;
    if(linkDialog && linkDialog.$dialog && linkDialog.ui)linkDialog.ui.hideDialog(linkDialog.$dialog);
    editor.summernote('code', session.body);
    editor.summernote('commit');
    // Preserve original bytes on no-op saves, and restore them when undo returns to this baseline.
    session.acceptBaseline(editor.summernote('code'));
    editor.summernote(readOnly ? 'disable' : 'enable');
    var personal = document.getElementById('personalize');
    options(personal,[{label:'Personalize…',value:''}].concat(value.fields.map(function(field) {
      return {label:field, value:field==='Email'?' {{Email}}':' {{'+field+',default=}}'};
    })));
    if (value.transactional) options(personal,[{label:'Personalize…',value:''},{label:'Variable',value:' {{variable}}'}]);
    personal.disabled = readOnly;
    document.getElementById('unsubscribe').disabled=readOnly;
    status.textContent='';
    loading = false;
    send('loaded',null);
  }
  document.getElementById('personalize').addEventListener('change',function(event) {
    if (!readOnly && event.target.value) editor.summernote('insertText',event.target.value);
    event.target.selectedIndex=0;
  });
  document.getElementById('unsubscribe').addEventListener('change',function(event) {
    if (!readOnly && event.target.value) editor.summernote('createLink',{text:'Unsubscribe',url:event.target.value,isNewWindow:false});
    event.target.selectedIndex=0;
  });
  // Links are editable content, never navigation out of the trusted editor.
  document.addEventListener('click',function(event) {
    var target=event.target;
    while(target && target!==document) {
      if(target.tagName==='A') { event.preventDefault(); break; }
      target=target.parentNode;
    }
  },true);
  window.addEventListener('message',function(event) {
    var data=event.data;
    if(event.source!==parentWindow || !data || data.channel!==channel) return;
    if(data.type==='initialize' && data.value && typeof data.value.html==='string' && Array.isArray(data.value.fields)) initialize(data.value);
    if(data.type==='flush' && data.value && typeof data.value.id==='string') {
      if(!initialized || !session || Object.keys(pending).length) {
        send('flushed',{id:data.value.id,error:'Wait for the editor and image uploads to finish.'});
        return;
      }
      var changed=session.changed(sanitize(editor.summernote('code')));
      var html=changed===null?session.current():changed;
      if(html.length>5*1024*1024) send('flushed',{id:data.value.id,error:'This email exceeds the 5 MB editor limit.'});
      else send('flushed',{id:data.value.id,html:html});
    }
    if((data.type==='uploadResult' || data.type==='libraryResult') && data.value && pending[data.value.id]) {
      if(data.value.cancelled){delete pending[data.value.id];status.textContent='';return;}
      status.textContent=data.value.error || '';
      if(!readOnly && typeof data.value.url==='string' && /^https?:\/\//i.test(data.value.url)) {
        var id=data.value.id, imageRevision=revision, image=new Image();
        image.onload=function(){
          if(imageRevision!==revision || readOnly || !pending[id])return;
          if(data.type==='libraryResult')editor.summernote('restoreRange');
          editor.summernote('insertNode',image);
          delete pending[id];status.textContent='';
        };
        image.onerror=function(){
          if(imageRevision!==revision)return;
          delete pending[id];status.textContent='The uploaded image could not be loaded.';
        };
        image.alt=typeof data.value.alt==='string'?data.value.alt.slice(0,500):'';
        image.style.maxWidth='100%';image.style.height='auto';
        image.src=data.value.url;
      } else delete pending[data.value.id];
    }
  });
  send('ready',null);
}
