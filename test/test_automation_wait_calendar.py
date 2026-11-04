import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from api.automation_waits import calendar_deadline, calendar_allowed, validate_calendar


class TestCalendarWait(unittest.TestCase):
    def policy(self, days="weekday", time="09:00", zone="Europe/London"):
        return {"days": days, "time": time, "timezone": zone}

    def test_all_seven_days_times_and_timezones_against_day_offset_table(self):
        cases = 0
        for zone in ["Europe/London", "UTC", "America/New_York", "Australia/Sydney", "Asia/Tokyo"]:
            for weekday in range(7):
                local = datetime(2026, 10, 26, 12, 17, tzinfo=ZoneInfo(zone)) + timedelta(days=weekday)
                now = local.astimezone(timezone.utc)
                for mode, offsets in [("weekday", [0, 0, 0, 0, 0, 2, 1]), ("weekend", [5, 4, 3, 2, 1, 0, 0])]:
                    for clock in ["00:00", "09:00", "23:59"]:
                        with self.subTest(zone=zone, weekday=weekday, mode=mode, time=clock):
                            result = calendar_deadline(self.policy(mode, clock, zone), now)
                            result_local = result.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(zone))
                            expected_offset = offsets[weekday] if clock == "23:59" else ([1,1,1,1,3,2,1] if mode == "weekday" else [5,4,3,2,1,1,6])[weekday]
                            self.assertEqual(result_local.date(), local.date() + timedelta(days=expected_offset))
                            self.assertEqual(result_local.strftime("%H:%M"), clock)
                            self.assertGreater(result, now.replace(tzinfo=None))
                            self.assertTrue(calendar_allowed(self.policy(mode, clock, zone), result))
                            cases += 1
        self.assertEqual(cases, 210)

    def test_friday_saturday_and_sunday_monday_boundaries(self):
        for stamp, mode, expected in [
            ("2026-11-06T23:59:59", "weekday", "2026-11-09T09:00:00"),
            ("2026-11-07T00:00:00", "weekday", "2026-11-09T09:00:00"),
            ("2026-11-08T23:59:59", "weekend", "2026-11-14T09:00:00"),
            ("2026-11-09T00:00:00", "weekend", "2026-11-14T09:00:00"),
            ("2026-12-31T12:00:00", "weekend", "2027-01-02T09:00:00"),
        ]:
            with self.subTest(stamp=stamp, mode=mode):
                self.assertEqual(calendar_deadline(self.policy(mode), datetime.fromisoformat(stamp)), datetime.fromisoformat(expected))

    def test_local_day_not_utc_day_controls_eligibility(self):
        now = datetime(2026, 11, 9, 0, 30)
        self.assertEqual(calendar_deadline(self.policy(zone="America/New_York"), now), datetime(2026, 11, 9, 14))
        self.assertEqual(calendar_deadline(self.policy("weekend", zone="America/New_York"), now), datetime(2026, 11, 14, 14))
        self.assertEqual(calendar_deadline(self.policy("weekend", zone="Asia/Tokyo"), datetime(2026, 11, 6, 23)), datetime(2026, 11, 7, 0))

    def test_spring_and_autumn_clock_changes_use_selected_local_time(self):
        for now, expected in [(datetime(2027, 3, 27, 12), datetime(2027, 3, 29, 8)),
                              (datetime(2027, 10, 30, 12), datetime(2027, 11, 1, 9))]:
            self.assertEqual(calendar_deadline(self.policy(), now), expected)

    def test_gap_and_repeated_times_are_deterministic(self):
        zone = ZoneInfo("Asia/Gaza")
        # Gaza changes clocks on Saturdays, the next allowed weekend day.
        for now, clock, date in [(datetime(2026, 3, 27, 12), "02:30", datetime(2026, 3, 28, 2, 30)),
                                 (datetime(2026, 10, 23, 12), "01:30", datetime(2026, 10, 24, 1, 30))]:
            expected = date.replace(tzinfo=zone, fold=0).astimezone(timezone.utc).replace(tzinfo=None)
            self.assertEqual(calendar_deadline(self.policy("weekend", clock, "Asia/Gaza"), now), expected)
        # A whole skipped local date must not release onto a forbidden day.
        self.assertTrue(calendar_allowed(self.policy("weekend", "09:00", "Pacific/Apia"),
            calendar_deadline(self.policy("weekend", "09:00", "Pacific/Apia"), datetime(2011, 12, 29, 12))))

    def test_malformed_policy_never_defaults_to_immediate_release(self):
        invalid = [None, {}, {"days": "weekday"}, self.policy("holiday"), self.policy(time="24:00"),
                   self.policy(time="9:00"), self.policy(time="09:60"), self.policy(time="09:00:00"),
                   self.policy(zone="Mars/Nope"), self.policy(zone="../Europe/London"), self.policy(zone=""),
                   {**self.policy(), "extra": True}, self.policy(time=True), self.policy(zone=True)]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                calendar_deadline(value, datetime(2026, 11, 7, 12))

    def test_next_matching_time_before_exact_and_after_in_both_modes(self):
        for mode, date, next_date in [("weekday", "2026-11-02", "2026-11-03"), ("weekend", "2026-11-07", "2026-11-08")]:
            for now, expected in [(date+"T05:00:00", date+"T06:30:00"), (date+"T06:30:00", date+"T06:30:00"), (date+"T06:30:00.000001", next_date+"T06:30:00"), (date+"T12:00:00", next_date+"T06:30:00")]:
                with self.subTest(mode=mode, now=now):
                    self.assertEqual(calendar_deadline(self.policy(mode,"06:30"),datetime.fromisoformat(now)),datetime.fromisoformat(expected))

    def test_optional_date_time_and_day_restriction(self):
        now=datetime(2026,11,2,5)
        for policy, expected in [
            (self.policy("any","06:30"),datetime(2026,11,2,6,30)),
            ({**self.policy("any",""),"date":"2026-11-07"},datetime(2026,11,7)),
            ({**self.policy("weekday","06:30"),"date":"2026-11-07"},datetime(2026,11,9,6,30)),
            ({**self.policy("any","06:30"),"date":"2020-01-01"},datetime(2026,11,2,6,30)),
            (self.policy("weekday",""),now),
            (self.policy("weekend",""),datetime(2026,11,7)),
        ]:
            with self.subTest(policy=policy):self.assertEqual(calendar_deadline(policy,now),expected)
        for policy in [self.policy("any",""),{**self.policy(),"date":"2026-02-30"},{**self.policy(),"date":""},{**self.policy(),"date":True}]:
            with self.subTest(policy=policy),self.assertRaises(ValueError):calendar_deadline(policy,now)

    def test_late_worker_never_releases_before_selected_local_time(self):
        from api.automation_waits import calendar_release_allowed
        policy=self.policy(time="06:30")
        for now, expected in [(datetime(2026,11,3,5),False),(datetime(2026,11,3,6,30),True),(datetime(2026,11,3,7),True),(datetime(2026,11,7,7),False)]:
            self.assertEqual(calendar_release_allowed(policy,now),expected)

    def test_each_named_weekday_across_all_start_days_zones_and_times(self):
        names=["monday","tuesday","wednesday","thursday","friday","saturday","sunday"]
        cases=0
        for zone in ["Europe/London","UTC","America/New_York","Australia/Sydney","Asia/Tokyo"]:
            for start_day in range(7):
                local=datetime(2026,10,26,12,17,tzinfo=ZoneInfo(zone))+timedelta(days=start_day)
                now=local.astimezone(timezone.utc)
                for target,name in enumerate(names):
                    for clock in ["00:00","06:30","23:59"]:
                        with self.subTest(zone=zone, start=start_day, target=name, time=clock):
                            offset=(target-start_day)%7
                            if offset==0 and clock < "12:17":offset=7
                            expected=(local+timedelta(days=offset)).replace(hour=int(clock[:2]),minute=int(clock[3:]),second=0,microsecond=0)
                            self.assertEqual(calendar_deadline(self.policy(name,clock,zone),now),expected.astimezone(timezone.utc).replace(tzinfo=None))
                            cases+=1
        self.assertEqual(cases,735)
