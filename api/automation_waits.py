"""Validated calendar waits. All instants entering/leaving the engine are UTC."""
import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DAY_NUMBERS = {name: index for index, name in enumerate(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"))}


def _day_allowed(days, weekday):
    return days == "any" or (weekday < 5 if days == "weekday" else weekday >= 5 if days == "weekend" else weekday == DAY_NUMBERS[days])


def validate_calendar(value):
    if not isinstance(value, dict) or not {"days", "time", "timezone"} <= set(value) or set(value) - {"days", "time", "timezone", "date", "version"}:
        raise ValueError("Day waits require days, time and timezone.")
    if "version" in value and (type(value["version"]) is not int or value["version"] != 2):
        raise ValueError("Unsupported calendar schedule version.")
    if value["days"] not in ("any", "weekday", "weekend", *DAY_NUMBERS):
        raise ValueError("Choose a valid day restriction.")
    if not isinstance(value["time"], str) or (value["time"] != "" and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value["time"])):
        raise ValueError("Choose a valid 24-hour release time.")
    if "date" in value:
        try:
            if not isinstance(value["date"], str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value["date"]):
                raise ValueError()
            datetime.strptime(value["date"], "%Y-%m-%d")
        except ValueError:
            raise ValueError("Choose a valid earliest date.") from None
    if value["days"] == "any" and not value["time"] and not value.get("date"):
        raise ValueError("Choose a date, time or day restriction.")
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
    return _day_allowed(value["days"], weekday)


def calendar_deadline(value, now):
    """Next matching local date/time, including today when still available.

    Date is an inclusive lower bound. Blank time means the first allowed instant.
    DST gaps move forward by the offset change; repeated times use their first
    occurrence. Returned deadlines are naive UTC, like existing absolute waits.
    """
    validate_calendar(value)
    instant = _utc(now)
    zone = ZoneInfo(value["timezone"])
    local_date = instant.astimezone(zone).date()
    earliest = datetime.strptime(value["date"], "%Y-%m-%d").date() if value.get("date") else local_date
    start = max(local_date, earliest)
    if not value["time"] and start == local_date and calendar_allowed(value, instant):
        return instant.replace(tzinfo=None)
    hour, minute = map(int, (value["time"] or "00:00").split(":"))
    for offset in range(15):
        try:
            date = start + timedelta(days=offset)
        except OverflowError:
            break
        if not _day_allowed(value["days"], date.weekday()):
            continue
        candidate = datetime.combine(date, time(hour, minute), zone).replace(fold=0).astimezone(timezone.utc)
        if candidate >= instant and calendar_allowed(value, candidate) and candidate.astimezone(zone).date() >= earliest:
            return candidate.replace(tzinfo=None)
    raise ValueError("No valid date found for this day wait.")


def calendar_release_allowed(value, now):
    """Permit late processing on an allowed day, but never before today's time."""
    validate_calendar(value)
    local = _utc(now).astimezone(ZoneInfo(value["timezone"]))
    if not calendar_allowed(value, now) or (value.get("date") and local.date().isoformat() < value["date"]):
        return False
    if not value["time"]:
        return True
    hour, minute = map(int, value["time"].split(":"))
    release = datetime.combine(local.date(), time(hour, minute), local.tzinfo).replace(fold=0).astimezone(timezone.utc)
    return _utc(now) >= release
