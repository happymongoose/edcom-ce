"""Fresh eligibility at native dispatch admission, not audience preparation.

An admission commits before network handoff and is the explicit irreversible
dispatch boundary. Unresolved admissions cannot expire into an automatic resend.
"""
from contextlib import nullcontext
import hashlib
import hmac
import re
import falcon
from .shared.db import open_db
from .shared.utils import get_txn


def recipient_lock(db,cid,email):
    key=int.from_bytes(hashlib.sha256(
        ('delivery:'+cid+':'+email.strip().lower()).encode()).digest()[:8],'big',signed=True)
    db.single('select pg_advisory_xact_lock(%s)',key)


def owner(db,send_id):
    for table in ('automation_step_runs','campaigns','messages'):
        cid=db.single('select cid from '+table+' where id=%s',send_id)
        if cid is not None:
            return cid
    if len(send_id)>30:
        cid,_,_=get_txn(db,send_id)
        return cid
    return None


def blocked(db,cid,email,*,marketing=True):
    profiles=[row[0] for row in db.execute(
        f'select props from contacts."contacts_{cid}" where lower(email)=%s',email)]
    retained=db.row('select unsubscribed,complained,bounced from unsublogs where cid=%s and email=%s',cid,email)
    for index,(prop,reason) in enumerate((('Unsubscribed','unsubscribed'),
                                         ('Complained','complained'),('Bounced','bounced'))):
        profile_block=any(
            values and str(values[0]).lower() in ('true','t','yes','1')
            for values in ((props.get(prop) or []) for props in profiles))
        if profile_block or (retained and retained[index]):
            return reason
    domain=email.rsplit('@',1)[-1]
    if db.single('select true from exclusions where cid=%s and item in (%s,%s)',cid,email,domain):
        return 'excluded'
    if marketing:
        from .delivery_policy_blocks import blocked as policy_blocked
        if policy_blocked(db,cid,email):
            return 'recipient_server_policy'
    return None


def authenticate(db,sink_id,doc):
    sink=db.sinks.get(sink_id)
    if not sink:
        raise falcon.HTTPForbidden()
    key=doc.get('accesskey')
    if not isinstance(key,str) or not hmac.compare_digest(str(sink.get('accesskey','')),key):
        raise falcon.HTTPUnauthorized()
    return sink


def validate(doc,finish=False):
    allowed={'accesskey','attempt_id','outcome'} if finish else {
        'accesskey','attempt_id','send_id','delivery_id','recipient','test_owner','token_version'}
    if not isinstance(doc,dict) or set(doc)-allowed:
        raise falcon.HTTPBadRequest(title='Invalid delivery admission')
    if not isinstance(doc.get('attempt_id'),str) or not re.fullmatch(r'[a-f0-9]{32}',doc['attempt_id']):
        raise falcon.HTTPBadRequest(title='Invalid attempt identity')
    if finish:
        if doc.get('outcome') not in ('sent','rejected','unknown'):
            raise falcon.HTTPBadRequest(title='Invalid delivery outcome')
    else:
        for name in ('send_id','delivery_id'):
            if not isinstance(doc.get(name),str) or not 1<=len(doc[name])<=256:
                raise falcon.HTTPBadRequest(title='Invalid delivery identity')
        email=doc.get('recipient')
        if not isinstance(email,str) or len(email)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+',email):
            raise falcon.HTTPBadRequest(title='Invalid delivery recipient')
        if 'token_version' in doc and (type(doc['token_version']) is not int or doc['token_version'] not in (0,1)):
            raise falcon.HTTPBadRequest(title='Invalid native token contract')
        if 'test_owner' in doc and not isinstance(doc['test_owner'],str):
            raise falcon.HTTPBadRequest(title='Invalid test owner')


class Admission:
    def on_post(self,req,resp,sink_id):
        doc=req.context.get('doc')
        validate(doc)
        with open_db() as db:
            sink=authenticate(db,sink_id,doc)
            if not db.single("select to_regclass('delivery_admissions')"):
                raise falcon.HTTPServiceUnavailable(title='Delivery admission migration required')
            email=doc['recipient'].strip().lower()
            bound=db.single('select cid from funnel_dispatches where batch_id=%s and email=%s and message_id=%s',doc['delivery_id'],email,doc['send_id']) if doc['send_id']!='test' else None
            cid=doc.get('test_owner') if doc['send_id']=='test' else bound or owner(db,doc['send_id'])
            parent=db.single('select cid from companies where id=%s',cid) if cid else None
            if not cid or sink['cid'] not in (cid,parent):
                raise falcon.HTTPForbidden(title='Delivery owner mismatch')
            email=doc['recipient'].strip().lower()
            with db.transaction():
                from .shared.contacts import lock_exit_rule_changes
                recipient_lock(db,cid,email)
                lock_exit_rule_changes(db,cid)
                existing=db.row("""select cid,send_id,delivery_id,email,status
                    from delivery_admissions where sink_id=%s and attempt_id=%s for update""",
                    sink_id,doc['attempt_id'])
                if existing and existing[:4]!=(cid,doc['send_id'],doc['delivery_id'],email):
                    raise falcon.HTTPConflict(title='Attempt identity conflicts with stored delivery')
                from .funnel_participation import dispatch_block
                from .delivery_policy_blocks import marketing_send
                reason=blocked(db,cid,email,marketing=marketing_send(db,doc['send_id'])) or dispatch_block(db,cid,doc['send_id'],email,doc['delivery_id'])
                if existing:
                    result={'allowed':False,'reason':'already_sent' if existing[4]=='sent' else 'prior_outcome_unknown'}
                elif reason:
                    db.execute("""insert into delivery_admissions
                        (sink_id,attempt_id,cid,send_id,delivery_id,email,status,reason)
                        values(%s,%s,%s,%s,%s,%s,'blocked',%s)""",
                        sink_id,doc['attempt_id'],cid,doc['send_id'],doc['delivery_id'],email,reason)
                    result={'allowed':False,'reason':reason}
                else:
                    prior=db.row("""select attempt_id,status from delivery_admissions
                        where sink_id=%s and send_id=%s and delivery_id=%s and email=%s
                        and status in ('admitted','sent','unknown')""",
                        sink_id,doc['send_id'],doc['delivery_id'],email)
                    if prior:
                        # Even a repeated request with the same attempt must not
                        # receive a second reusable permission to send.
                        result={'allowed':False,'reason':'already_sent' if prior[1]=='sent' else 'prior_outcome_unknown'}
                    else:
                        existing=db.row("""select cid,send_id,delivery_id,email,status
                            from delivery_admissions where sink_id=%s and attempt_id=%s""",sink_id,doc['attempt_id'])
                        if existing:
                            raise falcon.HTTPConflict(title='Attempt identity already used')
                        token_version=doc.get('token_version',0)
                        legacy_allowed=True
                        if token_version==1:
                            # Snapshot compatibility before the first signed handoff
                            # for this send/recipient; later new send logs must not
                            # turn an unsigned forged downgrade into an old link.
                            prior_contract=db.single("""select legacy_link_allowed from delivery_admissions
                                where sink_id=%s and send_id=%s and email=%s and token_version=1
                                order by created_at limit 1""",sink_id,doc['send_id'],email)
                            if prior_contract is not None:legacy_allowed=prior_contract
                            else:
                                legacy_allowed=bool(db.single(f"""select true from contacts."contact_send_logs_{cid}" s
                                    join contacts."contacts_{cid}" c on c.contact_id=s.contact_id
                                    where s.campid=%s and lower(c.email)=%s limit 1""",doc['send_id'],email))
                        db.execute("""insert into delivery_admissions
                            (sink_id,attempt_id,cid,send_id,delivery_id,email,status,token_version,legacy_link_allowed)
                            values(%s,%s,%s,%s,%s,%s,'admitted',%s,%s)""",
                            sink_id,doc['attempt_id'],cid,doc['send_id'],doc['delivery_id'],email,token_version,legacy_allowed)
                        result={'allowed':True,'attempt_id':doc['attempt_id'],'valid_for_ms':2000}
        resp.set_header('Cache-Control','no-store')
        req.context['result']=result


def finish(db,sink_id,attempt_id,outcome):
    with db.transaction() if db.conn.autocommit else nullcontext():
        identity=db.row('select cid,send_id,delivery_id,email from delivery_admissions where sink_id=%s and attempt_id=%s',sink_id,attempt_id)
        if not identity:raise falcon.HTTPNotFound(title='Admission not found')
        from .funnel_participation import lock,delivered
        lock(db,identity[0],identity[3])
        row=db.row("select status from delivery_admissions where sink_id=%s and attempt_id=%s for update",sink_id,attempt_id)
        if row[0] not in ('admitted',outcome):
            raise falcon.HTTPConflict(title='Conflicting admission outcome')
        db.execute("update delivery_admissions set status=%s,updated_at=now() where sink_id=%s and attempt_id=%s",outcome,sink_id,attempt_id)
        if outcome=='sent' and row[0]!='sent':delivered(db,identity[0],identity[1],identity[3],identity[2])


class FinishAdmission:
    def on_post(self,req,resp,sink_id):
        doc=req.context.get('doc')
        validate(doc,finish=True)
        with open_db() as db:
            authenticate(db,sink_id,doc)
            finish(db,sink_id,doc['attempt_id'],doc['outcome'])
        req.context['result']={'attempt_id':doc['attempt_id'],'recorded':True,'outcome':doc['outcome']}
