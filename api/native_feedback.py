"""Durable native callback acceptance with conservative partial-effect recovery.

Receipt means durable ownership. Processing errors are held, never silently
acknowledged as applied or automatically replayed through non-atomic handlers.
"""
import hashlib
import hmac
import json
import re
import uuid
from types import SimpleNamespace

import falcon

from .shared import config as _config
from .shared.db import open_db
from .shared.utils import get_txn

TYPES = frozenset(('click','open','unsub','complaint','send','hard','soft','err','defer','attempt'))
MAX_EVENTS = 1024
MAX_BYTES = 2 * 1024 * 1024


class FeedbackBusy(Exception):
    """Another durable item owner is still processing; safe to retry later."""


def validate(doc):
    if not isinstance(doc, dict) or set(doc) - {'accesskey','events','statevents','batch_id','format'}:
        raise falcon.HTTPBadRequest(title='Invalid feedback envelope')
    if not isinstance(doc.get('accesskey'),str) or len(doc['accesskey']) > 512:
        raise falcon.HTTPUnauthorized()
    if 'batch_id' in doc and (doc.get('format') != 1 or not isinstance(doc['batch_id'],str)
            or not re.fullmatch(r'[a-f0-9]{32,64}',doc['batch_id'])):
        raise falcon.HTTPBadRequest(title='Invalid feedback batch identity')
    events=[]
    for key in ('events','statevents'):
        values=doc.get(key)
        if values is None:
            values=[]
        if not isinstance(values,list):
            raise falcon.HTTPBadRequest(title='Invalid feedback event list')
        events.extend(values)
    if not events or len(events)>MAX_EVENTS:
        raise falcon.HTTPBadRequest(title='Invalid feedback batch size')
    for event in events:
        if not isinstance(event,dict) or event.get('t') not in TYPES:
            raise falcon.HTTPBadRequest(title='Invalid feedback event')
        if not isinstance(event.get('c'),str) or not event['c'] or len(event['c'])>256:
            raise falcon.HTTPBadRequest(title='Invalid feedback send identity')
        for key,value in event.items():
            if key in ('n','ts'):
                if type(value) is not int or value<0 or value>2147483647:
                    raise falcon.HTTPBadRequest(title='Invalid feedback counter')
            elif key not in ('t','u','e','c','s','k','l','i','d','m','p','a','g','j'):
                raise falcon.HTTPBadRequest(title='Invalid feedback field')
            elif not isinstance(value,str) or len(value)>8192:
                raise falcon.HTTPBadRequest(title='Invalid feedback field')
        if 'j' in event and not re.fullmatch(r'[a-f0-9]{32,64}',event['j']):
            raise falcon.HTTPBadRequest(title='Invalid feedback event identity')
    payload={'events':doc.get('events') or [],'statevents':doc.get('statevents') or []}
    raw=json.dumps(payload,sort_keys=True,separators=(',',':')).encode()
    if len(raw)>MAX_BYTES:
        raise falcon.HTTPRequestEntityTooLarge(title='Feedback batch too large')
    return payload,hashlib.sha256(raw).hexdigest(),events


def validate_ownership(db,sink,events):
    unresolved=False
    for event in events:
        send=event['c']
        if send=='test':
            continue
        owner=db.single('select cid from automation_step_runs where id=%s',send)
        if owner is None:
            owner=db.single('select cid from campaigns where id=%s',send)
        if owner is None:
            owner=db.single('select cid from messages where id=%s',send)
        if owner is None and len(send)>30:
            owner,_,_=get_txn(db,send)
        if owner is None:
            # Unknown identities remain durably held, not marked as applied.
            unresolved=True
            continue
        parent=db.single('select cid from companies where id=%s',owner)
        if sink['cid'] not in (owner,parent):
            raise falcon.HTTPForbidden(title='Feedback owner mismatch')
        forwarded=event.get('k')
        if forwarded and forwarded!=sink['id']:
            target=db.sinks.get(forwarded)
            if target and target['cid']!=sink['cid']:
                raise falcon.HTTPForbidden(title='Feedback sink mismatch')

    return unresolved


def apply_identified(db,req,resp,sink_id,payload,batch_id,apply):
    # Old senders have no item IDs and retain batch-level conservative recovery.
    if not any(event.get('j') for key in ('events','statevents') for event in payload[key]):
        return apply(req,resp,sink_id)
    if not db.single("select to_regclass('native_feedback_events')"):
        raise RuntimeError('Individual feedback migration required')
    for kind in ('events','statevents'):
        for event in payload[kind]:
            identity=event.get('j')
            if not identity:raise ValueError('Mixed identified and unidentified events')
            digest=hashlib.sha256(json.dumps(event,sort_keys=True,separators=(',',':')).encode()).hexdigest()
            db.execute("""insert into native_feedback_events(sink_id,event_id,payload_hash,status,first_batch_id)
                values(%s,%s,%s,'pending',%s) on conflict do nothing""",sink_id,identity,digest,batch_id)
            lock=int.from_bytes(hashlib.sha256(('native-event:'+sink_id+':'+identity).encode()).digest()[:8],'big',signed=True)
            # Do not wait in one batch while holding other item locks; contention
            # remains pending until its existing durable owner finishes.
            if not db.single('select pg_try_advisory_lock(%s)',lock):raise FeedbackBusy('Concurrent event owner')
            try:
                old_hash,status=db.row('select payload_hash,status from native_feedback_events where sink_id=%s and event_id=%s',sink_id,identity)
                if digest!=old_hash:raise ValueError('Conflicting event identity')
                if status=='applied':continue
                if status!='pending':
                    db.execute("""update native_feedback_events set status='held',error_code='prior_outcome_unknown',updated_at=now()
                        where sink_id=%s and event_id=%s""",sink_id,identity)
                    raise ValueError('Prior event outcome unknown')
                db.execute("update native_feedback_events set status='processing',updated_at=now() where sink_id=%s and event_id=%s",sink_id,identity)
                doc={'accesskey':req.context['doc']['accesskey'],'events':[],'statevents':[]}
                doc[kind]=[event]
                try:apply(SimpleNamespace(context={'doc':doc}),resp,sink_id)
                except Exception:
                    db.execute("""update native_feedback_events set status='held',error_code='application_outcome_unknown',updated_at=now()
                        where sink_id=%s and event_id=%s""",sink_id,identity)
                    raise
                else:db.execute("update native_feedback_events set status='applied',updated_at=now() where sink_id=%s and event_id=%s",sink_id,identity)
            finally:db.single('select pg_advisory_unlock(%s)',lock)


def receive(req,resp,sink_id,apply):
    doc=req.context.get('doc')
    payload,digest,events=validate(doc)
    batch_id=doc.get('batch_id') or uuid.uuid4().hex
    with open_db() as db:
        sink=db.sinks.get(sink_id)
        if not sink:
            raise falcon.HTTPForbidden()
        if not hmac.compare_digest(str(sink.get('accesskey','')),doc['accesskey']):
            raise falcon.HTTPUnauthorized()
        if not db.single("select to_regclass('native_feedback_batches')"):
            raise falcon.HTTPServiceUnavailable(title='Native feedback migration required')
        unresolved=validate_ownership(db,sink,events)
        db.execute("""insert into native_feedback_batches
            (sink_id,batch_id,payload_hash,payload,status) values(%s,%s,%s,%s,'pending')
            on conflict do nothing""",sink_id,batch_id,digest,payload)
        old_hash,status=db.row("""select payload_hash,status from native_feedback_batches
            where sink_id=%s and batch_id=%s""",sink_id,batch_id)
        if old_hash!=digest:
            raise falcon.HTTPConflict(title='Feedback identity conflicts with stored payload')
        lock=int.from_bytes(hashlib.sha256((sink_id+':'+batch_id).encode()).digest()[:8],'big',signed=True)
        if db.single('select pg_try_advisory_lock(%s)',lock):
            try:
                # Reload after acquiring the lock: another process may have finished.
                status=db.single("""select status from native_feedback_batches
                    where sink_id=%s and batch_id=%s""",sink_id,batch_id)
                if status=='processing':
                    status='held'
                    db.execute("""update native_feedback_batches set status='held',
                        error_code='interrupted_outcome_unknown',updated_at=now()
                        where sink_id=%s and batch_id=%s""",sink_id,batch_id)
                elif status=='pending':
                    db.execute("""update native_feedback_batches set status='processing',
                        updated_at=now() where sink_id=%s and batch_id=%s""",sink_id,batch_id)
                    try:
                        if unresolved:
                            raise ValueError('Unresolved send identity')
                        apply_identified(db,req,resp,sink_id,payload,batch_id,apply)
                    except FeedbackBusy:
                        status='pending'
                        db.execute("""update native_feedback_batches set status='pending',
                            error_code='event_owned_elsewhere',updated_at=now()
                            where sink_id=%s and batch_id=%s""",sink_id,batch_id)
                    except Exception:
                        # Existing handlers can commit effects or invoke webhooks.
                        # Store no exception text, credentials or raw tokens in logs.
                        status='held'
                        db.execute("""update native_feedback_batches set status='held',
                            error_code='application_outcome_unknown',updated_at=now()
                            where sink_id=%s and batch_id=%s""",sink_id,batch_id)
                    else:
                        status='applied'
                        db.execute("""update native_feedback_batches set status='applied',
                            updated_at=now() where sink_id=%s and batch_id=%s""",sink_id,batch_id)
            finally:
                db.single('select pg_advisory_unlock(%s)',lock)
        else:
            status=db.single("""select status from native_feedback_batches
                where sink_id=%s and batch_id=%s""",sink_id,batch_id)
    resp.status=falcon.HTTP_200 if status=='applied' else falcon.HTTP_202
    req.context['result']={'format':1,'batch_id':batch_id,'owned':True,'status':status}


def recover_pending(limit=100):
    """Recover durable ownership without retrying possibly committed effects.

    Session locks are shared with the request path. A live owner is never stolen;
    abandoned processing is held for reconciliation. Only pending (not started)
    receipts can be applied. Payloads and keys are never logged or returned.
    """
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError('Invalid recovery limit')
    from .events import Events
    counts={'applied':0,'held':0,'busy':0}
    with open_db() as db:
        rows=list(db.execute("""select sink_id,batch_id,status,payload from native_feedback_batches
            where status in ('pending','processing') and updated_at < now()-interval '5 minutes'
            order by created_at limit %s""",limit))
        for sink_id,batch_id,old_status,payload in rows:
            lock=int.from_bytes(hashlib.sha256((sink_id+':'+batch_id).encode()).digest()[:8],'big',signed=True)
            if not db.single('select pg_try_advisory_lock(%s)',lock):
                counts['busy']+=1
                continue
            try:
                current=db.single('select status from native_feedback_batches where sink_id=%s and batch_id=%s',sink_id,batch_id)
                if current=='processing':
                    db.execute("""update native_feedback_batches set status='held',error_code='interrupted_outcome_unknown',
                        updated_at=now() where sink_id=%s and batch_id=%s""",sink_id,batch_id)
                    counts['held']+=1
                elif current=='pending':
                    sink=db.sinks.get(sink_id)
                    if not sink:
                        db.execute("""update native_feedback_batches set status='held',error_code='sink_unavailable',
                            updated_at=now() where sink_id=%s and batch_id=%s""",sink_id,batch_id)
                        counts['held']+=1
                        continue
                    # receive takes the same session-level lock on another DB connection.
                    # Release here: receive reloads state under its lock, so another owner
                    # winning this race is harmless and cannot cause duplicate application.
                    db.single('select pg_advisory_unlock(%s)',lock)
                    lock=None
                    req=SimpleNamespace(context={'doc':dict(payload,format=1,batch_id=batch_id,accesskey=sink.get('accesskey',''))})
                    resp=SimpleNamespace()
                    try:
                        receive(req,resp,sink_id,Events().apply_legacy)
                    except (falcon.HTTPError,ValueError):
                        # Invalid retained ownership becomes visible instead of wedging pending.
                        db.execute("""update native_feedback_batches set status='held',error_code='recovery_validation_failed',
                            updated_at=now() where sink_id=%s and batch_id=%s and status='pending'""",sink_id,batch_id)
                        counts['held']+=1
                    else:
                        status=req.context['result']['status']
                        counts[status if status in ('held','applied') else 'busy']+=1
            finally:
                if lock is not None:db.single('select pg_advisory_unlock(%s)',lock)
    return counts
