import React from 'react';
import ReactDOM from 'react-dom';
import axios from 'axios';
import {MemoryRouter} from 'react-router-dom';
import Templates from './TransactionalTemplates';
jest.mock('../components/MenuNavbar',()=>({children})=><div>{children}</div>);
jest.mock('-!svg-react-loader!../svg/menu-icons/frontend-navigation-messages.svg',()=>()=>null,{virtual:true});
jest.mock('axios',()=>({get:jest.fn()}));
it('renders persisted rates and missing-data values on template cards',async()=>{
 const root=document.createElement('div');
 axios.get.mockImplementation(()=>Promise.resolve({data:[{id:'one',name:'Measured',engagement:{or_rate:.5,ctr:.25,cotr:.5}},{id:'two',name:'No deliveries'}]}));
 ReactDOM.render(<MemoryRouter><Templates user={{hasbeefree:false}} history={{location:{search:''}}} /></MemoryRouter>,root);
 await new Promise(resolve=>setTimeout(resolve,0));
 expect(root.textContent).toContain('OR 50.00% · CTR 25.00% · COTR 50.00%');
 expect(root.textContent).toContain('OR — · CTR — · COTR —');
 expect(root.textContent).toContain('Older sends without that identity are excluded');
 ReactDOM.unmountComponentAtNode(root);
});
