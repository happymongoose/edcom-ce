import parse from './parse';

const params = search => parse({props: {history: {location: {search}}}});

it('handles an empty route query', () => {
  expect(params('')).toEqual({});
});
it('preserves the broadcast and customer identifiers used in direct links', () => {
  expect(params('?id=owned-burner&isbc=true&page=2')).toEqual({id:'owned-burner',isbc:'true',page:'2'});
});
it('decodes a return link without splitting its embedded query', () => {
  expect(params('?returnto=%2Fbroadcasts%3Fsearch%3Dalpha%2526beta%26page%3D2').returnto)
    .toBe('/broadcasts?search=alpha%26beta&page=2');
});
it('preserves repeated and bracketed filter values', () => {
  expect(params('?tag=one&tag=two&filters[state]=draft')).toEqual({tag:['one','two'],filters:{state:'draft'}});
});
it('preserves unicode, spaces and empty values', () => {
  expect(params('?search=caf%C3%A9+schools&empty=')).toEqual({search:'café schools',empty:''});
});
it('does not allow URL fields to replace shared object prototypes', () => {
  const value=params('?__proto__[polluted]=yes&constructor[prototype][polluted]=yes&id=safe');
  expect(value.id).toBe('safe');
  expect(Object.prototype.hasOwnProperty.call(value,'__proto__')).toBe(false);
  expect(Object.prototype.hasOwnProperty.call(value,'constructor')).toBe(false);
  expect({}.polluted).toBe(undefined);
});
it('keeps hostile prototype array payloads ordinary objects', () => {
  const value=params('?categories[__proto__]=login&categories[__proto__]&categories[length]=42');
  expect(Array.isArray(value.categories)).toBe(false);
  expect(value.categories instanceof Array).toBe(false);
  expect(value.categories).toEqual({length:'42'});
});
