"""Funnel-specific cancellation and fresh run identities, independent of consent.

Native admission commits before SMTP and is the irreversible handoff boundary.
Unscoped historical callbacks cannot advance a newly enrolled generation.
"""
from contextlib import nullcontext,contextmanager
from contextvars import ContextVar
import shortuuid
from .shared.db import open_db


suppress_unscoped_callback=ContextVar('funnel_dispatch_callback',default=False)

def transaction(db):
    return db.transaction() if db.conn.autocommit else nullcontext()


def lock(db,cid,email):
    from .shared.contacts import lock_exit_rule_changes
    from .delivery_admission import recipient_lock
    lock_exit_rule_changes(db,cid)
    recipient_lock(db,cid,email)


def participation(db,cid,fid,email):
    return db.row('select run_id,contact_id,state,legacy from funnel_participations where cid=%s and funnel_id=%s and email=%s',cid,fid,email)


def eligible(db,cid,funnel,email):
    row=db.row(f'select contact_id,props from contacts."contacts_{cid}" where email=%s',email)
    if not row:return None
    if any(str((row[1].get(p) or [''])[0]).lower() in ('true','t','yes','1') for p in ('Unsubscribed','Bounced','Complained')):return None
    if funnel.get('type')=='tags':
        from .shared.utils import fix_tag
        tags=[fix_tag(t) for t in funnel.get('tags',[]) if fix_tag(t)]
        if not tags or not db.single(f'''select 1 from contacts."contact_values_{cid}"
            where contact_id=%s and type='tag' and value=any(%s) limit 1''',row[0],tags):return None
    return row[0]


def cancel(db,cid,fid,email,contact_id=None):
    """Tombstone also protects old native batches after deletion/re-import."""
    lock(db,cid,email)
    old=participation(db,cid,fid,email)
    if old and old[2]=='completed':
        # Normal completion removes its entry tag after committing completion.
        return
    db.execute('''insert into funnel_participations(cid,funnel_id,email,run_id,contact_id,state)
        values(%s,%s,%s,%s,%s,'cancelled') on conflict(cid,funnel_id,email)
        do update set state='cancelled',updated_at=now()''',cid,fid,email,shortuuid.uuid(),contact_id)
    db.execute('''update funnelqueue q set cancelled=true,sent=true from messages m
        where q.cid=%s and q.email=%s and q.messageid=m.id and m.cid=q.cid and m.data->>'funnel'=%s''',cid,email,fid)


def tag_removed(db,cid,email,tag,contact_id):
    from .shared.utils import fix_tag
    funnels=list(db.execute("select id,data from funnels where cid=%s and data->>'type'='tags'",cid))
    for fid,f in funnels:
        if tag in [fix_tag(x) for x in f.get('tags',[])]:cancel(db,cid,fid,email,contact_id)


def deleted(db,cid,emails):
    for email in sorted(set(emails)):
        ids=[x[0] for x in db.execute('''select distinct m.data->>'funnel' from funnelqueue q
            join messages m on m.id=q.messageid and m.cid=q.cid where q.cid=%s and q.email=%s
            union select funnel_id from funnel_participations where cid=%s and email=%s''',cid,email,cid,email)]
        for fid in ids:
            # Deletion invalidates completed generations too; a new profile must
            # never inherit the old recipient identity.
            lock(db,cid,email)
            db.execute("update funnel_participations set state='cancelled',updated_at=now() where cid=%s and funnel_id=%s and email=%s",cid,fid,email)
            cancel(db,cid,fid,email)


def enqueue(db,cid,email,funnel,index,counts,*,fresh_entry=False):
    from .shared.utils import funnel_next_time,get_contact_id
    with transaction(db):
        lock(db,cid,email)
        contact_id=eligible(db,cid,funnel,email)
        if contact_id is None:return
        fid=funnel['id'];current=participation(db,cid,fid,email)
        if index==0:
            if not current or current[2]!='active' or current[1]!=contact_id:
                # An explicit repeat while a legacy delay is already pending
                # adopts that run rather than creating a second first email.
                legacy=not fresh_entry and not current and bool(db.single('''select 1 from funnelqueue q join messages m on m.id=q.messageid and m.cid=q.cid
                    where q.cid=%s and q.email=%s and m.data->>'funnel'=%s and not q.sent and not q.cancelled limit 1''',cid,email,fid))
                if fresh_entry and not current:
                    db.execute("""update funnelqueue q set cancelled=true,sent=true from messages m
                        where q.cid=%s and q.email=%s and q.messageid=m.id and m.cid=q.cid and m.data->>'funnel'=%s""",cid,email,fid)
                run_id=shortuuid.uuid()
                db.execute('''insert into funnel_participations(cid,funnel_id,email,run_id,contact_id,state,legacy)
                    values(%s,%s,%s,%s,%s,'active',%s) on conflict(cid,funnel_id,email)
                    do update set run_id=excluded.run_id,contact_id=excluded.contact_id,state='active',legacy=excluded.legacy,updated_at=now()''',cid,fid,email,run_id,contact_id,legacy)
                current=(run_id,contact_id,'active',legacy)
                if legacy:
                    db.execute("""update funnelqueue q set run_id=%s from messages m where q.cid=%s and q.email=%s
                        and q.messageid=m.id and m.cid=q.cid and m.data->>'funnel'=%s and not q.cancelled""",run_id,cid,email,fid)
                    db.execute("""update funnel_dispatches d set run_id=%s from funnelqueue q
                        where d.queue_id=q.id and q.cid=%s and q.email=%s and q.run_id=%s""",run_id,cid,email,run_id)

        elif current and (current[2]!='active' or current[1]!=contact_id):return
        run_id=current[0] if current else None
        mid=funnel['messages'][index]['id']
        if db.single('''select 1 from funnelqueue where cid=%s and email=%s and messageid=%s
            and run_id is not distinct from %s and not cancelled limit 1''',cid,email,mid,run_id):return
        db.execute('''insert into funnelqueue(email,rawhash,messageid,domain,ts,cid,run_id)
            values(%s,%s,%s,%s,%s,%s,%s)''',email,get_contact_id(db,cid,email),mid,email.rsplit('@',1)[1],funnel_next_time(funnel['messages'][index]),cid,run_id)
        if counts is not None:counts[fid]=counts.get(fid,0)+1


def callback_allowed(db,cid,fid,email,run_id=None,engagement=False,message_id=None):
    f=db.single('select data from funnels where id=%s and cid=%s',fid,cid)
    if not f:return False
    contact_id=eligible(db,cid,f,email)
    if contact_id is None:return False
    current=participation(db,cid,fid,email)
    if not current:return run_id is None  # Pre-migration ongoing funnel.
    if current[1]!=contact_id:return False
    if run_id is not None:return current[0]==run_id and current[2] in ('active','completed')
    if current[2]!='active':return False
    if current[3]:return True  # Explicit adoption of an existing legacy run.
    if engagement:
        return bool(db.single('''select 1 from funnel_dispatches where cid=%s and email=%s
            and run_id=%s and message_id=%s and processed limit 1''',cid,email,current[0],message_id))
    return False


def register_batch(cid,message_id,emails,queue_ids=None):
    """Commit recipient/run binding before the native sender can call admission.

    Uses a separate connection because legacy batch preparation owns a long
    transaction. Never expose an uncommitted dispatch to the sender.
    """
    batch=shortuuid.uuid();accepted=[]
    with open_db() as db:
        with db.transaction():
            f=db.row("select f.id,f.data,m.data from messages m join funnels f on f.id=m.data->>'funnel' and f.cid=m.cid where m.id=%s and m.cid=%s",message_id,cid)
            if not f:return batch,accepted
            fid,funnel,message=f
            from .shared.utils import fix_tag
            for tag in sorted({fix_tag(t) for field in ('openaddtags','clickaddtags','sendaddtags') for t in message.get(field,[]) if fix_tag(t)}):
                db.execute("insert into alltags(cid,tag,added,count) values(%s,%s,now(),0) on conflict(cid,tag) do nothing",cid,tag)
            for email in sorted(set(emails)):
                lock(db,cid,email);contact_id=eligible(db,cid,funnel,email);current=participation(db,cid,fid,email)
                if contact_id is None or (current and (current[2]!='active' or current[1]!=contact_id)):continue
                wanted=queue_ids.get(email) if queue_ids is not None else None
                if queue_ids is not None and wanted is None:continue
                row=db.row('''select q.id,q.run_id from funnelqueue q where q.cid=%s and q.messageid=%s and q.email=%s
                    and not q.sent and not q.cancelled and not exists(select 1 from funnel_dispatches d where d.queue_id=q.id)
                    and q.run_id is not distinct from %s and (%s::bigint is null or q.id=%s) order by q.id limit 1''',cid,message_id,email,current[0] if current else None,wanted,wanted)
                if not row:continue
                db.execute('''insert into funnel_dispatches(batch_id,email,cid,message_id,funnel_id,queue_id,run_id)
                    values(%s,%s,%s,%s,%s,%s,%s)''',batch,email,cid,message_id,fid,row[0],row[1]);accepted.append(email)
    return batch,accepted


def dispatch_block(db,cid,message_id,email,batch_id):
    bound=db.single('select 1 from funnel_dispatches where cid=%s and message_id=%s and email=%s and batch_id=%s',cid,message_id,email,batch_id)
    if not bound and (db.single('select 1 from automation_step_runs where cid=%s and id=%s',cid,message_id)
            or db.single('select 1 from campaigns where cid=%s and id=%s',cid,message_id)):
        return None  # Retain canonical non-funnel identity for unbound work.
    f=db.row("select f.id,f.data from messages m join funnels f on f.id=m.data->>'funnel' and f.cid=m.cid where m.id=%s and m.cid=%s",message_id,cid)
    if not f:return None  # Non-funnel mail, including fixed-address notifications.
    fid,funnel=f;contact_id=eligible(db,cid,funnel,email)
    if contact_id is None:return 'funnel_cancelled'
    current=participation(db,cid,fid,email)
    row=db.row('''select d.run_id,q.cancelled from funnel_dispatches d join funnelqueue q on q.id=d.queue_id
        where d.cid=%s and d.message_id=%s and d.email=%s and d.batch_id=%s''',cid,message_id,email,batch_id)
    if row:
        if row[1] or (current and (current[2]!='active' or current[1]!=contact_id or current[0]!=row[0])):return 'funnel_cancelled'
        return None
    # Legacy batches remain valid only while their original participation has
    # never been cancelled/replaced. Unknown old jobs cannot attach to a new run.
    return 'funnel_cancelled' if current and (current[2]!='active' or not current[3] or current[1]!=contact_id) else None



def complete_run(db,cid,fid,email,run_id=None):
    """Record a real final-step receipt before its normal entry-tag removal."""
    current=participation(db,cid,fid,email)
    if current:
        if current[2]=='active' and (current[0]==run_id or (run_id is None and current[3])):
            db.execute("update funnel_participations set state='completed',updated_at=now() where cid=%s and funnel_id=%s and email=%s and run_id=%s",cid,fid,email,current[0])
        return current[0]
    contact_id=db.single(f'select contact_id from contacts."contacts_{cid}" where email=%s',email)
    identity=shortuuid.uuid()
    db.execute("insert into funnel_participations(cid,funnel_id,email,run_id,contact_id,state,legacy) values(%s,%s,%s,%s,%s,'completed',true)",cid,fid,email,identity,contact_id)
    return identity


def delivered(db,cid,message_id,email,batch_id):
    from .shared import contacts
    from .shared.utils import funnel_published
    with transaction(db):
        lock(db,cid,email)
        row=db.row('''select funnel_id,run_id,processed from funnel_dispatches
            where cid=%s and message_id=%s and email=%s and batch_id=%s for update''',cid,message_id,email,batch_id)
        if not row or row[2]:return
        db.execute('update funnel_dispatches set processed=true where batch_id=%s and email=%s',batch_id,email)
        if dispatch_block(db,cid,message_id,email,batch_id):return
        fid,run_id,_=row
        f=db.single('select data from funnels where id=%s and cid=%s',fid,cid)
        funnel_published(f)
        if f['messages'] and f['messages'][-1]['id']==message_id:
            run_id=complete_run(db,cid,fid,email,run_id)
        contacts.add_send(db,message_id,[email],funnel_run_id=run_id,scoped_funnel=True)


@contextmanager
def handoff(cid,message_id,batch_id,rows,*,native):
    if native:
        yield None,rows
        return
    with open_db() as db:
        with db.transaction():
            accepted=[]
            for row in sorted(rows,key=lambda r:r['Email']):
                lock(db,cid,row['Email'])
                if not dispatch_block(db,cid,message_id,row['Email'],batch_id):accepted.append(row)
            token=suppress_unscoped_callback.set(True)
            try:yield db,accepted
            finally:suppress_unscoped_callback.reset(token)
