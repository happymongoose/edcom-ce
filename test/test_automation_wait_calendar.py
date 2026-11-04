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
                            self.assertEqual(result_local.date(), local.date() + timedelta(days=offsets[weekday]))
                            if offsets[weekday] == 0:
                                self.assertEqual(result, now.replace(tzinfo=None))
                            else:
                                self.assertEqual(result_local.strftime("%H:%M"), clock)
                                self.assertGreater(result, now.replace(tzinfo=None))
                            self.assertTrue(calendar_allowed(self.policy(mode, clock, zone), result))
                            cases += 1
        self.assertEqual(cases, 210)

    def test_friday_saturday_and_sunday_monday_boundaries(self):
        for stamp, mode, expected in [
            ("2026-11-06T23:59:59", "weekday", "2026-11-06T23:59:59"),
            ("2026-11-07T00:00:00", "weekday", "2026-11-09T09:00:00"),
            ("2026-11-08T23:59:59", "weekend", "2026-11-08T23:59:59"),
            ("2026-11-09T00:00:00", "weekend", "2026-11-14T09:00:00"),
            ("2026-12-31T12:00:00", "weekend", "2027-01-02T09:00:00"),
        ]:
            with self.subTest(stamp=stamp, mode=mode):
                self.assertEqual(calendar_deadline(self.policy(mode), datetime.fromisoformat(stamp)), datetime.fromisoformat(expected))

    def test_local_day_not_utc_day_controls_eligibility(self):
        now = datetime(2026, 11, 9, 0, 30)
        self.assertEqual(calendar_deadline(self.policy(zone="America/New_York"), now), datetime(2026, 11, 9, 14))
        self.assertEqual(calendar_deadline(self.policy("weekend", zone="America/New_York"), now), now)
        self.assertEqual(calendar_deadline(self.policy("weekend", zone="Asia/Tokyo"), datetime(2026, 11, 6, 23)), datetime(2026, 11, 6, 23))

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
