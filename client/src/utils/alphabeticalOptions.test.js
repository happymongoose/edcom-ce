import {alphabeticalOptions, alphabeticalSelect2Options} from './alphabeticalOptions';
it('sorts by visible labels without mutation and keeps placeholders and missing selections pinned', () => {
 const options=[{id:'',name:'Select'},{id:'z',name:'Zulu'},{id:'gone',name:'Selected item unavailable',pinned:true},{id:'a',name:'alpha'}];
 expect(alphabeticalOptions(options).map(o=>o.id)).toEqual(['','a','gone','z']);
 expect(options.map(o=>o.id)).toEqual(['','z','gone','a']);
});
it('sorts Select2 strings, labelled choices and group contents while preserving the blank option', () => {
 expect(alphabeticalSelect2Options(['Zulu','alpha'])).toEqual(['alpha','Zulu']);
 const data=[{id:'',text:''},{id:'z',text:'Zulu'},{text:'alpha group',children:[{id:'z',text:'Zulu'},{id:'a',text:'alpha'}]}];
 const result=alphabeticalSelect2Options(data);
 expect(result[0].id).toBe('');expect(result[1].text).toBe('alpha group');
 expect(result[1].children.map(o=>o.id)).toEqual(['a','z']);
 expect(data[2].children.map(o=>o.id)).toEqual(['z','a']);
});
