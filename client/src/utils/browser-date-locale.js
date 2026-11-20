import moment from 'moment';

// Match the browser's preferred region without changing API/ISO date formats
// or the account timezone. Numeric dates always include a four-digit year.
export function browserDateFormat(locales) {
  try {
    return new Intl.DateTimeFormat(locales, {
      year: 'numeric', month: '2-digit', day: '2-digit', calendar: 'gregory', numberingSystem: 'latn'
    }).formatToParts(new Date(2026, 10, 20)).map(part => {
      return {year: 'YYYY', month: 'MM', day: 'DD'}[part.type] || ('[' + part.value + ']');
    }).join('');
  } catch (error) {
    return 'YYYY-MM-DD';
  }
}

// The browser region can differ from navigator.languages (for example, UK
// regional dates with US English as the page language). Use its Intl default.
const format = browserDateFormat();
moment.updateLocale('en', {longDateFormat: {L: format, l: format}});
