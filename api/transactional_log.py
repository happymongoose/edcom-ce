"""One account-scoped row per send/recipient, with retained transport history."""
from .transactional_delivery import delivery_evidence

HISTORY_LIMIT = 100
FIELDS = ('event', 'status', 'error', 'fromname', 'fromemail', 'toname', 'to', 'subject', 'tag')


def status_label(record):
    if record.get('complaint'): return 'Complained'
    if record.get('unsub'): return 'Unsubscribed'
    if record.get('event') == 'Hard Bounce': return 'Bounced'
    if record.get('status') == 'Suppressed': return 'Suppressed'
    if record.get('error') or record.get('event') == 'Error': return 'Error'
    if record.get('event') == 'Soft Bounce': return 'Soft bounced'
    delivery = record.get('delivery') or {}
    if delivery.get('state') == 'deferred': return 'Deferred'
    if record.get('click'): return 'Clicked'
    if record.get('open'): return 'Opened'
    if not record.get('event') or record['event'] == 'Delivery' or delivery.get('state') == 'delivered': return 'Delivered'
    if delivery: return 'Sending'
    if record['event'] == 'Injection': return 'Sent' if record.get('status') == 'Sent' else 'Injected'
    return record['event']


def query_messages(db, cid, search='', start=None, end=None, page=1, page_size=10):
    # Prefix fallback row identities to prevent collisions with real message IDs.
    # Normalise angle-bracket addresses so injection and delivery rows agree.
    common = """with raw as (
        select id,ts,data,msgid,
            lower(btrim(case when coalesce(data->>'to','') ~ '<[^<>]+>'
                then substring(data->>'to' from '<([^<>]+)>')
                else coalesce(data->>'to','') end)) as recipient
        from txnsends where cid = %s
    ), base as (
        select *,case when nullif(msgid,'') is not null and recipient<>''
            then 'message:' || msgid || ':' || recipient else 'row:' || id end as message_key
        from raw
    ), grouped as (
        select message_key,min(msgid) as msgid,
            coalesce(min(ts) filter(where data->>'event'='Injection'),min(ts)) as submitted_at,
            max(ts) as last_event_at,count(*) as event_count,
            bool_or(coalesce(data->>'open','')='true') as opened,
            bool_or(coalesce(data->>'click','')='true') as clicked,
            bool_or(coalesce(data->>'unsub','')='true') as unsubscribed,
            bool_or(coalesce(data->>'complaint','')='true') as complained
        from base group by message_key
    ), matching as (select * from grouped g where true"""
    params = [cid]
    if search:
        common += """ and exists(select 1 from base b where b.message_key=g.message_key and (
            lower(coalesce(b.data->>'to','')) like %s or
            lower(coalesce(b.data->>'fromemail','')) like %s or
            lower(coalesce(b.data->>'fromname','')) like %s or
            lower(coalesce(b.data->>'toname','')) like %s or
            lower(coalesce(b.data->>'subject','')) like %s))"""
        params.extend(['%' + search.lower() + '%'] * 5)
    if start is not None:
        common += ' and g.submitted_at >= %s'
        params.append(start)
    if end is not None:
        common += ' and g.submitted_at <= %s'
        params.append(end)
    common += ') '
    query = common + """select g.message_key,g.msgid,g.submitted_at,g.last_event_at,g.event_count,
        g.opened,g.clicked,g.unsubscribed,g.complained,
        (select b.data from base b where b.message_key=g.message_key order by b.ts,b.id limit 1),
        (select b.data from base b where b.message_key=g.message_key order by b.ts desc,b.id desc limit 1),
        (select jsonb_agg(jsonb_build_object('id',h.id,'ts',h.ts,'event',h.data->>'event',
            'status',h.data->>'status','error',h.data->>'error') order by h.ts,h.id)
            from (select id,ts,data from base b where b.message_key=g.message_key
                order by ts desc,id desc limit %s) h)
        from matching g order by g.submitted_at desc,g.message_key limit %s offset %s"""
    # Materialise before evidence queries: the DB wrapper shares one cursor.
    rows = list(db.execute(query, *params, HISTORY_LIMIT, page_size, page_size * (page - 1)))
    total = db.single(common + 'select count(*) from matching', *params)
    records = []
    for key,msgid,submitted,last,count,opened,clicked,unsub,complaint,first_data,last_data,history in rows:
        record = {name: first_data[name] for name in FIELDS if name in first_data}
        record.update({name: last_data[name] for name in FIELDS
                       if name in last_data and last_data[name] is not None})
        # Only the latest transport event owns its error/status.
        for name in ('error', 'status'):
            if last_data.get(name) is None: record.pop(name, None)
        record.update(id=key, message_id=msgid, ts=submitted.isoformat()+'Z',
                      last_event_at=last.isoformat()+'Z', event_count=count,
                      open=opened, click=clicked, unsub=unsub, complaint=complaint,
                      history=[dict(event, ts=event['ts']+'Z') for event in (history or [])],
                      history_truncated=count > HISTORY_LIMIT)
        evidence = delivery_evidence(db, cid, msgid, {**record, 'event': 'Injection'}, submitted)
        if evidence: record['delivery'] = evidence
        record['summary_status'] = status_label(record)
        record['display_open'] = bool(opened or clicked)
        records.append(record)
    return {'records': records, 'page_size': page_size, 'total': total}


def export_messages(db, cid, end):
    page = 1
    while True:
        result = query_messages(db, cid, end=end, page=page, page_size=500)
        yield from result['records']
        if page * 500 >= result['total']: break
        page += 1
