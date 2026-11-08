"""Read-only transaction delays; never retries or mutates queue ownership."""
from datetime import datetime,timedelta,timezone
from .shared.utils import parse_txnid
MAX_EVENTS=20000
MAX_QUEUE=10000
WINDOW_DAYS=7
WARNING_SECONDS=300
def age(at,stamp):
    if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=timezone.utc)
    seconds=(at-stamp).total_seconds()
    return seconds if seconds>=0 else None
def collect(db,owner,at=None):
    at=at or datetime.now(timezone.utc)
    if at.tzinfo is None:raise ValueError('timezone_required')
    owners=[row[0] for row in db.execute('select id from companies where cid=%s or id=%s order by id limit 101',owner,owner)]
    if len(owners)>100:raise ValueError('queue_scope_limit')
    events=list(db.execute("""select cid,msgid,ts,data->>'event' from txnsends
        where cid=any(%s) and ts>=%s and data->>'event' in ('Injection','Delivery','Error','Hard Bounce')
        and not (msgid is null and data->>'event'='Injection' and coalesce(data->>'status','')='Sent')
        order by ts desc,id limit %s""",owners,(at-timedelta(days=WINDOW_DAYS)).replace(tzinfo=None),MAX_EVENTS+1))
    queued=list(db.execute("select cid,data->>'campid' from txnqueue where cid=any(%s) order by id limit %s",owners,MAX_QUEUE+1))
    complete=len(events)<=MAX_EVENTS and len(queued)<=MAX_QUEUE
    injections={};results=set();invalid=0
    for cid,msgid,ts,event in events[:MAX_EVENTS]:
        if not isinstance(msgid,str) or not msgid:invalid+=1;continue
        key=(cid,msgid)
        if event=='Injection':
            if key not in injections or ts<injections[key]:injections[key]=ts
        elif age(at,ts) is None:invalid+=1
        else:results.add(key)
    waiting_keys=set();waiting_ages=[];unknown_queued=0;inconsistent=0
    for cid,campid in queued[:MAX_QUEUE]:
        if not isinstance(campid,str) or len(campid)!=44 or not campid.isascii() or not campid.isalnum():
            unknown_queued+=1;continue
        key=(cid,parse_txnid(campid)[0]);waiting_keys.add(key)
        if key in results:inconsistent+=1
        stamp=injections.get(key);value=age(at,stamp) if stamp is not None else None
        if value is None:unknown_queued+=1
        else:waiting_ages.append(value)
    unresolved=[age(at,stamp) for key,stamp in injections.items() if key not in results and key not in waiting_keys]
    unknown_outcome=sum(x is None for x in unresolved)
    unresolved_ages=[x for x in unresolved if x is not None]
    complete=complete and not invalid and not unknown_queued and not unknown_outcome and not inconsistent
    def segment(count,ages,unknown):
        return {'count':count,'oldest_age_seconds':max(ages) if ages else None,
                'over_five_minutes':sum(x>=WARNING_SECONDS for x in ages),'unknown_age':unknown}
    return {'checked_at':at.isoformat(),'window_start':(at-timedelta(days=WINDOW_DAYS)).isoformat(),
            'complete':complete,'events_scanned':min(len(events),MAX_EVENTS),
            'application_queue':segment(min(len(queued),MAX_QUEUE),waiting_ages,unknown_queued),
            'awaiting_recorded_result':segment(len(unresolved),unresolved_ages,unknown_outcome),
            'inconsistent_queued_results':inconsistent,'invalid_event_identities':invalid,
            'scope':'Application queue rows and seven days of transactional injection/result records. A missing recorded result can mean a worker wait, provider delay, lost feedback or an error; it is not proof a message needs resending. Delivery events can describe backend acceptance and do not prove Inbox placement. Completed previews without a message ID, older injections and native per-recipient memory queues are not covered.'}
def status(value):
    if not value['complete']:return 'unknown'
    if value['application_queue']['over_five_minutes'] or value['awaiting_recorded_result']['over_five_minutes']:return 'warning'
    return 'pass'
