// Sort display labels without changing IDs, caller arrays or pinned choices.
export function compareLabels(a, b) {
  return String(a || '').toLowerCase().localeCompare(String(b || '').toLowerCase());
}
export function alphabeticalOptions(options) {
  const choices = (options || []).slice();
  const sortable = choices.filter(option => option.id !== '' && !option.pinned)
    .sort((a, b) => compareLabels(a.name, b.name));
  let index = 0;
  return choices.map(option => option.id === '' || option.pinned ? option : sortable[index++]);
}
export function alphabeticalSelect2Options(options) {
  const choices = (options || []).map(option => typeof option === 'object' && option !== null && option.children ?
    {...option, children: alphabeticalSelect2Options(option.children)} : option);
  const label = option => typeof option === 'string' ? option : option.text;
  const sortable = choices.filter(option => typeof option === 'string' || option.id !== '')
    .sort((a, b) => compareLabels(label(a), label(b)));
  let index = 0;
  return choices.map(option => typeof option !== 'string' && option.id === '' ? option : sortable[index++]);
}
