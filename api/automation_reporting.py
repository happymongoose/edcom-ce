"""Read-only, customer-scoped aggregate reporting for external funnel dashboards."""
import re
from datetime import datetime, timedelta, timezone
import falcon
from .shared.crud import check_noadmin

def identifiers(raw):
    if not isinstance(raw, str) or len(raw) > 2600:
        raise falcon.HTTPBadRequest(title="Invalid automation IDs")
    values = list(dict.fromkeys(re.split(r"[\s,]+", raw.strip())))
    if not 1 <= len(values) <= 25 or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", v) for v in values):
        raise falcon.HTTPBadRequest(title="Use 1 to 25 automation IDs")
    return values

def period(start, end):
    try:
        values = []
        for raw in (start, end):
            if not isinstance(raw, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:Z|[+-]\d\d:\d\d)", raw):
                raise ValueError()
            at = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if at.tzinfo is None:
                raise ValueError()
            values.append(at.astimezone(timezone.utc))
        if not values[0] < values[1] or values[1] - values[0] > timedelta(days=367):
            raise ValueError()
        return values
    except (ValueError, TypeError):
        raise falcon.HTTPBadRequest(title="Use an explicit date range of at most one year")

REPLY_SQL = """
    select count(distinct r.contact_id), count(*)
    from automation_replies p
    join automation_reply_routes r on r.cid=p.cid and r.id=p.route_id
    where p.cid=%s and r.automation_id=any(%s)
      and coalesce(r.data->>'message_kind','automation')='automation'
      and p.data->>'qualifying'='true'
      and p.received_at >= %s and p.received_at < %s
"""

class Automations:
    def on_get(self, req, resp):
        check_noadmin(req, api=True)
        db = req.context["db"]
        rows = list(db.execute("select id,data->>'name' from automations where cid=%s order by id limit 501", db.get_cid()))
        req.context["result"] = {"complete": len(rows) <= 500,
            "automations": [{"id": r[0], "name": r[1] or r[0]} for r in rows[:500]]}
        resp.set_header("Cache-Control", "no-store")

class AutomationReplies:
    def on_get(self, req, resp):
        check_noadmin(req, api=True)
        ids = identifiers(req.get_param("automation_ids"))
        raw_start, raw_end = req.get_param("start"), req.get_param("end")
        start, end = period(raw_start, raw_end)
        db = req.context["db"]
        cid = db.get_cid()
        rows = list(db.execute("select id,data->>'name' from automations where cid=%s and id=any(%s) order by id", cid, ids))
        if set(r[0] for r in rows) != set(ids):
            raise falcon.HTTPNotFound(title="One or more automations are unavailable")
        counts = db.row(REPLY_SQL, cid, ids, start, end)
        req.context["result"] = {"complete": True, "start": raw_start, "end": raw_end,
            "automations": [{"id": r[0], "name": r[1] or r[0]} for r in rows],
            "replying_contacts": counts[0], "reply_messages": counts[1]}
        resp.set_header("Cache-Control", "no-store")
