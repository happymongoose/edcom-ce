"""Validated calendar waits. All instants entering/leaving the engine are UTC."""
import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def validate_calendar(value):
    if not isinstance(value, dict) or set(value) != {"days", "time", "timezone"}:
        raise ValueError("Day waits require days, time and timezone.")
    if value["days"] not in ("weekday", "weekend"):
        raise ValueError("Choose weekday or weekend days.")
    if not isinstance(value["time"], str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value["time"]):
        raise ValueError("Choose a valid 24-hour release time.")
    zone = value["timezone"]
    if not isinstance(zone, str) or not zone or len(zone) > 100:
        raise ValueError("Choose a valid IANA timezone.")
    try:
        ZoneInfo(zone)
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError("Choose a valid IANA timezone.") from None
    return value


def _utc(now):
    return now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)


def calendar_allowed(value, now):
    validate_calendar(value)
    weekday = _utc(now).astimezone(ZoneInfo(value["timezone"])).weekday()
    return (weekday < 5) if value["days"] == "weekday" else (weekday >= 5)


def calendar_deadline(value, now):
    """Already-eligible days pass now; blocked days wait for the next date/time.

    DST gaps move forward by the offset change. Repeated times use their first
    occurrence. UTC round-trip also handles completely skipped local dates.
    """
    validate_calendar(value)
    instant = _utc(now)
    if calendar_allowed(value, instant):
        return instant.replace(tzinfo=None)
    zone = ZoneInfo(value["timezone"])
    local_date = instant.astimezone(zone).date()
    hour, minute = map(int, value["time"].split(":"))
    for offset in range(1, 15):
        date = local_date + timedelta(days=offset)
        if (date.weekday() < 5) != (value["days"] == "weekday"):
            continue
        candidate = datetime.combine(date, time(hour, minute), zone).replace(fold=0)
        candidate = candidate.astimezone(timezone.utc)
        if candidate > instant and calendar_allowed(value, candidate):
            return candidate.replace(tzinfo=None)
    raise ValueError("No valid date found for this day wait.")
