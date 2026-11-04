# Calendar waits

Choose Wait until a date, time or day in the Wait editor. Select Any day, Weekdays (Mon–Fri), Weekend days (Sat–Sun), or an individual Monday–Sunday; optionally set an earliest date and release time, and select an IANA timezone. Defaults are 09:00 and Europe/London.

- The contact waits for the next matching local time. Today is used if allowed and the time has not passed; otherwise the next allowed day is used.
- An optional date is an inclusive earliest date. A blank time means the earliest instant matching the date and day restriction. Any day with neither date nor time is invalid.
- Delayed workers and resumed automations recheck the local day before releasing waiting contacts. If the allowed days have passed, the next allowed day is scheduled.
- Public holidays are not excluded. DST gaps move forward by the offset change; repeated times use their first occurrence.

Place this node immediately before each Send Email step needing the restriction. It controls workflow release; later steps, queue delays and mail transport affect actual delivery time.

Policies are pinned to active waits. Changing an occupied wait's day group, time or timezone produces a publish-review blocker. Existing duration and absolute-date waits retain their behaviour.

## Compatibility

Calendar waits use a distinct `wait_calendar` node type and a policy containing `days`, `time` and `timezone`. No database migrations or dependencies are added. Newly saved policies and newly started waits carry version 2. Earlier calendar workers reject this extra policy key and hold the contact, preventing fallback to the former immediate-on-allowed-day behaviour. Unstarted unversioned nodes adopt next-matching-time semantics on the new runtime; existing pinned deadlines are retained. Code rollback therefore holds calendar-node execution until compatible code is restored. Do not rewrite those nodes or replay sends to work around it.

## Verification (2026-11-04)

Coverage includes all seven starting days and both modes, five timezones, three release times, local/UTC day boundaries, year boundaries, DST gaps and repeats, skipped dates, invalid policies, pause/resume, delayed automatic workers, loop budgets and occupied-wait publication safety. Isolated browser checks covered both modes, custom time/timezone, validation, cancel, save and reload. No production automation was published and no real email was sent.

Named-day coverage adds 735 independent timezone/start-day/time cases and API scheduling/early-release checks for all seven named days.
