# Calendar waits

Choose Weekdays (Mon–Fri) or Weekend days (Sat–Sun) in the Wait editor, then select a release time and an IANA timezone. Defaults are 09:00 and Europe/London.

- On an allowed local day, the contact continues immediately, even before the selected time.
- On a blocked day, it waits until the selected local time on the next allowed day.
- Delayed workers and resumed automations recheck the local day before releasing waiting contacts. If the allowed days have passed, the next allowed day is scheduled.
- Public holidays are not excluded. DST gaps move forward by the offset change; repeated times use their first occurrence.

Place this node immediately before each Send Email step needing the restriction. It controls workflow release; later steps, queue delays and mail transport affect actual delivery time.

Policies are pinned to active waits. Changing an occupied wait's day group, time or timezone produces a publish-review blocker. Existing duration and absolute-date waits retain their behaviour.

## Compatibility

Calendar waits use a distinct `wait_calendar` node type and a policy containing `days`, `time` and `timezone`. No database migrations or dependencies are added. Older workers reject the unknown type and hold the contact instead of interpreting it as a zero-duration wait. Code rollback therefore holds calendar-node execution until compatible code is restored. Do not rewrite those nodes or replay sends to work around it.

## Verification (2026-11-04)

Coverage includes all seven starting days and both modes, five timezones, three release times, local/UTC day boundaries, year boundaries, DST gaps and repeats, skipped dates, invalid policies, pause/resume, delayed automatic workers, loop budgets and occupied-wait publication safety. Isolated browser checks covered both modes, custom time/timezone, validation, cancel, save and reload. No production automation was published and no real email was sent.
