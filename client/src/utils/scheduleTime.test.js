import {scheduleCandidates,wallTimeForInstant} from './scheduleTime';
it('resolves ordinary time in a named timezone to an exact UTC instant',()=>{
 expect(scheduleCandidates('2026-11-09T09:00','Europe/London').choices.map(x=>x.value)).toEqual(['2026-11-09T09:00:00.000Z']);
 expect(wallTimeForInstant('2026-07-09T08:00:00Z','Europe/London')).toBe('2026-07-09T09:00');
});
it('rejects the spring clock-change gap instead of silently changing the hour',()=>{
 const result=scheduleCandidates('2026-03-29T01:30','Europe/London');
 expect(result.choices).toEqual([]);expect(result.error).toContain('does not exist');
});
it('offers both autumn instants rather than silently choosing one',()=>{
 const result=scheduleCandidates('2026-10-25T01:30','Europe/London');
 expect(result.choices.map(x=>x.value)).toEqual(['2026-10-25T00:30:00.000Z','2026-10-25T01:30:00.000Z']);
 expect(result.choices[0].label).toBe('UTC+01:00');expect(result.choices[1].label).toBe('UTC+00:00');
});
it('supports non-whole-hour zones and rejects invalid calendars and unknown zones',()=>{
 expect(scheduleCandidates('2026-11-09T09:00','Asia/Kathmandu').choices[0].value).toBe('2026-11-09T03:15:00.000Z');
 for(const value of ['', '2026-02-30T09:00','2026-01-01T25:00','2026-01-01T09:90'])expect(scheduleCandidates(value,'UTC').choices).toEqual([]);
 expect(scheduleCandidates('2026-11-09T09:00','Unknown/Nowhere').error).toContain('could not be verified');
});
