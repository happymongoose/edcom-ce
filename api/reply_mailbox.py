"""One operator-managed IMAP inbox; opaque per-send routes keep customer ownership."""
import hashlib,json,re,secrets,smtplib,socket,ssl,stat,os,time
from pathlib import Path
from datetime import datetime,timedelta
from email import policy
from email.parser import BytesParser
from email.message import EmailMessage
from email.utils import getaddresses,parseaddr,formataddr,formatdate
import falcon
from . import dmarc_mailbox as mailbox,customer_connections as connections
from .shared.db import open_db

CONFIG=Path('/config/reply-mailbox.json')
CENTRAL='__edcom_central_replies__'
LOCK=720880585
HEADERS='(BODY.PEEK[HEADER.FIELDS (FROM TO CC DELIVERED-TO X-ORIGINAL-TO ENVELOPE-TO MESSAGE-ID AUTO-SUBMITTED X-AUTOREPLY X-AUTORESPOND PRECEDENCE CONTENT-TYPE RETURN-PATH X-EDCOM-REPLY-FORWARD)])'
def stamp():return datetime.utcnow().isoformat()+'Z'
def configuration():
    try:
        fd=os.open(CONFIG,os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,'r') as source:
            info=os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode&0o077 or info.st_size>8192:raise ValueError()
            cfg=json.load(source)
        if set(cfg)!={'format','id','imap_host','username','secret','reply_address','smtp_host','smtp_port'} or cfg['format']!=1 or cfg['smtp_port']!=465:raise ValueError()
        if not re.fullmatch(r'[a-f0-9]{32}',cfg['id']):raise ValueError()
        from .dmarc_parser import domain
        domain(cfg['imap_host']);domain(cfg['smtp_host'])
        local,host=cfg['reply_address'].split('@');domain(host)
        if not re.fullmatch(r'[a-z0-9._-]{1,30}',local):raise ValueError()
        return cfg
    except (OSError,ValueError,TypeError,KeyError):return None

def current(db,cid):return db.row('select connection_id,data from automation_reply_settings where cid=%s',cid)
def secret(cfg):return mailbox.unseal(CENTRAL,cfg['id'],cfg['secret'])
def available(db,cfg=None):
    cfg=cfg or configuration();cursor=current(db,CENTRAL)
    return bool(cfg and cursor and cursor[0]==cfg['id'] and cursor[1].get('mode')=='central_imap_cursor')
def public(db,cid):
    row=current(db,cid);data=row[1] if row and row[1].get('mode')=='central_imap' else {}
    cfg=configuration();cursor=current(db,CENTRAL)
    forwarding=dict(db.execute("select data->>'forward_status',count(*) from automation_replies where cid=%s group by data->>'forward_status'",cid))
    state=(cursor[1].get('state') or {}) if cursor and cfg and cursor[0]==cfg['id'] else {}
    return {'available':available(db,cfg),'configured':bool(data),'enabled':bool(data.get('enabled')),
        'revision':data.get('revision',0),'reply_domain':cfg['reply_address'].split('@')[1] if cfg else None,
        'state':{key:state[key] for key in ('status','checked_at','error_code') if key in state},'forwarding':forwarding}

def initialize(db):
    cfg=configuration()
    if not cfg:raise ValueError('central_reply_configuration_unavailable')
    if available(db,cfg):return
    with mailbox.connect(cfg['imap_host'],cfg['username'],secret(cfg)) as client:
        validity=mailbox.uid_validity(client);_,values=client.response('UIDNEXT');raw=values[0] if values else None
        if not isinstance(raw,bytes) or not re.fullmatch(rb'[0-9]{1,10}',raw) or not 0<int(raw)<2**32:raise mailbox.MailboxError('mail_uidnext_missing')
        data={'mode':'central_imap_cursor','uid_validity':validity,'last_uid':int(raw)-1,'state':{'status':'connected','checked_at':stamp()}}
    db.execute('insert into automation_reply_settings(cid,connection_id,data) values(%s,%s,%s) on conflict(cid) do update set connection_id=excluded.connection_id,data=excluded.data',CENTRAL,cfg['id'],data)

class Settings:
    def on_get(self,req,resp):
        cid=connections.authorize(req);req.context['result']=public(req.context['db'],cid);resp.set_header('Cache-Control','no-store')
    def on_post(self,req,resp):
        cid=connections.authorize(req,True);db=req.context['db'];doc=req.context.get('doc')
        if not isinstance(doc,dict) or set(doc)!={'revision','enabled'} or type(doc['revision']) is not int or type(doc['enabled']) is not bool:
            raise falcon.HTTPBadRequest(title='Invalid reply tracking settings')
        cfg=configuration()
        if doc['enabled'] and not available(db,cfg):raise falcon.HTTPServiceUnavailable(title='The central reply inbox is not ready',description='The EDCOM operator must connect and verify the reply inbox first.')
        with db.transaction():
            db.execute('select pg_advisory_xact_lock(hashtextextended(%s,0))','reply-settings:'+cid)
            old=current(db,cid);data=old[1] if old and old[1].get('mode')=='central_imap' else {}
            if data.get('revision',0)!=doc['revision']:raise falcon.HTTPConflict(title='Reply tracking changed. Reload before saving.')
            identity=old[0] if data else secrets.token_hex(16)
            value={'mode':'central_imap','mailbox_id':cfg['id'] if cfg else data.get('mailbox_id'),'enabled':doc['enabled'],'revision':doc['revision']+1}
            db.execute('insert into automation_reply_settings(cid,connection_id,data) values(%s,%s,%s) on conflict(cid) do update set connection_id=excluded.connection_id,data=excluded.data',cid,identity,value)
        from .shared.utils import user_log
        user_log(req,'reply',('enabled' if doc['enabled'] else 'disabled')+' central inbox reply tracking.')
        req.context['result']=public(db,cid);resp.set_header('Cache-Control','no-store')

def fetch_headers(client,uid):
    client.literal_bytes=0;status,data=client.uid('FETCH',str(uid),HEADERS)
    values=[part[1] for part in data if isinstance(part,tuple) and len(part)==2 and isinstance(part[1],bytes)] if status=='OK' else []
    if len(values)!=1 or len(values[0])>65536:raise mailbox.MailboxError('reply_headers_unavailable')
    return values[0]

class PinnedSMTP(smtplib.SMTP_SSL):
    def __init__(self,host,ip):
        self.pinned_ip=ip
        super().__init__(host,465,timeout=15,context=ssl.create_default_context())
    def _get_socket(self,host,port,timeout):
        raw=socket.create_connection((self.pinned_ip,port),timeout)
        try:return self.context.wrap_socket(raw,server_hostname=self._host)
        except BaseException:raw.close();raise

def smtp_forward(cfg,wire,destination):
    host,addresses=mailbox.public_addresses(cfg['smtp_host'])
    sending=False;client=None
    try:
        client=PinnedSMTP(host,addresses[0]);client.login(cfg['username'],secret(cfg));sending=True
        client.sendmail(cfg['reply_address'],[destination],wire)
        return 'accepted'
    except (smtplib.SMTPRecipientsRefused,smtplib.SMTPSenderRefused,smtplib.SMTPDataError):return 'failed'
    except Exception:return 'uncertain' if sending else 'failed'
    finally:
        if client:
            try:client.quit()
            except Exception:pass

def forward(db,cfg,cid,ident,route,incoming,raw):
    with db.transaction():
        state=db.single("select data->>'forward_status' from automation_replies where cid=%s and id=%s for update",cid,ident)
        if state in ('accepted','uncertain','sending','ignored_automatic','handled_opt_out'):return state
        if incoming['automated']:
            db.execute('update automation_replies set data=data||%s where cid=%s and id=%s',{'forward_status':'ignored_automatic'},cid,ident)
            return 'ignored_automatic'
        db.execute('update automation_replies set data=data||%s where cid=%s and id=%s',{'forward_status':'sending','forward_started_at':stamp()},cid,ident)
    try:
        original=BytesParser(policy=policy.default).parsebytes(raw)
        msg=EmailMessage(policy=policy.SMTP)
        name=parseaddr(route['data']['fromaddr'])[0] or 'EDCOM'
        msg['From']=formataddr((name+' via EDCOM Replies',cfg['reply_address']))
        msg['To']=route['data']['forward_to'];msg['Reply-To']=incoming['from']
        subject=str(original.get('Subject') or 'Reply')[:800]
        msg['Subject']=subject if subject.lower().startswith('re:') else 'Re: '+subject
        msg['Date']=formatdate(usegmt=True)
        if original.get('Message-ID'):msg['In-Reply-To']=str(original['Message-ID'])
        msg['Message-ID']='<edcom-reply-'+ident+'@'+cfg['reply_address'].split('@')[1]+'>'
        msg['Auto-Submitted']='auto-generated';msg['X-EDCOM-Reply-Forward']=ident
        body=original.get_body(preferencelist=('plain',))
        text=body.get_content() if body else 'The original reply is attached, including its formatting and attachments.'
        note = 'Please review this reply request.\n' if incoming.get('reply_intent') == 'review' else ''
        msg.set_content(note+'Reply from: '+incoming['from']+'\nOriginal email: '+route['data'].get('email_name','')+'\n\n'+str(text))
        # Attach the exact original message rather than rewriting its MIME parts.
        msg.add_attachment(original)
        outcome=smtp_forward(cfg,msg.as_bytes(),route['data']['forward_to'])
    except Exception:outcome='failed'
    db.execute('update automation_replies set data=data||%s where cid=%s and id=%s',{'forward_status':outcome,'forward_checked_at':stamp()},cid,ident)
    return outcome

def ingest_headers(db,cfg,headers,uid,validity,load_raw):
    from . import replies
    msg=BytesParser(policy=policy.default).parsebytes(headers,headersonly=True)
    addresses=getaddresses([str(value) for name in ('To','Cc','Delivered-To','X-Original-To','Envelope-To') for value in msg.get_all(name,[])])
    local,domain=cfg['reply_address'].split('@');tokens=[]
    for _,address in addresses:
        match=re.fullmatch(re.escape(local)+r'\+edcom-([0-9a-f]{24})@'+re.escape(domain),address.lower())
        if match:tokens.append(match[1])
    if not tokens:return 0
    rows=list(db.execute('select id,cid,connection_id,automation_id,email_id,enrolment_id,contact_id,step_run_id,data from automation_reply_routes where id=any(%s) and data->>\'mailbox_id\'=%s',sorted(set(tokens)),cfg['id']))
    recorded=0;raw=None;oldcid=db.get_cid()
    try:
        for row in rows:
            route=dict(zip(('id','cid','connection_id','automation_id','email_id','enrolment_id','contact_id','step_run_id','data'),row));cid=route['cid'];db.set_cid(cid)
            settings=current(db,cid)
            if not settings or settings[0]!=route['connection_id'] or settings[1].get('mode')!='central_imap':continue
            if route['data'].get('reply_address')!=cfg['reply_address']:continue
            doc={'From':str(msg.get('From') or ''),'MessageID':str(msg.get('Message-ID') or 'imap-headers:'+hashlib.sha256(headers).hexdigest()),'Subject':str(msg.get('Subject') or 'Reply'),
                'Headers':[{'Name':name,'Value':str(value)} for name,value in msg.items()]}
            try:incoming=replies.parse_incoming(doc,route)
            except falcon.HTTPBadRequest:continue
            actual=db.single(f'select email from contacts."contacts_{cid}" where contact_id=%s',route['contact_id'])
            incoming['qualifying']=bool(incoming['qualifying'] and settings[1].get('enabled') and actual and actual.lower()==route['data']['contact_email'])
            incoming={key:incoming[key] for key in ('message_id','from','qualifying','automated')}
            if incoming['qualifying']:
                from .reply_intent import classify
                if raw is None: raw=load_raw()
                incoming.update(classify(raw))
                if incoming.get('opt_out_request'): incoming['qualifying']=False
            ident=hashlib.sha256((cid+':'+route['id']+':'+incoming['message_id']).encode()).hexdigest()
            incoming.update(actions_status='pending',forward_status='pending',imap_uid=uid,imap_uid_validity=validity)
            db.execute('insert into automation_replies(id,cid,route_id,message_id,data) values(%s,%s,%s,%s,%s) on conflict(id) do nothing',ident,cid,route['id'],incoming['message_id'],incoming)
            saved=db.single('select data from automation_replies where cid=%s and id=%s',cid,ident)
            replies.apply_reply(db,cid,ident,route,saved)
            saved=db.single('select data from automation_replies where cid=%s and id=%s',cid,ident)
            if saved.get('forward_status') not in ('accepted','uncertain','sending','ignored_automatic','handled_opt_out'):
                if not saved['automated'] and raw is None:raw=load_raw()
                status=forward(db,cfg,cid,ident,route,saved,raw or b'')
                if status=='failed':raise mailbox.MailboxError('reply_forward_failed')
            recorded+=1
    finally:db.set_cid(oldcid)
    return recorded

def delete_message(client,uid):
    # UID EXPUNGE never removes another message merely flagged by someone else.
    if 'UIDPLUS' not in client.capabilities and b'UIDPLUS' not in client.capabilities:raise mailbox.MailboxError('reply_selective_delete_unavailable')
    status,_=client.uid('STORE',str(uid),'+FLAGS.SILENT','(\\Deleted)')
    if status!='OK':raise mailbox.MailboxError('reply_delete_failed')
    status,_=client.uid('EXPUNGE',str(uid))
    if status!='OK':raise mailbox.MailboxError('reply_expunge_failed')

def collect(db):
    cfg=configuration()
    if not available(db,cfg):return {'status':'unavailable'}
    row=current(db,CENTRAL);config=row[1];cursor=config.get('last_uid',0)
    state={'status':'connected','checked_at':stamp(),'matched':0,'checked':0,'deleted':0}
    started=time.monotonic()
    try:
        with mailbox.connect(cfg['imap_host'],cfg['username'],secret(cfg),readonly=False) as client:
            if 'UIDPLUS' not in client.capabilities and b'UIDPLUS' not in client.capabilities:raise mailbox.MailboxError('reply_selective_delete_unavailable')
            validity=mailbox.uid_validity(client)
            if validity!=config.get('uid_validity'):cursor=0
            blocked=False
            for uid in mailbox.pending_uids(client,cursor,limit=50):
                if time.monotonic()-started>25:break
                try:
                    headers=fetch_headers(client,uid)
                    state['matched']+=ingest_headers(db,cfg,headers,uid,validity,lambda:mailbox.fetch_message(client,uid))
                    state['checked']+=1
                    # Uncertain forwards are unfinished and stay in the inbox
                    # for operator reconciliation. Never silently discard them.
                    held=db.single("select 1 from automation_replies p join automation_reply_routes r on r.cid=p.cid and r.id=p.route_id where r.data->>'mailbox_id'=%s and p.data->>'imap_uid_validity'=%s and (p.data->>'imap_uid')::bigint=%s and p.data->>'forward_status' in ('uncertain','sending','failed') limit 1",cfg['id'],validity,uid)
                    if not held:delete_message(client,uid);state['deleted']+=1
                    if not blocked:
                        cursor=uid
                        db.execute('update automation_reply_settings set data=data||%s where cid=%s and connection_id=%s',{'last_uid':cursor,'uid_validity':validity},CENTRAL,cfg['id'])
                except mailbox.MailboxError as error:
                    state.update(status='error',error_code=str(error));blocked=True
                    # Continue purging later junk in this batch while retaining
                    # the failed message and a cursor that will retry it.
    except mailbox.MailboxError as error:state.update(status='error',error_code=str(error))
    except Exception:state.update(status='error',error_code='reply_collection_failed')
    db.execute('update automation_reply_settings set data=data||%s where cid=%s and connection_id=%s',{'state':state},CENTRAL,cfg['id'])
    return state

def tick():
    with open_db() as db:
        if not db.single('select pg_try_advisory_lock(%s)',LOCK):return
        try:collect(db)
        finally:db.execute('select pg_advisory_unlock(%s)',LOCK)
