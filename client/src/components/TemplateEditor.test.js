import React from 'react';
import ReactDOM from 'react-dom';
import TestUtils from 'react-dom/test-utils';
import {ContentState, Editor, EditorState, Modifier, convertToRaw} from 'draft-js';
import {TextPartDisplay} from './TemplateEditor';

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
