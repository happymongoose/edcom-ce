#!/usr/bin/env python3
"""Real Linux-volume permission acceptance; no public networking or live data."""
import json,os,secrets,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
NAME='edcom-dmarc-permissions-'+secrets.token_hex(5)
OUT=ROOT/'.build'/NAME
RECEIVER=os.environ.get('DMARC_RECEIVER_IMAGE','edcom-remediation/dmarc-inbound-amd64')
API=os.environ.get('DMARC_API_TEST_IMAGE','edcom-remediation/api-dmarc-tests')
def run(args,expected=0):
 result=subprocess.run(args,capture_output=True,text=True,timeout=120)
 if result.returncode!=expected:raise RuntimeError(result.stderr[-2000:]+result.stdout[-2000:])
 return result.stdout
def invoke(image,code,*options,expected=0):
 return run(['docker','run','--rm','--network','none','-v',NAME+':/state',
     '-v',str(ROOT)+':/repo:ro',*options,'--entrypoint','python3',image,'-c',code],expected=expected)
COMMON="import sys;sys.path.insert(0,'/repo');from api import dmarc_spool as s\np='/state/spool.sqlite';address='r-'+'a'*48+'@reports.example.test'\n"
def main():
 OUT.mkdir(parents=True,mode=0o700)
 run(['docker','volume','create','--label','edcom.disposable='+NAME,NAME])
 try:
  invoke(API,COMMON+"import os;os.chown('/state',1001,1001);os.chmod('/state',0o2770)")
  invoke(API,COMMON+"""import os,stat
os.umask(0o077);s.synchronize(p,[address])
assert stat.S_IMODE(__import__('pathlib').Path(p).stat().st_mode)==0o660
""",'--user','1001:1001','--cap-drop','ALL')
  denied=invoke(API,COMMON+"""try:s.pending(p)
except PermissionError:print('correctly_denied')
else:raise AssertionError('Hardened root unexpectedly accessed the private spool')
""",'--user','0:0','--cap-drop','ALL')
  assert 'correctly_denied' in denied
  invoke(API,COMMON+"""import os
assert 1001 in os.getgroups()
ident=s.accept(p,address,b'Owned hardened cron fixture')
assert len(s.pending(p))==1
s.acknowledge(p,ident)
assert not s.pending(p)
""",'--user','0:0','--cap-drop','ALL','--group-add','1001')
  invoke(API,COMMON+"""import os
os.umask(0o077)
with s.database(p) as db:
 db.execute('pragma cache_size=1')
 db.execute('begin immediate')
 db.execute('insert into messages(recipient,raw,created) values(?,?,?)',(address,b'Uncommitted crash fixture'*30000,1))
 os._exit(19)
""",'--user','0:0','--cap-drop','ALL','--group-add','1001',expected=19)
  receiver_common=COMMON.replace("sys.path.insert(0,\'/repo\');from api import dmarc_spool as s","sys.path.insert(0,\'/receiver\');import dmarc_spool as s")
  invoke(RECEIVER,receiver_common+"""import os
assert os.getuid()==1001
assert not s.pending(p),'Cross-UID hot journal recovery did not roll back'
s.accept(p,address,b'Owned receiver after cron fixture')
assert len(s.pending(p))==1
""",'--user','1001:1001','--cap-drop','ALL')
  receipt={'native_linux_volume':True,'no_public_network':True,'hardened_root_denied_without_group':True,
      'hardened_root_group_1001_read_write_verified':True,'receiver_uid_1001_still_read_write':True,
      'world_permissions_not_widened':True,'restrictive_umask_creation_verified':True,'cross_uid_hot_journal_recovery':True,'receiver_baked_module_used_for_recovery':True}
  (OUT/'receipt.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
 finally:run(['docker','volume','rm',NAME])
if __name__=='__main__':main()
