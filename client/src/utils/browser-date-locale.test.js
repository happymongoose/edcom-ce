import moment from 'moment';
import {browserDateFormat} from './browser-date-locale';

it('uses regional numeric date order with an unambiguous year', () => {
  const date = moment('2026-11-20T14:35:00');
  expect(date.format(browserDateFormat('en-GB'))).toBe('20/11/2026');
  expect(date.format(browserDateFormat('en-US'))).toBe('11/20/2026');
  expect(date.format(browserDateFormat('de-DE'))).toBe('20.11.2026');
  expect(date.format(browserDateFormat('ja-JP'))).toBe('2026/11/20');
  expect(date.format(browserDateFormat('invalid_locale'))).toBe('2026-11-20');
});

it('keeps ISO values and API date serialization unchanged', () => {
  expect(moment('2026-11-20T14:35:00Z').toISOString()).toBe('2026-11-20T14:35:00.000Z');
});
