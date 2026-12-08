"""Explicit reconsent. All changes commit together; provider delivery blocks survive."""
from datetime import datetime, timezone
import hashlib
import json
import re
import falcon
import shortuuid

def available(db):
    return db.single("select to_regclass('public.marketing_consent_states')") is not None

def record_withdrawal(db, cid, email):
    if not available(db):
        return
    now = datetime.now(timezone.utc)
    db.execute("""
        insert into marketing_consent_states (cid,email,withdrawal_barrier_at)
        values (%s,%s,%s) on conflict (cid,email) do update
        set withdrawal_barrier_at=greatest(marketing_consent_states.withdrawal_barrier_at,excluded.withdrawal_barrier_at)
    """, cid, email.lower(), now)
    db.execute("""
        insert into marketing_consent_events
            (cid,operation_id,email,event_type,occurred_at,data)
        values (%s,%s,%s,'withdrawn',%s,%s)
    """, cid, shortuuid.uuid(), email.lower(), now,
       {"basis": "received_unsubscribe", "ordering": "receipt_time"})

def _true(props, key):
    value = props.get(key, [])
    return bool(value and str(value[0]).lower() in ("true", "1", "t", "yes"))

def restore(db, cid, email, doc):
    from .. import automations
    from . import contacts
    from .utils import fix_tag
    if not available(db):
        raise falcon.HTTPServiceUnavailable(title="Consent migration required")
    if not isinstance(doc, dict) or set(doc) != {"operation_id", "consented_at", "source", "tags"}:
        raise falcon.HTTPBadRequest(title="Explicit consent evidence required")
    operation_id, source, tags = doc["operation_id"], doc["source"], doc["tags"]
    if (not isinstance(operation_id, str) or not re.fullmatch(r"[a-f0-9]{64}", operation_id)
        or not isinstance(source, str) or not source.strip() or len(source)>250
        or not isinstance(tags,list) or len(tags)>50
        or any(not isinstance(tag,str) or not tag or len(tag)>100 or fix_tag(tag)!=tag or tag.startswith("-") for tag in tags)):
        raise falcon.HTTPBadRequest(title="Invalid consent evidence")
    try:
        consented_at = datetime.fromisoformat(doc["consented_at"].replace("Z","+00:00"))
        if consented_at.tzinfo is None or consented_at > datetime.now(timezone.utc):
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise falcon.HTTPBadRequest(title="Invalid consent time")
    payload_hash = hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
    email = email.strip().lower()
    with db.transaction():
        from ..delivery_admission import recipient_lock
        recipient_lock(db,cid,email)
        contacts.lock_exit_rule_changes(db,cid)
        # Contact lock serializes native opt-outs and contact flag updates.
        row = db.row(f'select contact_id,props from contacts."contacts_{cid}" where email=%s for update',email)
        if not row:
            raise falcon.HTTPNotFound(title="Contact not found")
        contact_id, props = row
        db.execute("insert into marketing_consent_states(cid,email) values(%s,%s) on conflict do nothing",cid,email)
        state = db.row("select withdrawal_barrier_at,consented_at from marketing_consent_states where cid=%s and email=%s for update",cid,email)
        prior = db.row("select email,data from marketing_consent_events where cid=%s and operation_id=%s",cid,operation_id)
        if prior:
            if prior[0]!=email or prior[1].get("payload_hash")!=payload_hash:
                raise falcon.HTTPConflict(title="Consent operation payload mismatch")
            # No write or restart on retries, including a retry after a newer opt-out.
            return {"status":"already_recorded","operation_id":operation_id}
        log = db.row("select unsubscribed,complained,bounced from unsublogs where cid=%s and email=%s for update",cid,email)
        from ..delivery_policy_blocks import blocked as policy_blocked
        if (policy_blocked(db,cid,email) or _true(props,"Complained") or _true(props,"Bounced") or _true(props,"Soft Bounced")
            or (log and (log[1] or log[2]))
            or db.single("select true from exclusions where cid=%s and item in (%s,%s)",cid,email,email.rsplit("@",1)[-1])):
            raise falcon.HTTPConflict(title="Delivery suppression prevents reconsent")
        unsubscribed = _true(props,"Unsubscribed") or bool(log and log[0])
        if not unsubscribed:
            return {"status":"already_active","operation_id":operation_id}
        # Missing ordering evidence is held, never guessed from a worker's clock.
        if not state[0] or consented_at<=state[0] or (state[1] and consented_at<=state[1]):
            raise falcon.HTTPConflict(title="Consent predates withdrawal or ordering is unknown")
        pending = db.execute("""
            select id,data from automation_trigger_events where cid=%s and contact_id=%s
                and data->>'status' in ('pending','processing') order by id for update
        """,cid,contact_id).fetchall()
        if any(data.get("status")=="processing" for _,data in pending):
            raise falcon.HTTPConflict(title="Existing trigger processing requires review")
        targets = {}
        for tag in set(tags):
            for automation in automations._matching_trigger_automations(db,cid,{"event_type":"tag_added","tag":tag}):
                targets[automation["id"]]=automation
        # Stop all older active passes: restoring consent must not wake an older nurture.
        previous = db.execute("""
            select id,automation_id,data from automation_enrolments where cid=%s and contact_id=%s
            and (coalesce(data->>'status','') <> all(%s) or nullif(data->>'claim_token','') is not null)
            order by id
        """,cid,contact_id,list(automations.TERMINAL_ENROLMENT_STATUSES)).fetchall()
        for aid in sorted(set(targets) | {r[1] for r in previous}):
            db.single("select id from automations where cid=%s and id=%s for update",cid,aid)
        still_matching = set()
        for tag in set(tags):
            still_matching.update(a["id"] for a in automations._matching_trigger_automations(
                db,cid,{"event_type":"tag_added","tag":tag}))
        targets = {aid: a for aid,a in targets.items() if aid in still_matching}
        previous = db.execute("""
            select id,automation_id,data from automation_enrolments where cid=%s and contact_id=%s
            and (coalesce(data->>'status','') <> all(%s) or nullif(data->>'claim_token','') is not null)
            order by id for update
        """,cid,contact_id,list(automations.TERMINAL_ENROLMENT_STATUSES)).fetchall()
        for _,_,data in previous:
            if data.get("claim_token") or data.get("status") not in automations.AutomationEnrolmentCancel.CANCELLABLE_STATUSES:
                raise falcon.HTTPConflict(title="Existing automation action requires review")
        now = automations._utc_now()
        for event_id,_ in pending:
            db.execute("update automation_trigger_events set data=data || %s where cid=%s and id=%s",
                {"status":"skipped","processed_at":now,"skip_reason":"superseded_by_fresh_consent",
                 "consent_operation_id":operation_id},cid,event_id)

        for eid,aid,data in previous:
            db.execute("update automation_enrolments set data=data || %s where cid=%s and id=%s",
                {**automations._claim_clear_patch(),**automations._retry_clear_patch(),
                 "status":"cancelled","modified":now,"cancelled_at":now,"wake_at":None,"wait":None,
                 "cancelled_metadata":{"source":"fresh_consent","operation_id":operation_id,"previous_status":data.get("status")}},cid,eid)
        # No tag event/funnel emission: the explicit consent transition owns entry.
        for tag in set(tags):
            added = db.single(f"""insert into contacts."contact_values_{cid}"(contact_id,type,value)
                values(%s,'tag',%s) on conflict do nothing returning contact_id""",contact_id,tag)
            if added:
                db.execute("""insert into alltags(cid,tag,added,count) values(%s,%s,now(),1)
                    on conflict(cid,tag) do update set count=alltags.count+1""",cid,tag)
        db.execute(f"""update contacts."contacts_{cid}" set props=props || %s where contact_id=%s""",
            {"Unsubscribed":[""],"gdpr_source":[source],"gdpr_date":[consented_at.isoformat()]},contact_id)
        if _true(props,"Unsubscribed"):
            for list_id, in db.execute(f'select list_id from contacts."contact_lists_{cid}" where contact_id=%s',contact_id).fetchall():
                contacts.patch_list(db,list_id,0,0,-1,0,0,["gdpr_source","gdpr_date"])
        db.execute("update unsublogs set unsubscribed=false where cid=%s and email=%s",cid,email)
        outcomes = []
        for aid in sorted(targets):
            current=db.automations.get(aid)
            outcomes.append(automations._create_enrolment_for_contact_locked(
                db,cid,aid,current,contact_id,email,"fresh_consent",operation_id,0,
                fresh_consent_id=operation_id))
        result={"status":"restored","operation_id":operation_id,"enrolments":outcomes}
        db.execute("""insert into marketing_consent_events
            (cid,operation_id,email,event_type,occurred_at,data) values(%s,%s,%s,'consented',%s,%s)""",
            cid,operation_id,email,consented_at,{"payload_hash":payload_hash,"source":source,
                "tags":tags,"previous_gdpr_source":props.get("gdpr_source"),
                "previous_gdpr_date":props.get("gdpr_date"),"result":result})
        db.execute("update marketing_consent_states set consented_at=%s,consent_id=%s where cid=%s and email=%s",
            consented_at,operation_id,cid,email)
        return result
