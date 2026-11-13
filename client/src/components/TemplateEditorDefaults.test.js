import React from 'react';
import ReactDOM from 'react-dom';
import update from 'immutability-helper';
import TemplateEditor, {ReadOnlyTemplateEditor} from './TemplateEditor';
import TemplateRawEditor from './TemplateRawEditor';
import TemplateBeefreeEditor from './TemplateBeefreeEditor';

jest.mock('split.js', () => () => ({destroy: () => {}}));
jest.mock('react-codemirror2', () => ({Controlled: () => null}));
jest.mock('react-select2-wrapper', () => () => null);
jest.mock('draft-js/lib/setDraftEditorSelection', () => () => {});

function editorFor(data, designType, form) {
  const props={data,designType,form,fields:[],user:{companyname:'Owned fixture'}};
  props.update=(spec,callback) => {props.data=update(props.data,spec);if(callback)callback();};
  return new TemplateEditor(props);
}

it('opens a minimal desktop draft using existing style defaults without changing its data', () => {
  const data={name:'Minimal',rawText:'preserve this'},editor=editorFor(data);
  expect(editor.getBodyStyles().fontSize).toBe(16);
  expect(editor.getBodyStyles().backgroundColor).toBe('#ffffff');
  expect(editor.getParts()).toEqual([]);
  expect(data).toEqual({name:'Minimal',rawText:'preserve this'});
});
it('opens mobile view when the imported draft has no mobile object', () => {
  const editor=editorFor({parts:[],bodyStyle:{fontSize:21}},'mobile');
  expect(editor.getParts()).toEqual([]);
  expect(editor.getBodyStyles().fontSize).toBe(16);
});
it('adds the first component when parts are absent and preserves unrelated content', () => {
  const editor=editorFor({name:'Minimal',rawText:'preserve'});
  editor.updateParts({$push:[{id:'first',type:'Invisible'}]});
  expect(editor.props.data.parts).toEqual([{id:'first',type:'Invisible'}]);
  expect(editor.props.data.rawText).toBe('preserve');
});
it('creates mobile editing state without changing the desktop design', () => {
  const desktop=[{id:'desktop',type:'Invisible'}];
  const editor=editorFor({parts:desktop,bodyStyle:{fontSize:21}},'mobile');
  editor.updateParts({$push:[{id:'mobile',type:'Invisible'}]});
  editor.setBodyStyle('fontSize',20);
  expect(editor.props.data.parts).toBe(desktop);
  expect(editor.props.data.bodyStyle.fontSize).toBe(21);
  expect(editor.props.data.mobile.parts[0].id).toBe('mobile');
  expect(editor.props.data.mobile.bodyStyle.fontSize).toBe(20);
});
it('creates missing body styles and retains custom existing style keys', () => {
  const editor=editorFor({parts:[]});
  editor.setBodyStyle('fontSize',19);
  expect(editor.props.data.bodyStyle.fontSize).toBe(19);
  editor.props.data.bodyStyle.marker='retained';
  editor.setBodyStyle('color','#123456');
  expect(editor.props.data.bodyStyle.marker).toBe('retained');
  expect(editor.props.data.bodyStyle.fontSize).toBe(19);
});
it('preserves legacy and version-three part padding rules', () => {
  const modern=editorFor({parts:[],bodyStyle:{version:3,paddingTop:31}});
  expect(modern.getBodyStyles(true).paddingTop).toBe(0);
  const legacy=editorFor({parts:[],bodyStyle:{version:2,paddingTop:31}});
  expect(legacy.getBodyStyles(true).paddingTop).toBe(10);
});
it('does not mutate shared defaults when rendering a previous preview', () => {
  const first=new ReadOnlyTemplateEditor({data:{parts:[],bodyStyle:{color:'#ff0000'}}});
  expect(first.getBodyProps().color).toBe('#ff0000');
  const next=new ReadOnlyTemplateEditor({data:{parts:[]}});
  expect(next.getBodyProps().color).toBe('#333333');
});
for (const raw of [true,false]) {
  it('isolates '+(raw?'raw':'structured')+' stored HTML from the application document', () => {
    const root=document.createElement('div');document.body.appendChild(root);
    const html='<div id="untrusted-email-marker">Owned preview</div><script>parent.document.body.setAttribute("data-preview-escape","yes")</script>';
    const data=raw?{type:'raw',rawText:html}:{parts:[{type:'Text',html}],bodyStyle:{version:3}};
    try {
      ReactDOM.render(<ReadOnlyTemplateEditor data={data} noPopups />,root);
      const frame=root.querySelector('iframe');
      expect(frame).not.toBe(null);
      expect(frame.hasAttribute('sandbox')).toBe(true);
      expect(frame.getAttribute('sandbox').split(/\s+/)).not.toContain('allow-scripts');
      expect(frame.getAttribute('srcdoc')).toContain('Owned preview');
      expect(root.querySelector('#untrusted-email-marker')).toBe(null);
      expect(document.body.getAttribute('data-preview-escape')).toBe(null);
    } finally {ReactDOM.unmountComponentAtNode(root);document.body.removeChild(root);}
  });
}

for (const kind of ['raw','beefree']) {
  it('blocks scripts in the '+kind+' editor preview', () => {
    const root=document.createElement('div');document.body.appendChild(root);
    const html='<p>Owned preview</p><img src="missing" onerror="parent.document.body.dataset.previewEscape=1">';
    const data={rawText:kind==='beefree'?JSON.stringify({html}):html};
    const Component=kind==='beefree'?TemplateBeefreeEditor:TemplateRawEditor;
    try {
      ReactDOM.render(<Component data={data} readOnly fields={[]} user={{id:'owned',fullname:'Owned'}} update={() => {}} />,root);
      const frame=root.querySelector('iframe');
      expect(frame.hasAttribute('sandbox')).toBe(true);
      expect(frame.getAttribute('sandbox')).toBe('');
      expect(frame.getAttribute('srcdoc')).toContain('Owned preview');
      expect(root.querySelector('img')).toBe(null);
    } finally {ReactDOM.unmountComponentAtNode(root);document.body.removeChild(root);}
  });
}

it('initialises a minimal email without requiring pre-created arrays or styles', () => {
  const editor=editorFor({initialize:true,rawText:'retained'});
  expect(editor.props.data.initialize).toBe(false);
  expect(editor.props.data.parts.length).toBe(2);
  expect(editor.props.data.parts[1].footer).toBe(true);
  expect(editor.props.data.rawText).toBe('retained');
});
it('initialises a minimal form and its independent mobile design', () => {
  const editor=editorFor({initialize:true},undefined,true);
  expect(editor.props.data.parts.length).toBe(2);
  expect(editor.props.data.mobile.parts.length).toBe(2);
  expect(editor.props.data.mobile.parts).not.toBe(editor.props.data.parts);
  expect(editor.props.data.mobile.bodyStyle.bodyType).toBe('full');
});

for (const kind of ['raw', 'beefree', 'structured']) {
  it('preserves styled heatmap statistics for '+kind+' previews inside their sandbox', () => {
    const root=document.createElement('div');document.body.appendChild(root);
    const html='<a href="https://example.invalid/first">First</a><a href="https://example.invalid/second">Second</a>';
    const data={linkclicks:[3,1],bodyStyle:{version:3}};
    if(kind==='raw')Object.assign(data,{type:'raw',rawText:html});
    else if(kind==='beefree')Object.assign(data,{type:'beefree',rawText:JSON.stringify({html})});
    else data.parts=[{type:'Text',html}];
    try {
      ReactDOM.render(<ReadOnlyTemplateEditor data={data} />,root);
      const frame=root.querySelector('iframe'),content=frame.getAttribute('srcdoc');
      expect(content).toContain('<style>');
      expect(content).toContain('.popover.black-popover');
      expect(content).toContain('75% (3)');
      expect(content).toContain('25% (1)');
      expect(frame.getAttribute('sandbox')).not.toContain('allow-scripts');
      expect(root.querySelector('.popover')).toBe(null);
    } finally {ReactDOM.unmountComponentAtNode(root);document.body.removeChild(root);}
  });
}

it('preserves BeeFree responsive documents without adding a fixed legacy-width table',()=>{
  const root=document.createElement('div');document.body.appendChild(root);
  const html='<!doctype html><html><head><meta name="viewport" content="width=device-width"><style>@media(max-width:670px){.column{width:100%!important}}</style></head><body><p>Owned mobile preview</p><script>window.previewCanary=1</script></body></html>';
  try{
    ReactDOM.render(<ReadOnlyTemplateEditor data={{type:'beefree',rawText:JSON.stringify({html,json:{page:{}}})}} noPopups/>,root);
    const frame=root.querySelector('iframe');expect(frame.getAttribute('srcdoc')).toBe(html);expect(frame.getAttribute('sandbox')).toBe('allow-same-origin');expect(frame.getAttribute('sandbox')).not.toContain('allow-scripts');
  }finally{ReactDOM.unmountComponentAtNode(root);root.remove();}
});
