import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import {ContentState, Editor, EditorState, Modifier, RichUtils, convertToRaw} from 'draft-js';
import {TextPartDisplay,ImagePartDisplay,Viewer} from './TemplateEditor';
import LibraryButton from './ImageLibraryButton';

jest.mock('react-codemirror2', () => ({Controlled: () => null}));
jest.mock('react-select2-wrapper', () => () => null);
// jsdom lacks native Selection; browser selection is checked separately.
jest.mock('draft-js/lib/setDraftEditorSelection', () => () => {});

let root, editor, props;
const style = {selected: true, selectedCol: null, fontSize: 18, fontFamily: 'Arial',
  color: '#222222', linkColor: '#0000ff', linkUnderline: true, align: 'left', lineHeight: 1.4};
beforeEach(() => {
  root = document.createElement('div');root.className = 'white-box';document.body.appendChild(root);
  props = {id: 'text-fixture', content: convertToRaw(ContentState.createFromText('Select this text\nAnd this text')),
    fields: [], getPartStyles: () => style, getPartStylesDisplay: () => style,
    updatePart: jest.fn((id, value, cb) => cb && cb())};
  editor = ReactDOM.render(<TextPartDisplay {...props} />, root);
});
afterEach(() => {ReactDOM.unmountComponentAtNode(root);document.body.removeChild(root);});
function selectAll() {
  const state = editor.state.editorState, content = state.getCurrentContent();
  const selection = state.getSelection().merge({anchorKey: content.getFirstBlock().getKey(), anchorOffset: 0,
    focusKey: content.getLastBlock().getKey(), focusOffset: content.getLastBlock().getLength(), hasFocus: false});
  editor.handleChange(EditorState.acceptSelection(state, selection));
  return selection;
}
it('preserves multi-block selection and decorator identity without publishing selection-only changes', () => {
  const decorator = editor.state.editorState.getDecorator(), selection = selectAll();
  expect(props.updatePart).not.toHaveBeenCalled();
  ReactDOM.render(<TextPartDisplay {...props} unrelated="parent-render" />, root);
  const draft = TestUtils.findRenderedComponentWithType(editor, Editor);
  expect(draft.props.editorState.getDecorator()).toBe(decorator);
  expect(draft.props.editorState).toBe(editor.state.editorState);
  expect(draft.props.editorState.getSelection()).toEqual(selection);
  expect(root.querySelector('.glyphicon-bold').parentElement.disabled).toBe(false);
});
it('still publishes real text edits', () => {
  const state = editor.state.editorState;
  const content = Modifier.insertText(state.getCurrentContent(), state.getSelection(), 'New ');
  editor.handleChange(EditorState.push(state, content, 'insert-characters'));
  expect(props.updatePart).toHaveBeenCalledTimes(1);
  expect(props.updatePart.mock.calls[0][1].content.blocks[0].text).toBe('New Select this text');
});
it('adds a link to the saved selection without losing inline font sizes', () => {
  const selection = selectAll();
  editor.setFontSize({target: {type: 'number', value: '18'}});
  const before = convertToRaw(editor.state.editorState.getCurrentContent());
  editor.onLink();
  editor.handleChange(EditorState.acceptSelection(editor.state.editorState, selection.merge({focusKey: selection.getAnchorKey(), focusOffset: 0})));
  const focus = jest.spyOn(editor.editorRef, 'focus').mockImplementation(() => {});
  editor.onLinkConfirm('https://example.invalid/', '#0000ff', true);
  const after = convertToRaw(editor.state.editorState.getCurrentContent());
  expect(after.blocks.map(b => b.inlineStyleRanges)).toEqual(before.blocks.map(b => b.inlineStyleRanges));
  expect(after.blocks.every(b => b.entityRanges.length === 1)).toBe(true);
  expect(editor.state.editorState.getSelection().isCollapsed()).toBe(false);
  const anchor = root.querySelector('a[href="https://example.invalid/"]');
  expect(anchor.style.fontSize).toBe('inherit');
  expect(focus).toHaveBeenCalledTimes(1);
});
it('updates link defaults without changing decorator component identity', () => {
  const initial = editor.state.editorState.getDecorator().getComponentForKey('0.0');
  const nextStyle = {...style, linkColor: '#ff0000'};
  ReactDOM.render(<TextPartDisplay {...props} getPartStyles={() => nextStyle} />, root);
  const draft = TestUtils.findRenderedComponentWithType(editor, Editor);
  expect(draft.props.editorState.getDecorator().getComponentForKey('0.0')).toBe(initial);
});

function linkedSelection(start, end = start) {
  let state = editor.state.editorState;
  let content = state.getCurrentContent().createEntity('LINK', 'MUTABLE', {
    url: 'https://example.invalid/original', addTags: ['vip'], removeTags: ['pending'],
  });
  const key = content.getLastCreatedEntityKey();
  const range = state.getSelection().merge({anchorOffset: 7, focusOffset: 11});
  content = Modifier.applyEntity(content, range, key);
  state = EditorState.set(state, {currentContent: content});
  editor.handleChange(EditorState.acceptSelection(state, range.merge({anchorOffset: start, focusOffset: end, isBackward: start > end})));
}

[ [9, 9], [8, 10], [10, 8], [7, 11] ].forEach(([start, end]) => {
  it('edits the whole existing link from selection ' + start + ':' + end, () => {
    linkedSelection(start, end);
    expect(root.querySelector('[aria-label="Add or edit link"]').disabled).toBe(false);
    expect(editor.onLink()).toMatchObject({url: 'https://example.invalid/original', addTags: ['vip'], removeTags: ['pending']});
    expect(editor.linkSelection.getStartOffset()).toBe(7);
    expect(editor.linkSelection.getEndOffset()).toBe(11);
    jest.spyOn(editor.editorRef, 'focus').mockImplementation(() => {});
    editor.onLinkConfirm('https://example.invalid/changed', '#0000ff', true, {addTags: ['vip'], removeTags: ['pending']});
    const raw = convertToRaw(editor.state.editorState.getCurrentContent());
    expect(raw.blocks[0].entityRanges).toEqual([{offset: 7, length: 4, key: 0}]);
    expect(raw.entityMap[0].data.url).toBe('https://example.invalid/changed');
    expect(raw.blocks[0].text).toBe('Select this text');
  });
});

[ [6, 9], [9, 12], [6, 12], [12, 6] ].forEach(([start, end]) => {
  it('ignores a mixed linked and plain selection ' + start + ':' + end, () => {
    linkedSelection(start, end);
    expect(root.querySelector('[aria-label="Add or edit link"]').disabled).toBe(true);
    expect(editor.onLink()).toEqual({url: null});
  });
});

it('keeps selection gestures from selecting another block while allowing ordinary clicks', () => {
  const viewer = new Viewer({});
  const text = root.querySelector('.public-DraftEditor-content');
  viewer.onTextMouseDown({target: text});
  const outside = {target: root, stopPropagation: jest.fn()};
  viewer.onTextClick(outside);
  expect(outside.stopPropagation).toHaveBeenCalledTimes(1);
  viewer.onTextMouseDown({target: text});
  const inside = {target: text, stopPropagation: jest.fn()};
  viewer.onTextClick(inside);
  expect(inside.stopPropagation).not.toHaveBeenCalled();
  viewer.onTextMouseDown({target: root});
  outside.stopPropagation.mockClear(); viewer.onTextClick(outside);
  expect(outside.stopPropagation).not.toHaveBeenCalled();
});

function exportedParagraphs(texts, configure = () => {}) {
  const content = {...props.content, blocks: texts.map((text, i) => ({
    ...props.content.blocks[0], key: 'paragraph' + i, text,
  }))};
  configure(content);
  ReactDOM.render(<TextPartDisplay key="export-fixture" {...props} content={content}
    getPartStyles={() => ({...style, displayOnly: true})} />, root);
  return Array.from(root.querySelectorAll('p'));
}
it('exports a visible blank line when a paragraph ends with a soft break', () => {
  const paragraphs = exportedParagraphs(['First paragraph.\n', 'Next paragraph.']);
  expect(paragraphs.map(p => p.innerHTML)).toEqual(['First paragraph.<br>\n&nbsp;', 'Next paragraph.']);
  expect(paragraphs.every(p => p.style.margin === '0px')).toBe(true);
  expect(root.querySelector('.classic-text-editing')).toBe(null);
});
it('preserves multiple trailing breaks, including inside styled links', () => {
  const paragraphs = exportedParagraphs(['Linked text\n\n', 'Next paragraph.'], content => {
    content.entityMap = {0: {type: 'LINK', mutability: 'MUTABLE', data: {url: 'https://example.invalid/'}}};
    content.blocks[0].entityRanges = [{offset: 0, length: 13, key: 0}];
    content.blocks[0].inlineStyleRanges = [{offset: 0, length: 13, style: 'BOLD'}];
  });
  expect(paragraphs[0].querySelectorAll('br')).toHaveLength(2);
  expect(paragraphs[0].lastChild.textContent).toMatch(/\u00a0$/);
  expect(paragraphs[0].querySelector('a strong').textContent).toBe('Linked text\n\n');
});
it('keeps ordinary paragraphs, empty paragraphs and internal soft breaks unchanged', () => {
  const paragraphs = exportedParagraphs(['First\nline', '', 'Next paragraph.']);
  expect(paragraphs.map(p => p.innerHTML)).toEqual(['First<br>\nline', '&nbsp;', 'Next paragraph.']);
});
it('preserves newline-only blocks without modifying the saved Draft content', () => {
  const paragraphs = exportedParagraphs(['\n', '\n\n', 'Next paragraph.']);
  expect(paragraphs.map(p => p.innerHTML)).toEqual(['<br>\n&nbsp;', '<br>\n<br>\n&nbsp;', 'Next paragraph.']);
  const instance = TestUtils.findRenderedComponentWithType(
    ReactDOM.render(<TextPartDisplay key="export-fixture" {...props} />, root), TextPartDisplay);
  expect(convertToRaw(instance.state.editorState.getCurrentContent()).blocks.map(b => b.text))
    .toEqual(['\n', '\n\n', 'Next paragraph.']);
});

it('pastes paragraphs as separate blocks, preserving blank lines and trailing breaks after later edits', () => {
  selectAll();
  expect(editor.handlePastedText('First\r\n\r\nSecond\rThird\n', '<p>ignored formatting</p>', editor.state.editorState)).toBe('handled');
  let state = editor.state.editorState, content = state.getCurrentContent();
  expect(content.getBlocksAsArray().map(b => b.getText())).toEqual(['First', '', 'Second', 'Third', '']);
  const block = content.getBlocksAsArray()[2];
  const selection = state.getSelection().merge({anchorKey: block.getKey(), focusKey: block.getKey(), anchorOffset: 0, focusOffset: 0});
  editor.handleChange(EditorState.push(state, Modifier.insertText(content, selection, 'Edited '), 'insert-characters'));
  expect(editor.state.editorState.getCurrentContent().getBlocksAsArray().map(b => b.getText()))
    .toEqual(['First', '', 'Edited Second', 'Third', '']);
  editor.handleChange(EditorState.undo(editor.state.editorState));
  expect(editor.state.editorState.getCurrentContent().getPlainText()).toBe('First\n\nSecond\nThird\n');
});
it('handles bold, italic and underline commands without changing text or line breaks', () => {
  selectAll();
  const text = editor.state.editorState.getCurrentContent().getPlainText();
  ['bold', 'italic', 'underline'].forEach(command => expect(editor.handleKeyCommand(command, editor.state.editorState)).toBe('handled'));
  const blocks = convertToRaw(editor.state.editorState.getCurrentContent()).blocks;
  blocks.forEach(block => expect(block.inlineStyleRanges.map(r => r.style).sort()).toEqual(['BOLD', 'ITALIC', 'UNDERLINE']));
  expect(editor.state.editorState.getCurrentContent().getPlainText()).toBe(text);
  expect(editor.handleKeyCommand('unsupported-command', editor.state.editorState)).toBe('not-handled');
});
it('toggles list types across the saved selection and back without losing inline styles', () => {
  selectAll();editor.onBold();
  const before = convertToRaw(editor.state.editorState.getCurrentContent());
  editor.onList('unordered-list-item');
  expect(convertToRaw(editor.state.editorState.getCurrentContent()).blocks.map(b => b.type)).toEqual(['unordered-list-item', 'unordered-list-item']);
  editor.onList('ordered-list-item');
  expect(convertToRaw(editor.state.editorState.getCurrentContent()).blocks.map(b => b.type)).toEqual(['ordered-list-item', 'ordered-list-item']);
  editor.onList('ordered-list-item');
  expect(convertToRaw(editor.state.editorState.getCurrentContent()).blocks.map(b => b.type)).toEqual(['unstyled', 'unstyled']);
  expect(convertToRaw(editor.state.editorState.getCurrentContent()).blocks.map(b => b.inlineStyleRanges)).toEqual(before.blocks.map(b => b.inlineStyleRanges));
});
it('pastes list items with the current inline style and list depth', () => {
  editor.handleChange(RichUtils.toggleBlockType(editor.state.editorState, 'ordered-list-item'));
  editor.handleChange(RichUtils.toggleInlineStyle(editor.state.editorState, 'BOLD'));
  editor.handlePastedText('One\nTwo', null, editor.state.editorState);
  const blocks = convertToRaw(editor.state.editorState.getCurrentContent()).blocks;
  expect(blocks[0].type).toBe('ordered-list-item');expect(blocks[1].type).toBe('ordered-list-item');
  expect(blocks[0].inlineStyleRanges).toContainEqual({offset: 0, length: 3, style: 'BOLD'});
  expect(blocks[1].inlineStyleRanges).toContainEqual({offset: 0, length: 3, style: 'BOLD'});
});
it('exits an empty list item with Enter and preserves Shift+Enter as a soft break', () => {
  const empty = EditorState.createWithContent(ContentState.createFromText(''));
  editor.handleChange(RichUtils.toggleBlockType(empty, 'unordered-list-item'));
  expect(editor.handleReturn({shiftKey: false}, editor.state.editorState)).toBe('handled');
  expect(editor.state.editorState.getCurrentContent().getFirstBlock().getType()).toBe('unstyled');
  expect(editor.handleReturn({shiftKey: true}, editor.state.editorState)).toBe('handled');
  expect(editor.state.editorState.getCurrentContent().getFirstBlock().getText()).toBe('\n');
});
it('exports semantic lists with inherited typography and no paragraph-spacing changes', () => {
  const content = {...props.content, blocks: props.content.blocks.map(b => ({...b, type: 'unordered-list-item'}))};
  const display = {...style, displayOnly: true};
  ReactDOM.render(<TextPartDisplay key="list-export" {...props} content={content} getPartStyles={() => display} getPartStylesDisplay={() => display}/>, root);
  const list = root.querySelector('ul');expect(list).not.toBe(null);expect(list.querySelectorAll('li')).toHaveLength(2);
  [list, ...Array.from(list.querySelectorAll('li'))].forEach(el => {
    expect(el.style.fontFamily).toBe('inherit');expect(el.style.fontSize).toBe('inherit');expect(el.style.lineHeight).toBe('inherit');
  });
});

it('replaces selected text with a soft break instead of failing on Shift+Enter', () => {
  selectAll();
  expect(editor.handleReturn({shiftKey: true}, editor.state.editorState)).toBe('handled');
  expect(editor.state.editorState.getCurrentContent().getPlainText()).toBe('\n');
  expect(editor.state.editorState.getSelection().isCollapsed()).toBe(true);
});

it('keeps the selected classic text toolbar reachable without exporting editor controls',()=>{
 expect(root.querySelector('.classic-floating-toolbar')).not.toBe(null);
 ReactDOM.render(<TextPartDisplay {...props} displayOnly getPartStyles={()=>Object.assign({},style,{displayOnly:true,selected:false})}/>,root);
 expect(root.querySelector('.classic-floating-toolbar')).toBe(null);
 expect(root.textContent).toContain('Select this text');
});

it('reuses a library image in the correct structured block and exports its alternative text',()=>{
 const imageProps={id:'owned-image',src:'https://owned.example/i/original.png',width:240,height:60,scale:100,align:'left',selected:true,selectedCol:null,
  marginTop:0,marginBottom:0,marginLeft:0,marginRight:0,paddingTop:0,paddingBottom:0,paddingLeft:0,paddingRight:0,
  updatePart:jest.fn(),getPartStyles:p=>p,getPartStylesDisplay:p=>p};
 const imageEditor=ReactDOM.render(<ImagePartDisplay {...imageProps}/>,root);
 const picker=TestUtils.findRenderedComponentWithType(imageEditor,LibraryButton);
 picker.props.onSelect({url:'https://owned.example/i/reused.png',width:120,height:30,alt:'Reusable signature'});
 expect(imageProps.updatePart).toHaveBeenCalledWith('owned-image',{src:'https://owned.example/i/reused.png',width:120,height:30,alt:'Reusable signature'});
 ReactDOM.render(<ImagePartDisplay {...imageProps} displayOnly alt="Saved signature"/>,root);
 expect(root.querySelector('img').getAttribute('alt')).toBe('Saved signature');
 expect(root.querySelector('.edit-toolbar')).toBe(null);
 expect(root.textContent).not.toContain('Image library');
});

it('round-trips block text link actions through Draft data, HTML export, reopening and undo', () => {
  selectAll();editor.onLink();
  jest.spyOn(editor.editorRef,'focus').mockImplementation(()=>{});
  editor.onLinkConfirm('https://example.invalid/tagged','#123456',false,{addTags:['interested'],removeTags:['pending']});
  const saved=convertToRaw(editor.state.editorState.getCurrentContent());
  expect(editor.onLink().addTags).toEqual(['interested']);
  expect(root.querySelector('a[href="https://example.invalid/tagged"]').getAttribute('data-edcom-add-tags')).toBe('["interested"]');
  ReactDOM.render(<TextPartDisplay key="reopened" {...props} content={saved}
    getPartStyles={()=>({...style,displayOnly:true})}/>,root);
  const anchor=root.querySelector('a');
  expect(anchor.getAttribute('data-edcom-add-tags')).toBe('["interested"]');
  expect(anchor.getAttribute('data-edcom-remove-tags')).toBe('["pending"]');
  expect(anchor.style.color).toBe('rgb(18, 52, 86)');
  const undone=EditorState.undo(editor.state.editorState);
  expect(undone.getCurrentContent().getBlockMap().some(block=>block.getCharacterList().some(ch=>ch.getEntity()!==null))).toBe(false);
});

it('exports image and button action attributes and clears actions when unlinking',()=>{
  const TemplateEditor=require('./TemplateEditor').default;
  const template=new TemplateEditor({data:{parts:[],bodyStyle:{version:3}},fields:[],user:{},update:jest.fn()});
  for(const type of ['Image','Button']){
    const part={id:type,type,link:'https://example.invalid/owned',src:'https://example.invalid/image.png',text:'Owned button',
      addTags:['interested'],removeTags:['pending']};
    const html=template.getDisplayHTML(part),doc=document.createElement('div');doc.innerHTML=html;
    const anchor=doc.querySelector('a');expect(anchor).not.toBe(null);
    expect(anchor.getAttribute('data-edcom-add-tags')).toBe('["interested"]');
    expect(anchor.getAttribute('data-edcom-remove-tags')).toBe('["pending"]');
  }
  const image=new ImagePartDisplay({...props,link:'https://example.invalid/',addTags:['old']});
  image.onLinkConfirm('https://example.invalid/new',undefined,undefined,{addTags:['new'],removeTags:[]});
  expect(props.updatePart).toHaveBeenLastCalledWith(props.id,{link:'https://example.invalid/new',addTags:['new'],removeTags:[]});
  image.onUnlink();expect(props.updatePart).toHaveBeenLastCalledWith(props.id,{link:'',addTags:[],removeTags:[]});
});

it('keeps authenticated HTML image previews out of saved email HTML, including nested blocks', () => {
  const TemplateEditor = require('./TemplateEditor').default;
  const source = 'https://images.example.invalid/footer.png?version=2&color=blue';
  const part = {id: 'footer-html', type: 'HTML', customHtml:
    '<img alt="footer" src="' + source.replace(/&/g, '&amp;') + '" onerror="window.footerCanary=1"><script>window.footerCanary=1</script>'};
  const oldLocal = Object.getOwnPropertyDescriptor(window, 'localStorage');
  const oldSession = Object.getOwnPropertyDescriptor(window, 'sessionStorage');
  Object.defineProperty(window, 'localStorage', {configurable: true, value: {uid: 'fixture-user', cookieid: 'fixture-cookie-never-export'}});
  Object.defineProperty(window, 'sessionStorage', {configurable: true, value: {impersonateid: 'fixture-customer'}});
  try {
    const data = {parts: [part], bodyStyle: {version: 3}};
    const template = ReactDOM.render(<TemplateEditor data={data} fields={[]} user={{}} update={jest.fn()} />, root);
    const preview = root.querySelector('.part-display img[alt="footer"]');
    expect(preview.getAttribute('src')).toContain('/api/htmlpreviewimage?');
    expect(preview.getAttribute('src')).toContain('cookieid=fixture-cookie-never-export');
    for (const block of [part, {id: 'columns', type: 'Columns', parts: [[part], []], widths: [50, 50]}]) {
      const html = template.getDisplayHTML(block), exported = document.createElement('div');
      exported.innerHTML = html;
      expect(exported.querySelector('img[alt="footer"]').getAttribute('src')).toBe(source);
      expect(html).not.toMatch(/htmlpreviewimage|cookieid|fixture-cookie|fixture-user|impersonate/);
      expect(html).not.toMatch(/onerror|<script/i);
    }
    expect(part.customHtml).toContain(source.replace(/&/g, '&amp;'));
    expect(window.footerCanary).toBe(undefined);
  } finally {
    if (oldLocal) Object.defineProperty(window, 'localStorage', oldLocal); else delete window.localStorage;
    if (oldSession) Object.defineProperty(window, 'sessionStorage', oldSession); else delete window.sessionStorage;
  }
});
