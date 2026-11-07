"""Customer-managed reporting addresses backed by a receive-only SMTP spool."""
from pathlib import Path
import json,secrets,time
from datetime import datetime,timedelta
import falcon
from . import dmarc_spool as spool
from .dmarc_parser import domain
from .shared.db import open_db

CONFIG=Path('/config/dmarc-managed.json')
SPOOL=Path('/managed-dmarc/spool.sqlite')
LOCK=720880584

def configuration():
    if not CONFIG.exists():return None
    if CONFIG.is_symlink() or CONFIG.stat().st_mode&0o077 or CONFIG.stat().st_size>4096:
        raise ValueError('managed_configuration')
    doc=json.loads(CONFIG.read_text())
    if (not isinstance(doc,dict) or set(doc)!={'format','reporting_domain','ready'}
        or type(doc['format']) is not int or doc['format']!=1 or type(doc['ready']) is not bool):
        raise ValueError('managed_configuration')
    domain(doc['reporting_domain'])
    return doc

def installed(db):
    return bool(db.single("select 1 from information_schema.columns where table_name='dmarc_domains' and column_name='managed_alias'"))

def availability(db):
    try:cfg=configuration()
    except (ValueError,OSError,TypeError):return {'available':False,'reason':'configuration'}
    return {'available':bool(cfg and cfg['ready'] and installed(db)),
        'reporting_domain':cfg['reporting_domain'] if cfg else None}

def save(db,owner,actor,doc):
    from . import dmarc_reporting as m
    if not availability(db)['available']:raise falcon.HTTPServiceUnavailable(title='Managed DMARC reception is not ready')
    if (not isinstance(doc,dict) or set(doc) not in ({'domains','enabled','confirm_switch'},{'domains','enabled','confirm_switch','prepare_only'})
        or ('prepare_only' in doc and type(doc['prepare_only']) is not bool)
        or type(doc['enabled']) is not bool or type(doc['confirm_switch']) is not bool
        or not isinstance(doc['domains'],list) or not 1<=len(doc['domains'])<=20):
        raise falcon.HTTPBadRequest(title='Invalid managed reporting settings')
    try:
        domains=sorted(set(domain(x.strip()) for x in doc['domains']))
        if len(domains)!=len(doc['domains']):raise ValueError()
    except (ValueError,TypeError,AttributeError):raise falcon.HTTPBadRequest(title='Enter valid unique domains') from None
    if doc.get('prepare_only'):return prepare_handover(db,owner,actor,domains,doc['enabled'])
    cfg=configuration()
    with db.transaction():
        db.execute('select pg_advisory_xact_lock(hashtextextended(%s,0))','dmarc-config:'+owner)
        old=m.current(db,owner,True)
        if old and old[2].get('mode','imap')!='managed' and not doc['confirm_switch']:
            raise falcon.HTTPConflict(title='Confirm switching from your own mailbox; its saved reports will be retained')
        changed=not old or old[2].get('mode','imap')!='managed'
        identity=secrets.token_hex(16) if changed else old[0]
        data={'mode':'managed','label':'EDCOM-managed reporting','report_address':'reports@'+cfg['reporting_domain'],
            'enabled':doc['enabled'],'state':{'status':'queued' if doc['enabled'] else 'paused'},'next_due_at':m.stamp()}
        db.execute("""insert into dmarc_mailboxes(owner_cid,id,data) values(%s,%s,%s)
            on conflict(owner_cid) do update set id=excluded.id,revision=dmarc_mailboxes.revision+1,
            data=excluded.data,secret=null,updated_at=now()""",owner,identity,data)
        db.execute('update dmarc_domains set enabled=false where owner_cid=%s and not(domain=any(%s))',owner,domains)
        for name in domains:
            alias='r-'+secrets.token_hex(24)+'@'+cfg['reporting_domain']
            db.execute("""insert into dmarc_domains(owner_cid,domain,challenge,managed_alias) values(%s,%s,%s,%s)
                on conflict(owner_cid,domain) do update set enabled=true,
                managed_alias=coalesce(dmarc_domains.managed_alias,excluded.managed_alias),
                verified_at=case when dmarc_domains.enabled then dmarc_domains.verified_at else null end,
                proof=case when dmarc_domains.enabled then dmarc_domains.proof else null end""",owner,name,secrets.token_hex(24),alias)
        m.audit(db,owner,'managed_settings_saved',actor,{'domains':domains,'replaced_imap':changed and bool(old)})
    return m.overview(db,owner)

def routes(db):
    # The authoritative owner is always resolved here, never from mail headers
    # or the receiver's writable SQLite database.
    return list(db.execute("""select d.managed_alias,d.owner_cid,d.domain,m.id,m.revision
        from dmarc_domains d join dmarc_mailboxes m using(owner_cid)
        where d.enabled and d.verified_at is not null and d.managed_alias is not null
        and m.data->>'enabled'='true' and (m.data->>'mode'='managed' or m.data->'handover'->>'enabled'='true')"""))

def collect(db,scheduled=False):
    from . import dmarc_reporting as m
    if not availability(db)['available']:return {'status':'unavailable'}
    routing={row[0]:row[1:] for row in routes(db)}
    spool.synchronize(SPOOL,routing)
    profiles=list(db.execute("select owner_cid,revision,data from dmarc_mailboxes where data->>'enabled'='true' and (data->>'mode'='managed' or data->'handover'->>'enabled'='true') order by coalesce(data->>'managed_next_due_at',data->>'next_due_at') nulls first"))
    def due(data):
        try:
            value=data.get('next_due_at') if data.get('mode')=='managed' else data.get('managed_next_due_at')
            return not value or datetime.fromisoformat(value)<=m.now()
        except (ValueError,TypeError):return True
    eligible={owner for owner,revision,data in profiles if not scheduled or due(data)}
    if scheduled:eligible=set([owner for owner,revision,data in profiles if owner in eligible][:12])
    aliases=[address for address,route in routing.items() if route[0] in eligible]
    processed=0;started=time.monotonic();totals={};attention=set()
    for uid,address,raw in spool.pending(SPOOL,addresses=aliases if scheduled else None):
        if time.monotonic()-started>90:break
        route=routing.get(address)
        if not route:
            spool.quarantine(SPOOL,uid,'revoked');continue
        owner,name,identity,revision=route
        receipt=m.ingest(db,owner,identity,revision,'managed-'+identity,uid,raw,expected_domain=name)
        if receipt is None:continue
        counts=receipt['counts']
        reason=receipt['status'] if receipt['status'] in ('unrecognised','conflict','quota_exceeded') else (
            'outside_scope' if counts['outside_scope'] else None)
        if reason:spool.quarantine(SPOOL,uid,reason)
        else:spool.acknowledge(SPOOL,uid)
        processed+=1
        total=totals.setdefault(owner,{'imported':0,'duplicate':0,'conflict':0,'outside_scope':0,'quota_exceeded':0,'unrecognised':0})
        for key,value in counts.items():total[key]+=value
        total['unrecognised']+=int(reason=='unrecognised')
        if reason:attention.add(owner)
    remaining=spool.pending_counts(SPOOL,aliases) if len(aliases)<=240 else {}
    spool.cleanup(SPOOL)
    # Refresh heartbeat even for an empty inbox. Preserve existing counts and
    # distinguish scheduler liveness from actual report arrival.
    for owner,revision,data in profiles:
        latest=m.current(db,owner)
        if not latest or latest[1]!=revision:continue
        state_key='state' if latest[2].get('mode')=='managed' else 'managed_state'
        due_key='next_due_at' if state_key=='state' else 'managed_next_due_at'
        state=dict(latest[2].get(state_key,{}),collector_checked_at=m.stamp())
        update={}
        if owner in eligible:
            state.update(last_checked_at=m.stamp(),last_success_at=m.stamp())
            if owner in totals:
                state['last_counts']=totals[owner]
                if totals[owner]['imported']:state['last_new_report_at']=m.stamp()
            state['status']=('warning' if owner in attention else 'connected') if any(row[0]==owner for row in routing.values()) else 'domain_verification_required'
            waiting=sum(remaining.get(address,0) for address,route in routing.items() if route[0]==owner)
            state['pending_messages']=waiting
            if waiting and owner not in attention:state['status']='catching_up'
            update[due_key]=m.stamp(m.now()+timedelta(minutes=5 if waiting else 15))
        update[state_key]=state
        db.execute('update dmarc_mailboxes set data=data || %s where owner_cid=%s and revision=%s',update,owner,revision)
    result={'status':'connected','processed':processed,'spool':spool.metrics(SPOOL),'checked_at':m.stamp(),'mapped_addresses':len(routing)}
    # The operator monitor stores only queue counters and a heartbeat, never raw
    # reports or customer credentials. Use its configured infrastructure owner.
    from . import host_health
    host_cfg=host_health.configuration()
    if host_cfg:
        owner=host_cfg['owner_cid']
        with db.transaction():
            db.execute('insert into deliverability_monitor_state(owner_cid) values(%s) on conflict do nothing',owner)
            db.execute('select data from deliverability_monitor_state where owner_cid=%s for update',owner)
            db.execute('update deliverability_monitor_state set data=data || %s where owner_cid=%s',{'dmarc_receiver':result},owner)
    return result

def tick():
    with open_db() as db:
        if not installed(db) or not db.single('select pg_try_advisory_lock(%s)',LOCK):return
        try:collect(db,scheduled=True)
        finally:db.execute('select pg_advisory_unlock(%s)',LOCK)

class Settings:
    def on_put(self,req,resp):
        from . import dmarc_reporting as m
        owner=m.authorize(req,True)
        req.context['result']=save(req.context['db'],owner,req.context['uid'],req.context.get('doc'))

def observations(db,owner,make):
    from . import host_health
    from . import dmarc_reporting as m
    try:cfg=configuration();host_cfg=host_health.configuration()
    except (ValueError,OSError,TypeError):return []
    if not cfg or not host_cfg or host_cfg['owner_cid']!=owner:return []
    state=db.single('select data from deliverability_monitor_state where owner_cid=%s',owner) or {}
    value=state.get('dmarc_receiver')
    status='not configured';message='Managed reception has not been activated';evidence={}
    if cfg['ready']:
        status='unavailable';message='No receiver collection heartbeat'
        if value:
            evidence=value
            try:age=(m.now()-host_health.moment(value['checked_at'])).total_seconds()
            except (ValueError,KeyError):age=999999
            pending=value.get('spool',{}).get('pending',{}).get('messages',0)
            held=value.get('spool',{}).get('quarantine',{}).get('messages',0)
            status='stale' if age>300 or age< -120 else 'warning' if pending>100 or held else 'pass'
            message='Managed receiver collection and spool'
    return [make('managed-dmarc-receiver','Managed DMARC receiver','operations',status,message,evidence,
        'Check receiver TLS, SMTP admission, scheduler heartbeat and queued/quarantined mail. Raw mail expires from quarantine after seven days; pending mail is retained.')]

def prepare_handover(db,owner,actor,domains,enabled):
    from . import dmarc_reporting as m
    if not enabled:raise falcon.HTTPBadRequest(title='Keep collection enabled while preparing the new address')
    cfg=configuration()
    with db.transaction():
        db.execute('select pg_advisory_xact_lock(hashtextextended(%s,0))','dmarc-config:'+owner)
        old=m.current(db,owner,True)
        existing=sorted(row[0] for row in db.execute('select domain from dmarc_domains where owner_cid=%s and enabled',owner))
        if not old or old[2].get('mode','imap')!='imap' or not old[2].get('enabled') or not old[3]:
            raise falcon.HTTPConflict(title='An enabled inbox connection is needed for an overlap period')
        if domains!=existing:
            raise falcon.HTTPConflict(title='Keep the same monitored domains while preparing the new addresses')
        data=dict(old[2])
        data['handover']={'enabled':True,'status':'prepared'}
        data['managed_state']=dict(data.get('managed_state',{}),status='queued')
        data['managed_next_due_at']=m.stamp()
        for name in domains:
            alias='r-'+secrets.token_hex(24)+'@'+cfg['reporting_domain']
            db.execute('update dmarc_domains set managed_alias=coalesce(managed_alias,%s) where owner_cid=%s and domain=%s',alias,owner,name)
        db.execute('update dmarc_mailboxes set data=%s,revision=revision+1 where owner_cid=%s',data,owner)
        m.audit(db,owner,'managed_handover_prepared',actor,{'domains':domains})
    return m.overview(db,owner)

def cancel_handover(db,owner,actor):
    from . import dmarc_reporting as m
    with db.transaction():
        db.execute('select pg_advisory_xact_lock(hashtextextended(%s,0))','dmarc-config:'+owner)
        row=m.current(db,owner,True)
        if not row or row[2].get('mode','imap')!='imap' or not row[2].get('handover',{}).get('enabled'):
            raise falcon.HTTPConflict(title='There is no overlap period to cancel')
        data=dict(row[2])
        for key in ('handover','managed_state','managed_next_due_at'):data.pop(key,None)
        db.execute('update dmarc_mailboxes set data=%s,revision=revision+1 where owner_cid=%s',data,owner)
        m.audit(db,owner,'managed_handover_cancelled',actor)
    return m.overview(db,owner)

def complete_handover(db,owner,actor):
    from . import dmarc_reporting as m
    snapshot=m.current(db,owner)
    if not snapshot or snapshot[2].get('mode','imap')!='imap' or not snapshot[2].get('enabled') or not snapshot[2].get('handover',{}).get('enabled'):
        raise falcon.HTTPConflict(title='Prepare the new reporting addresses first')
    domains=list(db.execute('select domain,managed_alias,verified_at from dmarc_domains where owner_cid=%s and enabled order by domain',owner))
    if not domains:raise falcon.HTTPConflict(title='Verify at least one monitored domain first')
    for name,address,verified in domains:
        if not address or not verified:raise falcon.HTTPConflict(title='Verify every monitored domain first')
        records=[v for v in m.txt_values('_dmarc.'+name) if v.strip().split(';',1)[0].strip().lower()=='v=dmarc1']
        destinations=set();tags={}
        if len(records)==1:
            for part in records[0].split(';'):
                key,sep,value=part.strip().partition('=')
                key=key.lower()
                if not sep or key in tags:
                    raise falcon.HTTPConflict(title='The DMARC record contains invalid or repeated settings; keep the old inbox connected')
                tags[key]=value.strip()
                if key=='rua':destinations.update(x.strip().split('!',1)[0].lower() for x in value.split(','))
        if tags.get('p') not in ('none','quarantine','reject'):
            raise falcon.HTTPConflict(title='Check the current DMARC policy before stopping the old inbox')
        if 'mailto:'+address.lower() not in destinations:
            raise falcon.HTTPConflict(title='Add the new reporting address to the existing DMARC record before stopping the old inbox')
        if not any(v.strip().split(';',1)[0].strip().lower()=='v=dmarc1' for v in m.txt_values(name+'._report._dmarc.'+address.rsplit('@',1)[1])):
            raise falcon.HTTPConflict(title='The new reporting destination is not authorised in DNS yet')
        received=db.single("""select 1 from dmarc_mail_receipts where owner_cid=%s and mailbox_id=%s
            and uidvalidity=%s and data->>'managed_domain'=%s
            and (coalesce((data->'counts'->>'imported')::int,0)+coalesce((data->'counts'->>'duplicate')::int,0))>0 limit 1""",
            owner,snapshot[0],'managed-'+snapshot[0],name)
        if not received:raise falcon.HTTPConflict(title='Wait for a matching report at each new address before stopping the old inbox')
    with db.transaction():
        db.execute('select pg_advisory_xact_lock(hashtextextended(%s,0))','dmarc-config:'+owner)
        row=m.current(db,owner,True)
        current_domains=list(db.execute('select domain,managed_alias,verified_at from dmarc_domains where owner_cid=%s and enabled order by domain',owner))
        if not row or row[0:2]!=snapshot[0:2] or current_domains!=domains:
            raise falcon.HTTPConflict(title='Reporting settings changed; refresh and try again')
        data={'mode':'managed','enabled':True,'label':'EDCOM-managed reporting',
              'report_address':'reports@'+configuration()['reporting_domain'],
              'state':row[2].get('managed_state',{}),'next_due_at':m.stamp()}
        db.execute('update dmarc_mailboxes set data=%s,secret=null,revision=revision+1 where owner_cid=%s',data,owner)
        m.audit(db,owner,'managed_handover_completed',actor,{'domains':[x[0] for x in domains]})
    return m.overview(db,owner)
