"""Account-scoped recorded campaign/automation clicks; transactional mail is excluded."""
import math
from datetime import datetime, timedelta, timezone
from dateutil.relativedelta import relativedelta

LAST_CLICK_PROP = '!marketing_clicked_at'
AUTOMATION_CLICK_PROP = '!!automation-click-ts'
CLICK_TYPES = ('clicked_any_marketing_email', 'not_clicked_any_marketing_email')


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def validate_lookback(value):
    if not isinstance(value, dict) or set(value) != {'amount', 'unit'}:
        raise ValueError('Choose a valid click-history lookback period.')
    amount, unit = value['amount'], value['unit']
    if unit not in ('days', 'months') or type(amount) is not int or not 1 <= amount <= (3650 if unit == 'days' else 120):
        raise ValueError('Use 1–3650 days or 1–120 months for the click-history period.')
    return value


def cutoff(value, now):
    validate_lookback(value)
    now = utc(now)
    return now - (timedelta(days=value['amount']) if value['unit'] == 'days' else relativedelta(months=value['amount']))


def matches(latest, lookback=None, now=None):
    now = utc(now or datetime.utcnow())
    return latest is not None and (lookback is None or latest >= cutoff(lookback, now).timestamp()) and latest <= now.timestamp()


def saved_click(props):
    if LAST_CLICK_PROP not in props:
        return None
    value = props[LAST_CLICK_PROP]
    if not isinstance(value, list) or len(value) != 1 or not isinstance(value[0], str):
        raise ValueError('Recorded click-history metadata is invalid; review this contact before using an inactivity rule.')
    try:
        stamp = float(value[0])
        if not math.isfinite(stamp) or not 0 <= stamp <= 253402300799:
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError('Recorded click-history metadata is invalid; review this contact before using an inactivity rule.') from None
    return stamp


def record_click(db, cid, contact_id, event_ts, now=None):
    # Preserve original/unique engagement timestamps and counters. This private
    # latest-click marker also handles a later click on an already counted link.
    stamp = max(0, min(utc(event_ts).timestamp(), utc(now or datetime.utcnow()).timestamp()))
    db.execute(f'''update contacts."contacts_{cid}" set props = jsonb_set(coalesce(props,'{{}}'::jsonb),
        array[%s], to_jsonb(array[%s]::text[]), true)
        where contact_id=%s and (case when (props->%s->>0) ~ '^[0-9]+([.][0-9]+)?$'
            then (props->%s->>0)::numeric else -1 end) < %s''',
        LAST_CLICK_PROP, str(stamp), contact_id, LAST_CLICK_PROP, LAST_CLICK_PROP, stamp)


def latest_contact_click(db, cid, contact_id, now=None):
    now = utc(now or datetime.utcnow())
    row = db.row(f'select props from contacts."contacts_{cid}" where contact_id=%s', contact_id)
    if row is None:
        raise ValueError('Contact not found while checking recorded click history.')
    recorded = saved_click(row[0] or {})
    # Materialize before any subsequent query on the shared cursor.
    historic = db.single(f'''select max(stamp) from (
        select max(ts)::double precision as stamp from contacts."contact_click_logs_{cid}"
            where contact_id=%s and ts <= %s
        union all
        select extract(epoch from max(ts))::double precision from automation_email_events
            where cid=%s and contact_id=%s and event_type='click' and ts <= %s
        ) activity''', contact_id, now.timestamp(), cid, contact_id, now)
    values = [float(value) for value in (recorded, historic) if value is not None and value <= now.timestamp()]
    return max(values) if values else None


def latest_row_click(row, now=None):
    now = utc(now or datetime.utcnow()).timestamp()
    values = [saved_click(row)]
    values.extend(event[0] for event in row.get('!!click-logs', []))
    values.extend(row.get(AUTOMATION_CLICK_PROP, []))
    values = [float(value) for value in values if value is not None and value <= now]
    return max(values) if values else None


def validate_segment_rules(parts, depth=0):
    if depth > 32 or not isinstance(parts, list):
        raise ValueError('Choose a valid list of segment rules.')
    for part in parts:
        if not isinstance(part, dict):
            raise ValueError('Choose a valid segment rule.')
        if part.get('type') == 'JourneyEngagement':
            if (part.get('action') not in ('opened', 'not_opened', 'clicked', 'not_clicked')
                    or part.get('scope') not in ('automation', 'funnel')
                    or not isinstance(part.get('journey_id'), str) or not part['journey_id'].strip()):
                raise ValueError('Choose an engagement condition and an automation or legacy funnel.')
        if part.get('type') == 'MarketingClicks':
            if part.get('action') not in ('clicked', 'not_clicked'):
                raise ValueError('Choose has or has not clicked for the email link activity rule.')
            if 'lookback' in part:
                validate_lookback(part['lookback'])
        if part.get('type') == 'Group':
            validate_segment_rules(part.get('parts') or [], depth+1)
        validate_segment_rules(part.get('addl') or [], depth+1)
