#!/usr/bin/env python3
"""Force a real disposable Dovecot UIDVALIDITY change and verify safe replay."""
import json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def run(args,timeout=180):
    return subprocess.check_output(args,text=True,stderr=subprocess.PIPE,timeout=timeout).strip()
def main():
    doc=json.loads((ROOT/'.build/managed-dmarc-browser-fixture.json').read_text())
    assert doc['synthetic_data_only'] and doc['api_egress_blocked']
    api=doc['containers']['api'];imap=doc['containers']['imap']
    def execute(code):return run(['docker','exec',api,'python','-c',code])
    before=json.loads(execute("""import json
from pathlib import Path
from api.shared.db import DB
from api.dmarc_reporting import current
owner=json.loads(Path('/fixture/corpus-owner.json').read_text())['owner'];db=DB()
print(json.dumps({'validity':current(db,owner)[2]['state']['uidvalidity'],
 'hashes':sorted(r[0] for r in db.execute('select content_hash from dmarc_reports where owner_cid=%s',owner))}))
"""))
    new=int(before['validity'])+1
    assert new<2**32
    run(['docker','exec',imap,'doveadm','mailbox','update','-u','corpus@example.test',
        '--uid-validity',str(new),'INBOX'])
    code=r"""
import json,os,socket,time
from pathlib import Path
from unittest.mock import patch
from api import dmarc_reporting as m,dmarc_mailbox as transport
from api.shared.db import DB
owner=json.loads(Path('/fixture/corpus-owner.json').read_text())['owner'];db=DB()
os.environ['SSL_CERT_FILE']='/fixture/imap-certs/fullchain.pem'
with patch.object(transport,'public_addresses',side_effect=lambda host:(host,[socket.gethostbyname(host)])):
    for batch in range(14):
        state=m.collect(db,owner)
        receipts=[r[0] for r in db.execute('select data from dmarc_mail_receipts where owner_cid=%s',owner)]
        if len(receipts)==766:break
        if state.get('status')=='error':time.sleep(.2)
assert len(receipts)==766,(len(receipts),state)
counts={key:sum(r['counts'][key] for r in receipts) for key in ['imported','duplicate','outside_scope']}
counts['unrecognised']=sum(r['status']=='unrecognised' for r in receipts)
assert counts=={'imported':15,'duplicate':735,'outside_scope':2,'unrecognised':14},counts
print(json.dumps({'validity':m.current(db,owner)[2]['state']['uidvalidity'],'counts':counts,
 'hashes':sorted(r[0] for r in db.execute('select content_hash from dmarc_reports where owner_cid=%s',owner))}))
"""
    after=json.loads(execute(code))
    assert before['validity']!=after['validity']
    assert before['hashes']==after['hashes'] and len(after['hashes'])==15
    receipt={'actual_uidvalidity_changed':True,'stored_reports_unchanged':15,'receipt_counts':after['counts']}
    (Path(doc['directory'])/'imap-uid-reset-receipt.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt,indent=2))
if __name__=='__main__':
    try:main()
    except subprocess.CalledProcessError as error:
        print(error.stderr);raise SystemExit('UID reset fixture failed')
