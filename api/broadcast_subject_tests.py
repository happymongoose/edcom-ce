"""Persistent subject experiments for one parent broadcast and frozen audience.

Files are staged by the existing audience builder. This outbox owns A/B
dispatch only; ordinary broadcasts keep their existing queue implementation.
"""
import hashlib
import math
import os
from contextlib import contextmanager
from datetime import datetime, timedelta
from io import BytesIO

import falcon
import shortuuid
from psycopg2.extras import execute_values, Json

from .shared.db import open_db, json_obj
from .shared.crud import check_noadmin
from .shared.tasks import tasks, LOW_PRIORITY
from .shared.utils import MPDictReader, MPDictWriter, run_task, is_true
from .shared.s3 import s3_read_stream, s3_write_stream
from .shared.log import get_logger

log = get_logger()
SUPPORTED = {"debug_log", "ses", "mailgun", "sparkpost", "mta"}
BATCH_SIZE = 100
SAMPLING_HOURS = 24


def now():
    return datetime.utcnow()


def stamp(value=None):
    return (value or now()).isoformat() + "Z"


def error(message):
    raise falcon.HTTPBadRequest(title="Subject test", description=message)


def enabled(db, cid):
    return db.single("select data->'broadcast_subject_tests_enabled'='true'::jsonb from companies where id=%s", cid) is True


def configuration(raw, disableopens=False):
    if raw is None or raw == {"enabled": False}:
        return {"enabled": False}
    if not isinstance(raw, dict) or type(raw.get("enabled")) is not bool:
        error("Subject test enabled must be a boolean.")
    if not raw["enabled"]:
        return {"enabled": False}
    if set(raw) != {"enabled", "variants", "maximum_sends", "hours", "metric"}:
        error("Unexpected or missing subject test settings.")
    vv = raw["variants"]
    if not isinstance(vv, list) or not 2 <= len(vv) <= 10:
        error("Provide between two and ten subjects.")
    variants = []
    for v in vv:
        if not isinstance(v, dict) or set(v) != {"subject", "weight"}:
            error("Each subject requires subject and weight only.")
        subject = v["subject"]
        if not isinstance(subject, str) or not subject.strip() or len(subject) > 998 or any(c in subject for c in "\r\n"):
            error("Subjects must be nonempty, at most 998 characters and contain no newlines.")
        if type(v["weight"]) is not int or not 0 <= v["weight"] <= 100:
            error("Weights must be integers between zero and 100.")
        variants.append({"subject": subject.strip(), "weight": v["weight"]})
    if len({v["subject"] for v in variants}) != len(variants):
        error("Subjects must be different after trimming.")
    active = sum(v["weight"] > 0 for v in variants)
    if active < 2:
        error("At least two subjects must receive traffic.")
    if type(raw["maximum_sends"]) is not int or not active <= raw["maximum_sends"] <= 10000000:
        error("The sample cap must cover every active subject and be at most 10000000.")
    if type(raw["hours"]) not in (int, float) or not math.isfinite(raw["hours"]) or not 1 <= raw["hours"] <= 8760:
        error("Observation duration must be between 1 and 8760 hours.")
    if raw["metric"] not in ("or", "ctr"):
        error("Choose OR or CTR.")
    if disableopens and raw["metric"] == "or":
        error("Enable open tracking before choosing OR.")
    return dict(raw, variants=variants)


def validate_draft(db, cid, doc, existing=None):
    merged = dict(existing or {}, **doc)
    cfg = configuration(merged.get("subject_test"), merged.get("disableopens", False))
    if cfg["enabled"] and not enabled(db, cid):
        error("Broadcast subject testing is not enabled for this account.")
    if "subject_test" in doc:
        revision = (existing or {}).get("subject_test_revision", 0)
        changed = cfg != (existing or {}).get("subject_test", {"enabled": False})
        if changed and (existing or {}).get("subject_test", {}).get("enabled") and doc.get("subject_test_revision") != revision:
            raise falcon.HTTPConflict(title="Subject settings changed; reload before saving")
        doc["subject_test_revision"] = revision + int(changed)
        doc["subject_test"] = cfg
    return cfg


def route_supported(db, route):
    if not route or "published" not in route:
        error("Choose a published postal route.")
    backends = set()
    for rule in route["published"].get("rules", []):
        for split in rule.get("splits", []):
            if split.get("pct", 0) <= 0:
                continue
            key = split.get("policy")
            if not key:
                error("Subject tests cannot use a Drop All Mail route.")
            if any(db.single("select 1 from " + table + " where id=%s", key) for table in ("debug_email_backends", "ses", "mailgun", "sparkpost")):
                backends.add(key)
                continue
            policy = db.policies.get(key)
            if policy and policy.get("published"):
                sinks = [s["sink"] for s in policy["published"].get("sinks", []) if s.get("pct", 0) > 0]
                if sinks and all(db.sinks.get(s) for s in sinks):
                    backends.update(sinks)
                    continue
            error("This route has a backend without supported recipient delivery evidence. Use a log, SES, Mailgun, SparkPost or MTA policy route.")
    if not backends:
        error("This route has no supported recipient backend.")
    return backends


def preflight(db, camp):
    cfg = configuration(camp.get("subject_test"), camp.get("disableopens", False))
    if not cfg["enabled"]:
        return
    if not enabled(db, camp["cid"]):
        error("Broadcast subject testing is not enabled for this account.")
    original_cid = db.get_cid()
    db.set_cid(None)
    try:
        company = db.companies.get(camp["cid"])
        routes = (company or {}).get("routes", [])
        rid = camp.get("route") or (routes[0] if len(routes) == 1 else None)
        if rid not in routes:
            error("Choose an available postal route.")
        route = db.routes.get(rid)
        if not route or route["cid"] != company["cid"]:
            error("The postal route does not belong to this account's provider.")
        return route_supported(db, route)
    finally:
        db.set_cid(original_cid)


def key(campaign_id):
    return int.from_bytes(hashlib.sha256(("broadcast-subject:" + campaign_id).encode()).digest()[:8], "big", signed=True)


@contextmanager
def locked(db, campaign_id, wait=True):
    acquired = db.single("select pg_advisory_lock(%s)" if wait else "select pg_try_advisory_lock(%s)", key(campaign_id))
    acquired = wait or acquired
    try:
        yield acquired
    finally:
        if acquired:
            db.execute("select pg_advisory_unlock(%s)", key(campaign_id))


def experiment(db, cid, campaign_id):
    return db.single("select data from broadcast_subject_tests where cid=%s and campaign_id=%s", cid, campaign_id)


def save(db, cid, campaign_id, data):
    db.execute("update broadcast_subject_tests set data=%s where cid=%s and campaign_id=%s", data, cid, campaign_id)
    db.execute("update campaigns set data=data||%s where cid=%s and id=%s", {"subject_test_status": data["status"]}, cid, campaign_id)


def prepare(db, camp):
    cid, campaign_id = camp["cid"], camp["id"]
    cfg = configuration(camp["subject_test"], camp.get("disableopens", False))
    snapshot = json_obj(db.row("select id,cid,data from campaigns where id=%s and cid=%s", campaign_id, cid))
    doc = dict(cfg, status="preparing", version=1, created=stamp(), preparation_deadline=stamp(now()+timedelta(hours=24)), seed=shortuuid.uuid(),
               variants=[dict(v, id=shortuuid.uuid()) for v in cfg["variants"]], snapshot=snapshot)
    db.execute("insert into broadcast_subject_tests(campaign_id,cid,data) values(%s,%s,%s) on conflict do nothing", campaign_id, cid, doc)
    db.execute("update campaigns set data=data||%s where cid=%s and id=%s and not data ? 'subject_test_status'", {"subject_test_status": "preparing"}, cid, campaign_id)


def fail_preparation(db, cid, campaign_id):
    doc = experiment(db, cid, campaign_id)
    if doc and doc["status"] == "preparing":
        doc.update(status="failed_preparation", version=doc["version"]+1)
        save(db, cid, campaign_id, doc)


def ingest(db, camp, payload, domain=None):
    """Stage existing route files without dispatching anything until finalize."""
    cid, campaign_id = camp["cid"], camp["id"]
    prepare(db, camp)
    if experiment(db, cid, campaign_id)["status"] != "preparing":
        return
    if payload["policytype"] not in SUPPORTED:
        error("The selected backend cannot run a subject experiment.")
    def flush(values):
        execute_values(db.cur, """insert into broadcast_subject_recipients(campaign_id,cid,recipient,data)
            values %s on conflict(cid,campaign_id,recipient) do nothing""", values, page_size=500)

    values = []
    with s3_read_stream(os.environ["s3_databucket"], payload["listkey"]) as stream:
        for row in MPDictReader(stream):
            rowdomain = row["Email"].split("@")[1]
            if domain and rowdomain != domain:
                continue
            # Original address is retained for sending; normalized address owns uniqueness.
            values.append((campaign_id, cid, row["Email"].lower(), Json({"row": row, "queue": payload, "domain": rowdomain})))
            if len(values) == 500:
                flush(values)
                values = []
    if values:
        flush(values)


def allocations(variants, count):
    """Give each active subject one recipient, then use largest remainders."""
    active = [v for v in variants if v["weight"] > 0]
    if count < len(active):
        error("The eligible audience is too small for every active subject.")
    remainder = count - len(active)
    total = sum(v["weight"] for v in active)
    exact = [remainder * v["weight"] / total for v in active]
    sizes = [1 + math.floor(n) for n in exact]
    for i in sorted(range(len(active)), key=lambda i: (-(exact[i] % 1), i))[:count-sum(sizes)]:
        sizes[i] += 1
    return list(zip(active, sizes))


def finalize(db, camp):
    cid, campaign_id = camp["cid"], camp["id"]
    with locked(db, campaign_id), db.transaction():
        doc = experiment(db, cid, campaign_id)
        if not doc:
            error("The audience is empty; no subject test was started.")
        if doc["status"] != "preparing":
            return
        count = db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s", campaign_id)
        sample = min(doc["maximum_sends"], count)
        distribution = allocations(doc["variants"], sample)
        offset = 0
        for variant, size in distribution:
            db.execute("""update broadcast_subject_recipients set cohort='sample',variant_id=%s
                where id in (select id from broadcast_subject_recipients where campaign_id=%s
                order by md5(recipient||%s),recipient offset %s limit %s)""",
                variant["id"], campaign_id, doc["seed"], offset, size)
            offset += size
        doc.update(status="sampling", audience=count, sample=sample, remainder=count-sample,
                   sampling_deadline=stamp(now()+timedelta(hours=SAMPLING_HOURS)))
        save(db, cid, campaign_id, doc)
        db.execute("update campaigns set data=data||%s where id=%s and cid=%s", {"count": count}, campaign_id, cid)


def statistics(db, cid, campaign_id, doc, cohort="sample"):
    rows = db.execute("""select variant_id,count(*),
        count(*) filter(where status='accepted'),count(*) filter(where status='logged'),
        count(*) filter(where status='uncertain'),count(*) filter(where status='not_sent'),
        count(*) filter(where status='skipped'),count(*) filter(where data ? 'delivered_at'),
        count(*) filter(where data ? 'delivered_at' and data ? 'opened_at'),
        count(*) filter(where data ? 'delivered_at' and data ? 'clicked_at')
        from broadcast_subject_recipients where cid=%s and campaign_id=%s and cohort=%s group by variant_id""", cid, campaign_id, cohort).fetchall()
    counts = {r[0]: r[1:] for r in rows}
    result = []
    for variant in doc["variants"]:
        assigned, accepted, logged, uncertain, failed, skipped, delivered, opened, clicked = counts.get(variant["id"], (0,)*9)
        result.append(dict(variant, assigned=assigned, accepted=accepted, logged=logged,
            uncertain=uncertain, not_sent=failed, skipped=skipped, deliveries=delivered, opens=opened, clicks=clicked,
            or_rate=opened/delivered if delivered else None, ctr=clicked/delivered if delivered else None))
    return result


def select(db, cid, campaign_id, doc, variant_id=None, actor=None):
    if doc["status"] not in ("sampling", "observing"):
        raise falcon.HTTPConflict(title="Winner already selected or test unavailable")
    stats = statistics(db, cid, campaign_id, doc)
    reason = "manual"
    if variant_id is None:
        metric = "or_rate" if doc["metric"] == "or" else "ctr"
        best = max((v[metric] or 0 for v in stats), default=0)
        leaders = [v["id"] for v in stats if (v[metric] or 0) == best]
        clear = best > 0 and len(leaders) == 1
        variant_id = leaders[0] if clear else doc["variants"][0]["id"]
        reason = "highest_observed_rate" if clear else "no_clear_winner_control"
    if variant_id not in {v["id"] for v in doc["variants"]}:
        error("Unknown subject variant.")
    # Only never-attempted sample work can become winner rollout.
    db.execute("""update broadcast_subject_recipients set cohort='remainder',variant_id=%s,batch_id=null,status='pending'
        where cid=%s and campaign_id=%s and (cohort='remainder' or
        (cohort='sample' and (status='pending' or (status='reserved' and batch_id in
        (select id from broadcast_subject_batches where campaign_id=%s and status='queued')))))""",
        variant_id, cid, campaign_id, campaign_id)
    db.execute("update broadcast_subject_batches set status='canceled' where campaign_id=%s and status='queued'", campaign_id)
    doc.update(status="selected", winner_id=variant_id, version=doc["version"]+1,
        decision={"at": stamp(), "reason": reason, "actor": actor, "statistics": stats})
    save(db, cid, campaign_id, doc)


def record_event(db, cid, campaign_id, recipient, kind):
    field = {"send": "delivered_at", "open": "opened_at", "click": "clicked_at"}.get(kind)
    if not field:
        return
    # Existing authenticated event paths supply ownership; never credit unattempted traffic.
    db.execute("""update broadcast_subject_recipients set data=%s||data
        where cid=%s and campaign_id=%s and recipient=lower(%s)
        and status in ('claimed','accepted','uncertain') and not data ? %s""",
        {field: stamp(), **({"opened_at": stamp()} if kind == "click" else {})}, cid, campaign_id, recipient, field)
    if kind == "send":
        # Confirmed delivery resolves an ambiguous handoff without resending it.
        db.execute("""update broadcast_subject_recipients set status='accepted'
            where cid=%s and campaign_id=%s and recipient=lower(%s) and status='uncertain' and data ? 'delivered_at'""", cid, campaign_id, recipient)


def cancel(db, cid, campaign_id):
    with locked(db, campaign_id), db.transaction():
        doc = experiment(db, cid, campaign_id)
        if doc:
            doc.update(status="canceled", version=doc["version"]+1)
            save(db, cid, campaign_id, doc)
            db.execute("update broadcast_subject_batches set status='canceled' where campaign_id=%s and status='queued'", campaign_id)
            db.execute("update broadcast_subject_recipients set status='skipped' where campaign_id=%s and status in ('pending','reserved')", campaign_id)


def eligible(db, camp, recipients):
    from .campaigns import fake_segment
    from .shared.segments import segment_get_params, segment_get_campaignids, get_segment_rows, supp_rows, segment_get_segments, segment_eval_parts, get_segment_sentrows, Cache
    seg = fake_segment(camp)
    _, factors = segment_get_params(db, camp["cid"], seg, approvedonly=True)
    suppfactors = camp.get("supplists", [])
    rows = get_segment_rows(db, camp["cid"], 0, factors, 1, set(recipients))
    suppressed = supp_rows(db, camp["cid"], 0, 1, suppfactors)
    segments = {}
    segment_get_segments(db, seg["parts"], segments)
    campaignids = segment_get_campaignids(seg, list(segments.values()))
    sent = get_segment_sentrows(db, camp["cid"], campaignids, 0, 1)
    result = set()
    cache = Cache()
    for row in rows:
        address = row["Email"][0]
        if not segment_eval_parts(seg["parts"], seg["operator"], row, {}, len(rows), segments, sent, seg, 1, cache):
            continue
        if any(is_true((row.get(k) or [""])[0]) for k in ("Unsubscribed", "Complained", "Bounced")):
            continue
        if set(row.get("!!tags") or []) & set(camp.get("supptags", [])):
            continue
        if hashlib.md5(address.encode()).hexdigest() in suppressed:
            continue
        result.add(address.lower())
    return result


@tasks.task(priority=LOW_PRIORITY)
def send_batch(batch_id):
    from .campaigns import send_queued_camp, validate_campaign_sender
    with open_db() as db:
        batch = db.row("select campaign_id,cid,data from broadcast_subject_batches where id=%s", batch_id)
        if not batch:
            return
        campaign_id, cid, payload = batch
        with locked(db, campaign_id):
            camp = json_obj(db.row("select id,cid,data from campaigns where id=%s and cid=%s", campaign_id, cid))
            if not camp or camp.get("canceled") or not enabled(db, cid):
                return
            # A persisted claim makes task redelivery a no-op, even after a crash.
            if not db.single("update broadcast_subject_batches set status='claimed',data=data||%s where id=%s and status='queued' returning true", {"claimed_at": stamp()}, batch_id):
                return
            records = db.execute("select id,recipient,data from broadcast_subject_recipients where batch_id=%s and status='reserved' order by id", batch_id).fetchall()
            try:
                validate_campaign_sender(db, camp)
                if payload["sinkid"] not in preflight(db, camp):
                    error("The assigned backend is no longer available on this route.")
                allowed = eligible(db, camp, [r[2]["row"]["Email"] for r in records])
                selected = [r for r in records if r[1] in allowed]
                for rid, address, _ in records:
                    db.execute("update broadcast_subject_recipients set status=%s where id=%s", "claimed" if address in allowed else "skipped", rid)
                if selected:
                    rows = [r[2]["row"] for r in selected]
                    outfile = BytesIO()
                    writer = MPDictWriter(outfile, sorted(set().union(*(r.keys() for r in rows))))
                    writer.writeheader()
                    for row in rows:
                        writer.writerow(row)
                    outfile.seek(0)
                    payload["listkey"] = "lists/subject-tests/%s/%s.blk" % (campaign_id, batch_id)
                    s3_write_stream(os.environ["s3_databucket"], payload["listkey"], outfile)
                    # Persist handoff intent before the external call; death here is uncertain.
                    db.execute("update broadcast_subject_batches set data=data||%s where id=%s", {"handoff_at": stamp()}, batch_id)
                    send_queued_camp(cid, campaign_id, batch_id, payload["domain"], payload, 0, len(rows), strict=True)
                status = "logged" if payload["policytype"] == "debug_log" else "accepted"
            except Exception:
                log.exception("Subject batch failed")
                intent = db.single("select data ? 'handoff_at' from broadcast_subject_batches where id=%s", batch_id)
                status = "uncertain" if intent else "not_sent"
            db.execute("""update broadcast_subject_recipients set status=case when %s='uncertain' and data ? 'delivered_at' then 'accepted' else %s end
                where batch_id=%s and status in ('claimed','reserved')""", status, status, batch_id)
            db.execute("update broadcast_subject_batches set status=%s,data=data||%s where id=%s", status, {"finished_at": stamp()}, batch_id)


def tick(campaign_id=None):
    from .shared.send import check_send_limit, load_domain_throttles
    with open_db() as db:
        ids = db.execute("""select t.campaign_id,t.cid from broadcast_subject_tests t
            join companies c on c.id=t.cid and c.data->'broadcast_subject_tests_enabled'='true'::jsonb
            where t.data->>'status' in ('preparing','sampling','observing','selected','needs_review') and (%s is null or t.campaign_id=%s)
            order by coalesce(t.data->>'checked_at',''),t.campaign_id limit 100""", campaign_id, campaign_id).fetchall()
    starts = []
    for campaign_id, cid in ids:
        work = []
        with open_db() as db, locked(db, campaign_id, wait=False) as acquired:
            if not acquired or not enabled(db, cid):
                continue
            camp = json_obj(db.row("select id,cid,data from campaigns where cid=%s and id=%s", cid, campaign_id))
            if not camp or camp.get("canceled"):
                continue
            with db.transaction():
                doc = experiment(db, cid, campaign_id)
                doc["checked_at"] = stamp()
                save(db, cid, campaign_id, doc)
                if doc["status"] == "preparing":
                    if stamp() >= doc["preparation_deadline"]:
                        fail_preparation(db, cid, campaign_id)
                        db.execute("update campaigns set data=data||%s where cid=%s and id=%s", {"finished_at": stamp(), "error": "Subject test audience preparation timed out. Duplicate and review the broadcast before retrying."}, cid, campaign_id)
                    elif not camp.get("started") and camp.get("sent_at"):
                        starts.append(campaign_id)
                    continue
                if doc["status"] == "needs_review":
                    problems = db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status in ('uncertain','not_sent')", campaign_id)
                    if problems:
                        continue
                    doc["status"] = "selected"
                    db.execute("update campaigns set data=data-'error' where id=%s and cid=%s", campaign_id, cid)
                # The session lock proves no worker can still own these abandoned claims.
                abandoned = db.execute("select id,data ? 'handoff_at' from broadcast_subject_batches where campaign_id=%s and status='claimed'", campaign_id).fetchall()
                for batch_id, intent in abandoned:
                    status = "uncertain" if intent else "not_sent"
                    db.execute("update broadcast_subject_batches set status=%s where id=%s", status, batch_id)
                    db.execute("""update broadcast_subject_recipients set status=case when %s='uncertain' and data ? 'delivered_at' then 'accepted' else %s end
                        where batch_id=%s and status in ('reserved','claimed')""", status, status, batch_id)
                pending = db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and cohort='sample' and status in ('pending','reserved','claimed')", campaign_id)
                if doc["status"] == "sampling" and (not pending or stamp() >= doc["sampling_deadline"]):
                    doc.update(status="observing", deadline=stamp(now()+timedelta(hours=doc["hours"])), underfilled=bool(pending))
                    # Cutoff stops unattempted sample sends without losing recipients.
                    db.execute("update broadcast_subject_batches set status='canceled' where campaign_id=%s and status='queued'", campaign_id)
                    db.execute("update broadcast_subject_recipients set cohort='remainder',status='pending',batch_id=null,variant_id=null where campaign_id=%s and cohort='sample' and status in ('pending','reserved')", campaign_id)
                    save(db, cid, campaign_id, doc)
                if doc["status"] == "observing" and stamp() >= doc["deadline"]:
                    select(db, cid, campaign_id, doc)
                cohort = "sample" if doc["status"] == "sampling" else "remainder" if doc["status"] == "selected" else None
                if cohort:
                    company = db.companies.get(cid)
                    cursor = doc.get("dispatch_cursor", ["", "", ""])
                    group_query = """select distinct on (variant_id,data->>'domain',data->'queue'->>'sinkid') data,variant_id
                        from broadcast_subject_recipients where campaign_id=%s and cohort=%s and status='pending'
                        and (variant_id,data->>'domain',data->'queue'->>'sinkid') > (%s,%s,%s)
                        order by variant_id,data->>'domain',data->'queue'->>'sinkid',id limit 10"""
                    groups = db.execute(group_query, campaign_id, cohort, *cursor).fetchall()
                    if not groups and cursor != ["", "", ""]:
                        groups = db.execute(group_query, campaign_id, cohort, "", "", "").fetchall()
                    for data, variant_id in groups:
                        payload = dict(data["queue"], domain=data["domain"])
                        payload["subject"] = next(v["subject"] for v in doc["variants"] if v["id"] == variant_id)
                        recipients = db.execute("""select id from broadcast_subject_recipients where campaign_id=%s and cohort=%s and status='pending'
                            and variant_id=%s and data->>'domain'=%s and data->'queue'->>'sinkid'=%s order by id limit %s""", campaign_id, cohort, variant_id, data["domain"], payload["sinkid"], BATCH_SIZE).fetchall()
                        allowed = check_send_limit(company, camp.get("route", ""), data["domain"], load_domain_throttles(db, company), len(recipients))
                        if not allowed:
                            continue
                        batch_id = shortuuid.uuid()
                        payload["sendid"] = batch_id
                        db.execute("insert into broadcast_subject_batches(id,campaign_id,cid,status,data) values(%s,%s,%s,'queued',%s)", batch_id, campaign_id, cid, payload)
                        db.execute("update broadcast_subject_recipients set batch_id=%s,status='reserved' where id=any(%s)", batch_id, [r[0] for r in recipients[:allowed]])
                    doc["dispatch_cursor"] = [groups[-1][1], groups[-1][0]["domain"], groups[-1][0]["queue"]["sinkid"]] if groups else ["", "", ""]
                    save(db, cid, campaign_id, doc)
                    work = [r[0] for r in db.execute("select id from broadcast_subject_batches where campaign_id=%s and status='queued' order by id limit 10", campaign_id).fetchall()]
                    remaining = db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status in ('pending','reserved','claimed')", campaign_id)
                    if doc["status"] == "selected" and not remaining:
                        problems = db.single("select count(*) from broadcast_subject_recipients where campaign_id=%s and status in ('uncertain','not_sent')", campaign_id)
                        doc["status"] = "needs_review" if problems else "complete"
                        save(db, cid, campaign_id, doc)
                        patch = {"finished_at": stamp()}
                        if problems:
                            patch["error"] = "Subject test has unresolved delivery outcomes; review before resending."
                        db.execute("update campaigns set data=data||%s where id=%s", patch, campaign_id)
                work = [r[0] for r in db.execute("select id from broadcast_subject_batches where campaign_id=%s and status='queued' order by id limit 10", campaign_id).fetchall()]
        # Publish after the transaction and lock release; queued outbox rows survive a publish failure.
        for batch_id in work:
            try:
                run_task(send_batch, batch_id)
            except Exception:
                log.exception("Unable to publish subject batch; scheduler will retry")
    from .campaigns import campaign_start
    for campaign_id in starts:
        try:
            run_task(campaign_start, campaign_id)
        except Exception:
            log.exception("Unable to publish subject audience builder; scheduler will retry")


class SubjectTests:
    def on_get(self, req, resp, id):
        check_noadmin(req, True)
        db = req.context["db"]
        cid = db.get_cid()
        if not db.single("select 1 from campaigns where cid=%s and id=%s", cid, id):
            raise falcon.HTTPForbidden()
        doc = experiment(db, cid, id)
        req.context["result"] = None if not doc else {k: v for k, v in doc.items() if k not in ("snapshot", "seed")}
        if doc:
            req.context["result"]["statistics"] = statistics(db, cid, id, doc)
            req.context["result"]["rollout_statistics"] = statistics(db, cid, id, doc, "remainder")
            req.context["result"]["retryable_batches"] = [r[0] for r in db.execute("select id from broadcast_subject_batches where cid=%s and campaign_id=%s and status='not_sent' and not data ? 'retry_id' order by id limit 100", cid, id).fetchall()]

    def on_post(self, req, resp, id):
        check_noadmin(req, True)
        db = req.context["db"]
        cid = db.get_cid()
        request = req.context.get("doc") or {}
        action = request.get("action")
        expected = {"action", "version", "variant_id" if action == "winner" else "batch_id"}
        if action not in ("winner", "retry") or set(request) != expected or type(request.get("version")) is not int:
            error("Provide a winner or retry action, version and its identifier.")
        identifier = request.get("variant_id" if action == "winner" else "batch_id")
        if not isinstance(identifier, str) or not 1 <= len(identifier) <= 64:
            error("The subject or batch identifier must be a string.")
        with locked(db, id), db.transaction():
            if not db.single("select 1 from campaigns where cid=%s and id=%s and not coalesce((data->>'canceled')::boolean,false)", cid, id):
                raise falcon.HTTPForbidden()
            if not enabled(db, cid):
                error("Subject testing is disabled; the broadcast remains held.")
            doc = experiment(db, cid, id)
            if not doc or doc["version"] != request["version"]:
                raise falcon.HTTPConflict(title="Experiment changed; refresh its status")
            if action == "winner":
                select(db, cid, id, doc, request["variant_id"], req.context.get("uid"))
            else:
                old = db.single("select data from broadcast_subject_batches where id=%s and cid=%s and campaign_id=%s and status='not_sent' and not data ? 'retry_id'", request["batch_id"], cid, id)
                if not old or doc["status"] not in ("sampling", "observing", "selected", "needs_review"):
                    raise falcon.HTTPConflict(title="Only definite pre-handoff failures can be retried")
                retry_id = shortuuid.uuid()
                payload = {k: v for k, v in old.items() if k not in ("claimed_at", "handoff_at", "finished_at")}
                payload["sendid"] = retry_id
                db.execute("insert into broadcast_subject_batches(id,campaign_id,cid,status,data) values(%s,%s,%s,'queued',%s)", retry_id, id, cid, payload)
                db.execute("update broadcast_subject_recipients set status='reserved',batch_id=%s where batch_id=%s and status='not_sent'", retry_id, request["batch_id"])
                db.execute("update broadcast_subject_batches set data=data||%s where id=%s", {"retry_id": retry_id, "retry_actor": req.context.get("uid"), "retried_at": stamp()}, request["batch_id"])
                doc["version"] += 1
                if doc["status"] == "needs_review":
                    doc["status"] = "selected"
                    db.execute("update campaigns set data=data-'finished_at'-'error' where id=%s and cid=%s", id, cid)
                save(db, cid, id, doc)
        req.context["result"] = {"result": "ok"}
