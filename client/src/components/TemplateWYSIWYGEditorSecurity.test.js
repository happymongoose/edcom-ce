import React from 'react';
import ReactDOM from 'react-dom';

const mockTiny={init:jest.fn(),remove:jest.fn()};
window.tinymce=mockTiny;
const TemplateWYSIWYGEditor=require('./TemplateWYSIWYGEditor').default;

afterEach(() => {mockTiny.init.mockClear();mockTiny.remove.mockClear();});

it('restricts executable content in TinyMCE independently of its HTML parser', () => {
  const root=document.createElement('div');
  ReactDOM.render(<TemplateWYSIWYGEditor fields={[]} data={{rawText:'<p>Owned</p>'}} update={() => {}} />,root);
  const options=mockTiny.init.mock.calls[0][0];
  expect(options.content_security_policy).toContain("script-src 'none'");
  expect(options.content_security_policy).toContain("frame-src 'none'");
  expect(options.content_security_policy).toContain("object-src 'none'");
  expect(options.content_security_policy).toContain("form-action 'none'");
  expect(options.content_security_policy).toContain("img-src http: https: data: blob:");
  expect(options.content_security_policy).toContain("style-src http: https: 'unsafe-inline'");
  ReactDOM.unmountComponentAtNode(root);
});

it('keeps initial content and edited HTML on the existing persistence path', () => {
  const root=document.createElement('div'),update=jest.fn(),handlers={};
  const editor={setContent:jest.fn(),getContent:() => '<p>Saved edit</p>',on:(name,fn) => {handlers[name]=fn;}};
  ReactDOM.render(<TemplateWYSIWYGEditor fields={[]} data={{rawText:'<p>Initial</p>'}} update={update} />,root);
  mockTiny.init.mock.calls[0][0].init_instance_callback(editor);
  expect(editor.setContent).toHaveBeenCalledWith('<p>Initial</p>');
  handlers.Change();
  expect(update).toHaveBeenCalledWith({rawText:{$set:'<p>Saved edit</p>'}});
  ReactDOM.unmountComponentAtNode(root);
});
