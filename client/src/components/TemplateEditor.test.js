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
