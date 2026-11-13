"""Customer-scoped DMARC aggregate reporting. No sends, DNS edits, suppression or mailbox deletion."""
from datetime import datetime,timedelta,timezone
from email.utils import parseaddr
import hashlib
import json
import secrets
import time

import dns.resolver
import falcon
from psycopg2 import IntegrityError

from . import dmarc_mailbox as transport
from . import dmarc_managed as managed
from .dmarc_parser import domain, message_reports, InvalidReport
from .shared.db import open_db

LOCK=720880583
MAX_BATCH=50
MAX_STORED_REPORTS=2000
MAX_STORED_BYTES=64*1024*1024
MAX_MAIL_RECEIPTS=100000
COLLECTION_INTERVALS=(60,120,240,360)
DEFAULT_COLLECTION_INTERVAL=120

def now():return datetime.now(timezone.utc)
def stamp(value=None):return (value or now()).isoformat()
def next_collection_at(owner,config,state,backlog=False):
    interval=config.get('collection_interval_minutes',DEFAULT_COLLECTION_INTERVAL)
    errors=min(int(state.get('consecutive_errors',0)),8)
    minutes=min(interval,15*2**(errors-1)) if errors else 5 if backlog else interval
    stagger=int(hashlib.sha256(owner.encode()).hexdigest()[:8],16)%121
    return stamp(now()+timedelta(minutes=minutes,seconds=stagger))

def installed(db):return bool(db.single("select to_regclass('dmarc_mailboxes')"))
def authorize(req,write=False):
    if req.context.get('api') or not req.context.get('uid') or not req.context['db'].get_cid():
        raise falcon.HTTPForbidden()
    if write and req.get_header('X-DMARC-Action')!='1':raise falcon.HTTPForbidden()
    if req.query_string:raise falcon.HTTPBadRequest(title='Query parameters are not supported')
    return req.context['db'].get_cid()
def audit(db,owner,action,actor=None,data=None):
    db.execute('insert into dmarc_reporting_audit(owner_cid,action,actor,data) values(%s,%s,%s,%s)',owner,action,actor,data or {})
def current(db,owner,lock=False):
    return db.row('select id,revision,data,secret from dmarc_mailboxes where owner_cid=%s'+(' for update' if lock else ''),owner)

def validated(doc):
    allowed={'label','report_address','imap_host','imap_port','username','password','domains','enabled','collection_interval_minutes'}
    if not isinstance(doc,dict) or set(doc)-allowed:raise falcon.HTTPBadRequest(title='Invalid mailbox settings')
    for name in ('label','report_address','imap_host','username','password'):
        if name in doc and (not isinstance(doc[name],str) or len(doc[name])>1024 or any(ord(c)<32 for c in doc[name])):
            raise falcon.HTTPBadRequest(title='Invalid mailbox field')
    address=doc.get('report_address','').strip()
    if not address or parseaddr(address)[1]!=address or address.count('@')!=1 or any(c in '<>' or c.isspace() for c in address):
        raise falcon.HTTPBadRequest(title='A report email address is required')
    try:
        local,maildomain=address.rsplit('@',1)
        if not local or len(local)>64:raise ValueError()
        address=local+'@'+domain(maildomain)
        host=domain(doc.get('imap_host','').strip())
        domains=doc.get('domains')
        if not isinstance(domains,list) or not 1<=len(domains)<=20:raise ValueError()
        domains=sorted(set(domain(x.strip()) for x in domains if isinstance(x,str)))
        if not domains or len(domains)!=len(doc['domains']):raise ValueError()
    except (ValueError,TypeError):raise falcon.HTTPBadRequest(title='Enter valid unique domains and an IMAP hostname') from None
    if type(doc.get('imap_port',993)) is not int or doc.get('imap_port',993)!=993:
        raise falcon.HTTPBadRequest(title='IMAP requires certificate-verified TLS on port 993')
    if type(doc.get('enabled',True)) is not bool:raise falcon.HTTPBadRequest(title='Invalid enabled setting')
    interval=doc.get('collection_interval_minutes',DEFAULT_COLLECTION_INTERVAL)
    if type(interval) is not int or interval not in COLLECTION_INTERVALS:
        raise falcon.HTTPBadRequest(title='Choose an inbox check interval of one, two, four or six hours')
    username=doc.get('username','').strip()
    if not username:raise falcon.HTTPBadRequest(title='A mailbox username is required')
    return {'label':doc.get('label','').strip()[:120] or address,'report_address':address,
            'imap_host':host,'imap_port':993,'username':username,'enabled':doc.get('enabled',True),'collection_interval_minutes':interval},domains,doc.get('password','')

def save(db,owner,actor,doc):
    config,domains,password=validated(doc)
    with db.transaction():
        # Serialize initial creation as well as updates; credentials never enter audit data.
        db.execute('select pg_advisory_xact_lock(hashtextextended(%s,0))','dmarc-config:'+owner)
        old=current(db,owner,True)
        changed=not old or any(config[k]!=old[2].get(k) for k in ('imap_host','username','report_address'))
        identity=secrets.token_hex(16) if changed else old[0]
        if not password and (changed or not old[3]):raise falcon.HTTPBadRequest(title='Enter the mailbox password for this connection')
        try:secret=transport.seal(owner,identity,password) if password else old[3]
        except transport.MailboxError:raise falcon.HTTPServiceUnavailable(title='The operator must configure encrypted mailbox storage') from None
        old_domains=[x[0] for x in db.execute('select domain from dmarc_domains where owner_cid=%s and enabled',owner)]
        reset=changed or sorted(old_domains)!=domains
        config['state']={} if reset else dict(old[2].get('state',{}))
        config['state'].update(status='queued' if config['enabled'] else 'paused',error_code=None)
        if not reset and config['enabled'] and old[2].get('handover',{}).get('enabled'):
            for key in ('handover','managed_state','managed_next_due_at'):config[key]=old[2].get(key)
        config['next_due_at']=stamp()
        db.execute("""insert into dmarc_mailboxes(owner_cid,id,data,secret) values(%s,%s,%s,%s)
            on conflict(owner_cid) do update set id=excluded.id,revision=dmarc_mailboxes.revision+1,
            data=excluded.data,secret=excluded.secret,updated_at=now()""",owner,identity,config,secret)
        db.execute('update dmarc_domains set enabled=false where owner_cid=%s and not(domain=any(%s))',owner,domains)
        for name in domains:
            db.execute("""insert into dmarc_domains(owner_cid,domain,challenge) values(%s,%s,%s)
                on conflict(owner_cid,domain) do update set enabled=true,
                verified_at=case when dmarc_domains.enabled then dmarc_domains.verified_at else null end,
                proof=case when dmarc_domains.enabled then dmarc_domains.proof else null end""",owner,name,secrets.token_hex(24))
        audit(db,owner,'settings_saved',actor,{'domains':domains,'password_replaced':bool(password)})
    return overview(db,owner)

def domain_view(db,owner,address):
    result=[]
    profile=current(db,owner)
    is_managed=bool(profile and profile[2].get('mode')=='managed' and managed.installed(db))
    overlap=bool(profile and profile[2].get('handover',{}).get('enabled') and managed.installed(db))
    domains=list(db.execute('select domain,challenge,verified_at,proof from dmarc_domains where owner_cid=%s and enabled order by domain',owner))
    for name,challenge,verified,proof in domains:
        report_address=db.single('select managed_alias from dmarc_domains where owner_cid=%s and domain=%s',owner,name) if is_managed else address
        pending_address=db.single('select managed_alias from dmarc_domains where owner_cid=%s and domain=%s',owner,name) if overlap else None
        report_address=report_address or address
        dest=report_address.rsplit('@',1)[-1]
        result.append({'domain':name,'verified_at':stamp(verified) if verified else None,'proof':proof,
            'verification_record':{'name':'_edcom-dmarc.'+name,'type':'TXT','value':'edcom-dmarc-verification='+challenge},
            'report_uri':'mailto:'+report_address,
            'managed':is_managed,'managed_report_uri':'mailto:'+pending_address if pending_address else None,
            'external_authorization':None if dest==name or is_managed else {'name':name+'._report._dmarc.'+dest,'type':'TXT','value':'v=DMARC1'}})
    return result

def overview(db,owner):
    if not installed(db):return {'installed':False}
    row=current(db,owner)
    if not row:return {'installed':True,'configured':False,'domains':[],'reports':[],'managed':managed.availability(db)}
    identity,revision,data,secret=row
    public={k:data.get(k) for k in ('mode','label','report_address','imap_host','imap_port','username','enabled','state','next_due_at','collection_interval_minutes','handover','managed_state','managed_next_due_at')}
    public['collection_interval_minutes']=data.get('collection_interval_minutes',DEFAULT_COLLECTION_INTERVAL)
    public['password_configured']=bool(secret)
    reports=[dict(value,report_key=key,received_at=stamp(created)) for key,value,created in db.execute(
        "select report_key,data - 'rows',created_at from dmarc_reports where owner_cid=%s order by created_at desc limit 100",owner)]
    # Reports contain receiver claims, not evidence of Inbox placement or per-recipient delivery.
    stale=bool(data.get('enabled') and secret and data.get('next_due_at') and
               datetime.fromisoformat(data['next_due_at'])<now()-timedelta(minutes=15))
    if data.get('mode')=='managed':
        last=data.get('state',{}).get('collector_checked_at') or data.get('next_due_at')
        due=data.get('next_due_at')
        stale=bool(data.get('enabled') and (not last or datetime.fromisoformat(last)<now()-timedelta(minutes=5)
                   or (due and datetime.fromisoformat(due)<now()-timedelta(minutes=5))))
    managed_review=0
    if data.get('mode')=='managed' or data.get('handover',{}).get('enabled'):
        # An overlap retains ordinary IMAP receipts on the same mailbox identity.
        # Only managed-receiver messages can be held in its quarantine. The
        # UID namespace also recognises receipts written before managed_domain.
        managed_review=db.single("select count(*) from dmarc_mail_receipts where owner_cid=%s and mailbox_id=%s and (data->>'managed_domain' is not null or uidvalidity like %s) and (data->>'status' in ('unrecognised','conflict','quota_exceeded') or coalesce((data->'counts'->>'outside_scope')::int,0)>0)",owner,identity,'managed-%')
    from .dmarc_insights import overview as insights
    summary=insights(db,owner)
    receipt_capacity=db.single('select count(*) from dmarc_mail_receipts where owner_cid=%s',owner)>=MAX_MAIL_RECEIPTS
    return {'installed':True,'configured':True,'receipt_capacity_reached':receipt_capacity,'managed_review_messages':managed_review,'managed':managed.availability(db),'collector_stale':stale,'mailbox':public,'domains':domain_view(db,owner,data['report_address']),
            'reports':reports,'insights':summary,'quota_messages':db.single("select count(*) from dmarc_mail_receipts where owner_cid=%s and data->>'status'='quota_exceeded'",owner),'unresolved_conflicts':db.single("select count(*) from dmarc_mail_receipts where owner_cid=%s and data->>'status'='conflict'",owner),'message':'Read-only aggregate reports. Unrelated messages remain in the mailbox. Reports do not establish Inbox placement.'}

def txt_values(name):
    resolver=dns.resolver.Resolver();resolver.lifetime=5;resolver.timeout=2
    try:return [b''.join(x.strings).decode('utf-8') for x in resolver.resolve(name,'TXT')]
    except (dns.resolver.NoAnswer,dns.resolver.NXDOMAIN):return []
    except Exception:raise falcon.HTTPServiceUnavailable(title='DNS verification is temporarily unavailable') from None

def verify(db,owner,name,actor):
    try:name=domain(name)
    except ValueError:raise falcon.HTTPBadRequest(title='Invalid domain') from None
    challenge=db.single('select challenge from dmarc_domains where owner_cid=%s and domain=%s and enabled',owner,name)
    if not challenge:raise falcon.HTTPNotFound()
    if 'edcom-dmarc-verification='+challenge not in txt_values('_edcom-dmarc.'+name):
        raise falcon.HTTPConflict(title='The domain verification TXT record is not published yet')
    try:
        with db.transaction():
            db.execute('select pg_advisory_xact_lock(hashtextextended(%s,0))','dmarc-config:'+owner)
            row=current(db,owner,True)
            updated=db.single("""update dmarc_domains set verified_at=now(),proof='dns-challenge'
                where owner_cid=%s and domain=%s and challenge=%s and enabled returning domain""",owner,name,challenge)
            if not updated:raise falcon.HTTPConflict(title='Domain settings changed; refresh and retry')
            audit(db,owner,'domain_verified',actor,{'domain':name})
            if row:
                data=dict(row[2]);data['state']=dict(data.get('state',{}),last_uid=0)
                data['next_due_at']=stamp()
                db.execute('update dmarc_mailboxes set data=%s,revision=revision+1 where owner_cid=%s',data,owner)
    except IntegrityError:raise falcon.HTTPConflict(title='This domain is already connected to another customer') from None
    return overview(db,owner)

def request_collection(db,owner,actor):
    with db.transaction():
        row=current(db,owner,True)
        if not row or not row[2].get('enabled') or (not row[3] and row[2].get('mode')!='managed'):raise falcon.HTTPConflict(title='Configure an enabled mailbox first')
        data=dict(row[2]);last=data.get('last_requested_at')
        if last and now()-datetime.fromisoformat(last)<timedelta(seconds=60):
            raise falcon.HTTPTooManyRequests(title='Please wait one minute before requesting another check')
        data['last_requested_at']=stamp();data['next_due_at']=stamp()
        if data.get('handover',{}).get('enabled'):data['managed_next_due_at']=stamp()
        data['state']=dict(data.get('state',{}),status='queued')
        db.execute('update dmarc_mailboxes set data=%s where owner_cid=%s',data,owner)
        audit(db,owner,'collection_requested',actor)
    return {'queued':True,'message':'Mailbox check queued for the next five-minute scheduler tick.'}

def disconnect(db,owner,actor):
    with db.transaction():
        row=current(db,owner,True)
        if not row:raise falcon.HTTPNotFound()
        data=dict(row[2]);data['enabled']=False;data['state']=dict(data.get('state',{}),status='disconnected')
        db.execute('update dmarc_mailboxes set data=%s,secret=null,revision=revision+1 where owner_cid=%s',data,owner)
        audit(db,owner,'mailbox_disconnected',actor)
    return overview(db,owner)

def ingest(db,owner,identity,revision,uidvalidity,uid,raw,expected_domain=None):
    try:reports=message_reports(raw);error=None
    except InvalidReport as exc:reports=[];error=str(exc)
    with db.transaction():
        row=current(db,owner,True)
        if not row or row[0]!=identity or row[1]!=revision or not row[2].get('enabled'):return None
        if (db.single('select count(*) from dmarc_mail_receipts where owner_cid=%s',owner)>=MAX_MAIL_RECEIPTS
            and not db.single('select 1 from dmarc_mail_receipts where owner_cid=%s and mailbox_id=%s and uidvalidity=%s and uid=%s',owner,identity,uidvalidity,uid)):
            return {'status':'quota_exceeded','error_code':'receipt_capacity',
                'counts':{'imported':0,'duplicate':0,'conflict':0,'outside_scope':0,'quota_exceeded':1}}
        if expected_domain is not None and row[2].get('mode')!='managed' and not row[2].get('handover',{}).get('enabled'):return None
        allowed={x[0] for x in db.execute('select domain from dmarc_domains where owner_cid=%s and enabled and verified_at is not null',owner)}
        counts={'imported':0,'duplicate':0,'conflict':0,'outside_scope':0,'quota_exceeded':0};usage=None
        for report in reports:
            if report['domain'] not in allowed or (expected_domain is not None and report['domain']!=expected_domain):counts['outside_scope']+=1;continue
            old=db.row('select content_hash from dmarc_reports where owner_cid=%s and report_key=%s',owner,report['report_key'])
            if old:
                counts['duplicate' if old[0]==report['content_hash'] else 'conflict']+=1
                continue
            if usage is None:
                count,used=db.row("select count(*),coalesce(sum(octet_length(data::text)),0) from dmarc_reports where owner_cid=%s",owner)
                usage=[count,used]
            size=len(json.dumps(report,ensure_ascii=False).encode('utf-8'))+1024
            if usage[0]>=MAX_STORED_REPORTS or usage[1]+size>MAX_STORED_BYTES:
                counts['quota_exceeded']+=1;continue
            usage[0]+=1;usage[1]+=size
            db.execute('insert into dmarc_reports(owner_cid,report_key,domain,content_hash,data) values(%s,%s,%s,%s,%s)',
                       owner,report['report_key'],report['domain'],report['content_hash'],report)
            counts['imported']+=1
        receipt={'status':'unrecognised' if error else 'quota_exceeded' if counts['quota_exceeded'] else 'conflict' if counts['conflict'] else 'processed',
                 'error_code':error,'counts':counts}
        if expected_domain is not None:receipt['managed_domain']=expected_domain
        db.execute("""insert into dmarc_mail_receipts(owner_cid,mailbox_id,uidvalidity,uid,data) values(%s,%s,%s,%s,%s)
            on conflict(owner_cid,mailbox_id,uidvalidity,uid) do update set data=excluded.data""",owner,identity,uidvalidity,uid,receipt)
        state_key='managed_state' if expected_domain is not None and row[2].get('mode')!='managed' else 'state'
        data=dict(row[2]);state=dict(data.get(state_key,{}));state.update(uidvalidity=uidvalidity,last_uid=uid)
        data[state_key]=state
        db.execute('update dmarc_mailboxes set data=%s where owner_cid=%s and revision=%s',data,owner,revision)
        return receipt

def collect(db,owner):
    lock_name='dmarc-mailbox:'+owner
    if not db.single('select pg_try_advisory_lock(hashtextextended(%s,0))',lock_name):
        return {'status':'already_running'}
    try:return _collect(db,owner)
    finally:db.execute('select pg_advisory_unlock(hashtextextended(%s,0))',lock_name)

def _collect(db,owner):
    row=current(db,owner)
    if not row or not row[2].get('enabled') or not row[3]:return {'status':'disabled'}
    identity,revision,config,secret=row
    if not db.single('select 1 from dmarc_domains where owner_cid=%s and enabled and verified_at is not null limit 1',owner):
        state=dict(config.get('state',{}),status='domain_verification_required',last_checked_at=stamp())
        db.execute('update dmarc_mailboxes set data=data || %s where owner_cid=%s and revision=%s',{'state':state,'next_due_at':stamp(now()+timedelta(minutes=config.get('collection_interval_minutes',DEFAULT_COLLECTION_INTERVAL)))},owner,revision)
        return state
    state=dict(config.get('state',{}));counts={'imported':0,'duplicate':0,'conflict':0,'outside_scope':0,'unrecognised':0,'quota_exceeded':0};backlog=False
    try:
        password=transport.unseal(owner,identity,secret)
        with transport.connect(config['imap_host'],config['username'],password) as client:
            validity=transport.uid_validity(client)
            after=state.get('last_uid',0) if state.get('uidvalidity')==validity else 0
            state.update(uidvalidity=validity,last_uid=after)
            uids=transport.pending_uids(client,after,MAX_BATCH)
            for uid in uids:
                try:raw=transport.fetch_message(client,uid)
                except transport.MailboxError as exc:
                    if str(exc)!='message_size':raise
                    raw=None
                receipt=ingest(db,owner,identity,revision,validity,uid,raw)
                if receipt is None:return {'status':'settings_changed'}
                for key,value in receipt['counts'].items():counts[key]+=value
                if receipt['status']=='unrecognised':counts['unrecognised']+=1
                state.update(uidvalidity=validity,last_uid=uid)
            backlog=len(uids)==MAX_BATCH
        state.update(status='warning' if counts['conflict'] or counts['quota_exceeded'] else 'connected',last_checked_at=stamp(),
                     last_success_at=stamp(),last_counts=counts,error_code=None,consecutive_errors=0)
    except transport.MailboxError as exc:
        state.update(status='error',last_checked_at=stamp(),error_code=str(exc),
                     consecutive_errors=min(int(state.get('consecutive_errors',0))+1,8))
    if counts['imported']:state['last_new_report_at']=stamp()
    due=next_collection_at(owner,config,state,backlog)
    db.execute('update dmarc_mailboxes set data=data || %s where owner_cid=%s and revision=%s',
               {'state':state,'next_due_at':due},owner,revision)
    return state

def tick():
    started=time.monotonic()
    with open_db() as db:
        if not installed(db) or not db.single('select pg_try_advisory_lock(%s)',LOCK):return
        try:
            owners=[x[0] for x in db.execute("""select owner_cid from dmarc_mailboxes
                where data->>'enabled'='true' and secret is not null
                and (data->>'next_due_at')::timestamptz<=now()
                order by (data->>'next_due_at')::timestamptz limit 12""")]
            for owner in owners:
                if time.monotonic()-started>120:break
                before=current(db,owner)
                try:collect(db,owner)
                except Exception:
                    # Fixed diagnostic only. Never log server replies, messages or credentials.
                    latest=current(db,owner)
                    if not before or not latest or latest[:2]!=before[:2]:continue
                    state=dict(latest[2].get('state',{}),status='error',error_code='collector_failed',last_checked_at=stamp())
                    state['consecutive_errors']=min(int(state.get('consecutive_errors',0))+1,8)
                    db.execute('update dmarc_mailboxes set data=data || %s where owner_cid=%s and id=%s and revision=%s',
                        {'state':state,'next_due_at':next_collection_at(owner,latest[2],state)},owner,latest[0],latest[1])
        finally:db.execute('select pg_advisory_unlock(%s)',LOCK)

class Overview:
    def on_get(self,req,resp):
        owner=authorize(req);req.context['result']=overview(req.context['db'],owner)
    def on_put(self,req,resp):
        owner=authorize(req,True)
        if not installed(req.context['db']):raise falcon.HTTPServiceUnavailable(title='DMARC reporting migration required')
        req.context['result']=save(req.context['db'],owner,req.context.get('uid'),req.context.get('doc'))

class Action:
    def on_post(self,req,resp,action):
        owner=authorize(req,True);db=req.context['db'];doc=req.context.get('doc')
        if not installed(db):raise falcon.HTTPServiceUnavailable(title='DMARC reporting migration required')
        if not isinstance(doc,dict):raise falcon.HTTPBadRequest(title='Invalid action')
        if action=='verify' and set(doc)=={'domain'}:result=verify(db,owner,doc['domain'],req.context.get('uid'))
        elif action=='collect' and not doc:result=request_collection(db,owner,req.context.get('uid'))
        elif action=='cancel-handover' and not doc:result=managed.cancel_handover(db,owner,req.context.get('uid'))
        elif action=='complete-handover' and doc=={'confirm_stop_imap':True} and type(doc.get('confirm_stop_imap')) is bool:result=managed.complete_handover(db,owner,req.context.get('uid'))
        elif action=='disconnect' and not doc:result=disconnect(db,owner,req.context.get('uid'))
        else:raise falcon.HTTPBadRequest(title='Invalid action')
        req.context['result']=result

class ReportDetail:
    def on_get(self,req,resp,report_key):
        owner=authorize(req)
        if not installed(req.context['db']):raise falcon.HTTPServiceUnavailable(title='DMARC reporting migration required')
        if len(report_key)!=64 or any(c not in '0123456789abcdef' for c in report_key):raise falcon.HTTPNotFound()
        value=req.context['db'].single('select data from dmarc_reports where owner_cid=%s and report_key=%s',owner,report_key)
        if not value:raise falcon.HTTPNotFound()
        result=dict(value);result['row_count']=len(value['rows']);result['rows']=value['rows'][:200]
        req.context['result']=result
