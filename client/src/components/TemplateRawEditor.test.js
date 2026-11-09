import React from 'react';
import ReactDOM from 'react-dom';
import TemplateRawEditor from './TemplateRawEditor';

jest.mock('split.js',()=>()=>({destroy:jest.fn()}));
jest.mock('react-codemirror2',()=>({Controlled:class extends require('react').Component {
 componentDidMount(){this.props.editorDidMount({});}
 render(){return <div aria-label="Owned code editor fixture"/>;}
}}));

it('enables image selection when the editor is ready without requiring a focus or edit first, while respecting read-only access',()=>{
 const root=document.createElement('div');document.body.appendChild(root);
 const props={data:{rawText:'<p>Owned fixture</p>'},update:jest.fn()};
 ReactDOM.render(<TemplateRawEditor {...props}/>,root);
 const button=()=>[...root.querySelectorAll('button')].find(b=>b.textContent==='Image library…');
 expect(button().disabled).toBe(false);
 ReactDOM.render(<TemplateRawEditor {...props} readOnly/>,root);
 expect(button().disabled).toBe(true);
 ReactDOM.unmountComponentAtNode(root);root.remove();
});
