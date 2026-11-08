"""Bounded aggregates for the operator; no recipients, raw diagnostics or external actions."""
from datetime import datetime,timedelta,timezone
import re
PROVIDERS={'spamhaus.org':'Spamhaus','spamcop.net':'SpamCop','barracudacentral.org':'Barracuda'}
from urllib.parse import urlsplit

def references(message):
    if not isinstance(message,str):return ()
    message=message[:4096]
    if not re.match(r'^\s*[45]\d{2}(?:[ -]|$)',message):return ()
    found=set()
    for token in message.split():
        token=token.strip('()[]<>,.;\"\'')
        if '.' not in token or '\\' in token:continue
        try:
            value=urlsplit(token if token.lower().startswith(('https://','http://')) else 'https://'+token)
            if value.username is not None or value.password is not None:continue
            host=(value.hostname or '').lower().rstrip('.')
        except ValueError:continue
        for root,name in PROVIDERS.items():
            if host==root or host.endswith('.'+root):found.add(name)
    return tuple(sorted(found))

def collect(db,owner,at=None):
    at=at or datetime.now(timezone.utc)
    end=at.astimezone(timezone.utc).replace(minute=0,second=0,microsecond=0)
    start=end-timedelta(hours=24);previous=start-timedelta(hours=24)
    owners=[row[0] for row in db.execute('select id from companies where cid=%s or id=%s order by id limit 101',owner,owner)]
    if len(owners)>100:raise ValueError('trend_scope_limit')
    # Existing counters are UTC hour buckets. Exclude the current partial hour.
    cutoff=[x.replace(tzinfo=None) for x in (start,previous,end)]
    summary=list(db.execute("""
      select 'broadcast',case when ts>=%s then 'current' else 'previous' end,
             domaingroupid,ip,sum(send),sum(soft),sum(hard),sum(defercnt)
      from hourstats where cid=%s and campcid=any(%s) and ts>=%s and ts<%s
      group by 2,domaingroupid,ip
      union all
      select 'transactional',case when ts>=%s then 'current' else 'previous' end,
             domain,'',sum(send),sum(soft),sum(hard),0
      from txnstats where cid=any(%s) and ts>=%s and ts<%s group by 2,domain
      order by 1,2,3,4 limit 101
    """,cutoff[0],owner,owners,cutoff[1],cutoff[2],cutoff[0],owners,cutoff[1],cutoff[2]))
    complete=len(summary)<=100
    grouped={}
    for channel,period,destination,ip,sent,soft,hard,deferred in summary[:100]:
        key=(channel,str(destination)[:253],str(ip)[:64])
        row=grouped.setdefault(key,{'channel':channel,'destination':key[1],'destination_kind':'configured recipient group' if channel=='broadcast' else 'recipient domain','sending_ip':key[2] or None,'current':dict(accepted=0,temporary=0,permanent=0,deferred=0),'previous':dict(accepted=0,temporary=0,permanent=0,deferred=0)})
        row[period]=dict(accepted=int(sent or 0),temporary=int(soft or 0),permanent=int(hard or 0),deferred=int(deferred or 0))
    for row in grouped.values():
        if any(v<0 for period in ('current','previous') for v in row[period].values()):raise ValueError('negative_delivery_counter')
    diagnostics=list(db.execute("""
      select channel,period,message,sum(n) from (
       select 'broadcast' as channel,case when ts>=%s then 'current' else 'previous' end as period,left(message,4096) as message,count as n
       from statmsgs where cid=%s and ts>=%s and ts<%s and msgtype in ('soft','hard','defer','err')
       and (message ilike '%%spamhaus%%' or message ilike '%%spamcop%%' or message ilike '%%barracuda%%')
       union all
       select 'transactional',case when ts>=%s then 'current' else 'previous' end,left(message,4096),count
       from txnstatmsgs where cid=any(%s) and ts>=%s and ts<%s and msgtype in ('soft','hard','defer','err')
       and (message ilike '%%spamhaus%%' or message ilike '%%spamcop%%' or message ilike '%%barracuda%%')
      ) events group by channel,period,message order by channel,period,message limit 201
    """,cutoff[0],owner,cutoff[1],cutoff[2],cutoff[0],owners,cutoff[1],cutoff[2]))
    complete=complete and len(diagnostics)<=200
    references_by_provider={}
    for channel,period,message,count in diagnostics[:200]:
        for provider in references(message):
            key=(provider,channel)
            row=references_by_provider.setdefault(key,{'provider':provider,'channel':channel,'current':0,'previous':0})
            row[period]+=int(count)
    return {'checked_at':at.isoformat(),'current_start':start.isoformat(),'previous_start':previous.isoformat(),'end':end.isoformat(),
            'complete':complete,'rows':list(grouped.values()),'blocklist_references':list(references_by_provider.values()),
            'scope':'Two complete 24-hour windows of recorded feedback counters. These are events, not unique recipients or Inbox placement. Retry/defer events can repeat; missing feedback is not successful delivery. Recipient domains/groups are not verified mailbox providers. Transactional counters do not retain a sending IP.'}
