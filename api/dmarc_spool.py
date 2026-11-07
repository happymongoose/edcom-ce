"""Durable receive-only DMARC spool. Routing uses SMTP envelope recipients only.

This module is stdlib-only so Postfix and the application collector share the
same bounded persistence contract. Raw mail never enters public file buckets.
"""
from contextlib import contextmanager
import fcntl,json,os,re,sqlite3,stat,time
from pathlib import Path

MAX_MESSAGE=12*1024*1024
MAX_BYTES=256*1024*1024
MAX_MESSAGES=1000
ALIAS_BYTES=48*1024*1024
ALIAS_MESSAGES=100
RECIPIENT=re.compile(r'r-[0-9a-f]{48}@[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?')
class SpoolError(ValueError):pass
class UnknownRecipient(SpoolError):pass
class SpoolFull(SpoolError):pass

@contextmanager
def exclusive(path):
    # Docker Desktop bind mounts and mixed SQLite runtimes must not rely on
    # WAL shared-memory coordination. Serialize the whole operation explicitly
    # and use the rollback journal. A timeout causes SMTP temporary failure.
    lock=Path(str(path)+'.lock')
    flags=os.O_RDWR|getattr(os,'O_NOFOLLOW',0)
    try:
        fd=os.open(lock,flags|os.O_CREAT|os.O_EXCL,0o660)
        os.fchmod(fd,0o660)
    except FileExistsError:fd=os.open(lock,flags)
    try:
        deadline=time.monotonic()+5
        while True:
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);break
            except BlockingIOError:
                if time.monotonic()>=deadline:raise SpoolError('spool_busy')
                time.sleep(.01)
        yield
    finally:
        fcntl.flock(fd,fcntl.LOCK_UN)
        os.close(fd)

@contextmanager
def database(path):
    path=Path(path)
    if not path.is_absolute() or path.is_symlink():raise SpoolError('spool_path')
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    if path.exists() and not path.is_file():raise SpoolError('spool_path')
    with exclusive(path):
        # SQLite creates new databases with mode 0644 before umask. Precreate
        # privately with explicit shared-group permissions, and keep journal
        # creation group-accessible until the connection closes.
        flags=getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_CLOEXEC',0)
        try:fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_EXCL|flags,0o660)
        except FileExistsError:fd=os.open(path,os.O_RDONLY|flags)
        try:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:raise SpoolError('spool_path')
            if stat.S_IMODE(info.st_mode)!=0o660:
                if info.st_uid!=os.geteuid():raise SpoolError('spool_permissions')
                os.fchmod(fd,0o660)
        finally:os.close(fd)
        old=os.umask(0o007);db=None
        try:
            db=sqlite3.connect(path,timeout=5,isolation_level=None)
            db.execute('pragma foreign_keys=on')
            db.execute('pragma synchronous=FULL')
            db.execute('pragma journal_mode=DELETE')
            db.execute('pragma busy_timeout=5000')
            db.execute('pragma max_page_count=98304')
            db.execute('create table if not exists recipients(address text primary key, enabled integer not null)')
            db.execute("""create table if not exists messages(
                id integer primary key autoincrement, recipient text not null,
                raw blob not null, created real not null, status text not null default 'pending',
                reason text)""")
            db.execute('create index if not exists messages_status on messages(status,id)')
            yield db
        finally:
            if db is not None:db.close()
            os.umask(old)

def valid_recipient(address):
    return isinstance(address,str) and len(address)<=320 and bool(RECIPIENT.fullmatch(address))

def synchronize(path,addresses):
    addresses=list(addresses)
    if len(addresses)>10000 or len(set(addresses))!=len(addresses) or any(not valid_recipient(a) for a in addresses):
        raise SpoolError('recipient_map')
    with database(path) as db:
        db.execute('begin immediate')
        try:
            db.execute('update recipients set enabled=0')
            db.executemany('insert into recipients values(?,1) on conflict(address) do update set enabled=1',[(a,) for a in addresses])
            db.execute("update messages set status='quarantine',reason='revoked' where status='pending' and not exists(select 1 from recipients where address=messages.recipient and enabled=1)")
            db.execute('commit')
        except Exception:db.execute('rollback');raise

def known(path,address):
    if not valid_recipient(address):return False
    with database(path) as db:
        return bool(db.execute('select 1 from recipients where address=? and enabled=1',(address,)).fetchone())

def accept(path,address,raw):
    if not valid_recipient(address):raise UnknownRecipient('unknown_recipient')
    if not isinstance(raw,bytes) or not raw or len(raw)>MAX_MESSAGE:raise SpoolError('message_size')
    with database(path) as db:
        db.execute('begin immediate')
        try:
            if not db.execute('select 1 from recipients where address=? and enabled=1',(address,)).fetchone():
                raise UnknownRecipient('unknown_recipient')
            count,size=db.execute('select count(*),coalesce(sum(length(raw)),0) from messages').fetchone()
            own_count,own_size=db.execute('select count(*),coalesce(sum(length(raw)),0) from messages where recipient=?',(address,)).fetchone()
            if count>=MAX_MESSAGES or size+len(raw)>MAX_BYTES or own_count>=ALIAS_MESSAGES or own_size+len(raw)>ALIAS_BYTES:
                raise SpoolFull('quota')
            result=db.execute('insert into messages(recipient,raw,created) values(?,?,?)',(address,raw,time.time()))
            ident=result.lastrowid
            db.execute('commit')
            return ident
        except Exception:db.execute('rollback');raise

def pending(path,limit=50,addresses=None):
    if type(limit) is not int or not 1<=limit<=50:raise SpoolError('batch')
    if addresses is not None:
        addresses=list(addresses)
        if len(addresses)>240 or any(not valid_recipient(a) for a in addresses):raise SpoolError('recipient_map')
        if not addresses:return []
    clause='' if addresses is None else ' and recipient in ('+','.join('?' for _ in addresses)+')'
    parameters=([] if addresses is None else addresses)+[limit]
    with database(path) as db:
        # Round-robin aliases: one noisy customer cannot monopolise each batch.
        return list(db.execute("""select id,recipient,raw from (
            select id,recipient,raw,row_number() over(partition by recipient order by id) as position
            from messages where status='pending'"""+clause+") order by position,id limit ?",parameters))

def pending_counts(path,addresses):
    addresses=list(addresses)
    if len(addresses)>240 or any(not valid_recipient(a) for a in addresses):raise SpoolError('recipient_map')
    if not addresses:return {}
    with database(path) as db:
        return dict(db.execute("select recipient,count(*) from messages where status='pending' and recipient in ("+','.join('?' for _ in addresses)+') group by recipient',addresses))

def acknowledge(path,ident):
    with database(path) as db:
        db.execute("delete from messages where id=? and status='pending'",(ident,))

def quarantine(path,ident,reason):
    if reason not in ('unrecognised','outside_scope','revoked','conflict','quota_exceeded'):
        raise SpoolError('reason')
    with database(path) as db:
        db.execute("update messages set status='quarantine',reason=? where id=? and status='pending'",(reason,ident))

def metrics(path):
    with database(path) as db:
        return {status:{'messages':count,'bytes':size,'oldest_at':oldest} for status,count,size,oldest in db.execute(
            'select status,count(*),sum(length(raw)),min(created) from messages group by status')}

def cleanup(path,at=None):
    # Only processed/quarantined managed-service junk expires. Pending mail is
    # never silently removed. Quotas include quarantined raw mail.
    cutoff=(at if at is not None else time.time())-7*86400
    with database(path) as db:
        count=db.execute("delete from messages where status='quarantine' and created<?",(cutoff,)).rowcount
        db.execute('pragma incremental_vacuum')
        return count
