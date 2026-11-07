from concurrent.futures import ThreadPoolExecutor
import sqlite3,time
from unittest.mock import patch
import pytest
from api import dmarc_spool as s

A='r-'+'a'*48+'@reports.example.test'
B='r-'+'b'*48+'@reports.example.test'

def prepared(tmp_path):
    path=tmp_path/'spool.sqlite';s.synchronize(path,[A,B]);return path

def test_envelope_routing_ignores_forged_headers_and_is_durable(tmp_path):
    path=prepared(tmp_path)
    raw=('To: '+B+'\r\nDelivered-To: '+B+'\r\n\r\nfixture').encode()
    ident=s.accept(path,A,raw)
    assert s.pending(path)==[(ident,A,raw)]
    assert s.known(path,A) and not s.known(path,'unknown@reports.example.test')
    s.synchronize(path,[B])
    assert not s.known(path,A) and not s.pending(path)
    with s.database(path) as db:
        assert db.execute('select id,recipient,raw,status,reason from messages where id=?',(ident,)).fetchone()==(ident,A,raw,'quarantine','revoked')
    with pytest.raises(s.UnknownRecipient):s.accept(path,A,raw)
    s.quarantine(path,ident,'revoked')
    assert not s.pending(path) and s.metrics(path)['quarantine']['messages']==1

@pytest.mark.parametrize('address',['../escape',A+'\n',A.upper(),'other@example.test','r-'+'a'*48+'@reports.example.test,attacker@example.test'])
def test_unallocated_and_malformed_addresses_rejected(tmp_path,address):
    path=prepared(tmp_path)
    with pytest.raises(s.UnknownRecipient):s.accept(path,address,b'fixture')
    assert not s.known(path,address)

def test_concurrent_acceptance_unique_uid_and_restart_recovery(tmp_path):
    path=prepared(tmp_path)
    with ThreadPoolExecutor(max_workers=8) as pool:
        ids=list(pool.map(lambda n:s.accept(path,A,str(n).encode()),range(40)))
    assert len(set(ids))==40
    with s.database(path) as db:assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
    messages=s.pending(path)
    for ident,recipient,raw in messages:s.acknowledge(path,ident)
    assert s.pending(path)==[]
    assert s.accept(path,A,b'after restart')>max(ids)

def test_alias_and_global_quotas_never_acknowledge_lost_mail(tmp_path):
    path=prepared(tmp_path)
    with patch.object(s,'ALIAS_MESSAGES',2):
        s.accept(path,A,b'one');s.accept(path,A,b'two')
        with pytest.raises(s.SpoolFull):s.accept(path,A,b'three')
        s.accept(path,B,b'other')
    with patch.object(s,'MAX_BYTES',10):
        with pytest.raises(s.SpoolFull):s.accept(path,B,b'overflow')
    assert len(s.pending(path))==3

def test_batches_are_fair_between_reporting_addresses(tmp_path):
    path=prepared(tmp_path)
    for _ in range(10):s.accept(path,A,b'a')
    s.accept(path,B,b'b')
    first=s.pending(path,2)
    assert {row[1] for row in first}=={A,B}
    for limit in [0,51,True]:
        with pytest.raises(s.SpoolError):s.pending(path,limit)

def test_retention_only_deletes_expired_quarantine(tmp_path):
    path=prepared(tmp_path);pending=s.accept(path,A,b'pending');old=s.accept(path,A,b'junk')
    s.quarantine(path,old,'unrecognised')
    with s.database(path) as db:db.execute('update messages set created=?',(time.time()-8*86400,))
    assert s.cleanup(path)==1
    assert s.pending(path)[0][0]==pending

def test_snapshot_backup_and_rollback_recovery(tmp_path):
    path=prepared(tmp_path);ident=s.accept(path,A,b'accepted')
    backup=tmp_path/'restore.sqlite'
    with s.database(path) as db,sqlite3.connect(backup) as dest:db.backup(dest)
    assert s.pending(backup)==[(ident,A,b'accepted')]
    with s.database(path) as db:
        db.execute('begin immediate');db.execute('delete from messages');db.execute('rollback')
    assert s.pending(path)==[(ident,A,b'accepted')]

def test_size_symlink_and_bad_map_rejections(tmp_path):
    path=prepared(tmp_path);link=tmp_path/'link';link.symlink_to(path)
    with pytest.raises(s.SpoolError):s.pending(link)
    for raw in [b'',None]:
        with pytest.raises(s.SpoolError):s.accept(path,A,raw)
    with patch.object(s,'MAX_MESSAGE',3):
        with pytest.raises(s.SpoolError):s.accept(path,A,b'four')
    with pytest.raises(s.SpoolError):s.synchronize(path,[A,A])


def test_database_and_live_journal_shared_rw_under_restrictive_umask(tmp_path):
    import os,stat
    old=os.umask(0o077)
    try:
        path=prepared(tmp_path)
        assert stat.S_IMODE(path.stat().st_mode)==0o660
        assert stat.S_IMODE((tmp_path/'spool.sqlite.lock').stat().st_mode)==0o660
        with s.database(path) as db:
            db.execute('begin immediate')
            db.execute('update recipients set enabled=0')
            journal=tmp_path/'spool.sqlite-journal'
            assert journal.exists()
            assert stat.S_IMODE(journal.stat().st_mode)==0o660
            db.execute('rollback')
        assert s.known(path,A)
    finally:os.umask(old)

def test_owner_repairs_legacy_database_mode_without_world_access(tmp_path):
    import os,stat
    path=prepared(tmp_path);path.chmod(0o640)
    assert s.known(path,A)
    assert stat.S_IMODE(path.stat().st_mode)==0o660

def test_hardlinked_database_rejected_without_changing_external_file(tmp_path):
    import os,stat
    sentinel=tmp_path/'outside.sqlite';sentinel.write_bytes(b'Owned external sentinel');sentinel.chmod(0o600)
    path=tmp_path/'spool.sqlite';os.link(sentinel,path)
    with pytest.raises(s.SpoolError):s.pending(path)
    assert sentinel.read_bytes()==b'Owned external sentinel'
    assert stat.S_IMODE(sentinel.stat().st_mode)==0o600


def test_due_alias_filter_applies_before_batch_limit(tmp_path):
    path=prepared(tmp_path)
    for n in range(50):s.accept(path,A,('not due '+str(n)).encode())
    ident=s.accept(path,B,b'due report')
    assert s.pending(path,addresses=[B])==[(ident,B,b'due report')]
    assert s.pending(path,addresses=[])==[]
    with pytest.raises(s.SpoolError):s.pending(path,addresses=[A]*241)
    assert len(s.pending(path))==50
