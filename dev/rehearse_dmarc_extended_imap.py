#!/usr/bin/env python3
"""Real Dovecot TLS/IMAP extended corpus replay in the synthetic browser fixture only."""
import json,subprocess,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
META=ROOT/'.build/managed-dmarc-browser-fixture.json'
def run(args,timeout=120):
    return subprocess.check_output(args,text=True,stderr=subprocess.PIPE,timeout=timeout).strip()
def main():
    doc=json.loads(META.read_text());assert doc['synthetic_data_only'] and doc['api_egress_blocked']
    api=doc['containers']['api'];out=Path(doc['directory'])
    def execute(code,timeout=120):
        return run(['docker','exec',api,'python','-c',code],timeout)
    cert=r"""
from pathlib import Path
from datetime import datetime,timedelta,timezone
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
p=Path('/fixture/imap-certs');p.mkdir(exist_ok=True)
key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'mail.example.test')])
at=datetime.now(timezone.utc)
cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
    .serial_number(x509.random_serial_number()).not_valid_before(at-timedelta(minutes=1))
    .not_valid_after(at+timedelta(days=1)).add_extension(x509.SubjectAlternativeName([x509.DNSName('mail.example.test')]),False)
    .sign(key,hashes.SHA256()))
(p/'fullchain.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
(p/'privkey.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
(p/'privkey.pem').chmod(0o600)
"""
    if not (out/'imap-certs/fullchain.pem').exists():execute(cert)
    name=doc['network']+'-imap-extended'
    existing=doc['containers'].get('imap')
    if existing and json.loads(run(['docker','inspect',existing]))[0]['Name']=='/'+name:
        ident=existing
    else:
        ident=run(['docker','run','-d','--name',name,'--network',doc['network'],'--network-alias','mail.example.test',
            '--memory','192m','--pids-limit','128','-v',str(out/'imap-certs')+':/certs:ro',
            '-v',doc['network']+'-imap-extended-mail:/mail','edcom-remediation/dmarc-imap-fixture'])
    if 'imap' in doc['containers']:doc['containers']['imap_old']=doc['containers']['imap']
    doc['containers']['imap']=ident;doc['imap_volume']=doc['network']+'-imap-extended-mail';META.write_text(json.dumps(doc,indent=2))
    seed=r"""
import sys,json,secrets,bcrypt
from pathlib import Path
from cryptography.fernet import Fernet
sys.path[:0]=['/workspace','/test','/devtools']
from api.shared.db import DB
from api.shared.contacts import initialize_cid
from api import dmarc_reporting as m
import build_dmarc_corpus as corpus
db=DB();parent=db.single("select cid from companies where id=(select owner_cid from dmarc_domains limit 1)")
template=db.single("select data from companies where id=(select owner_cid from dmarc_domains limit 1)")
# Reuse only the explicitly seeded disposable acceptance customer.
owner=json.loads(Path('/fixture/MONITORING-EXPECTED.json').read_text())['child']
assert db.single('select cid from companies where id=%s',owner)==parent
db.execute('delete from dmarc_mail_receipts where owner_cid=%s',owner)
db.execute('delete from dmarc_reports where owner_cid=%s',owner)
db.set_cid(owner)
key=Path('/config/dmarc-mailbox.key')
if not key.exists():key.write_bytes(Fernet.generate_key());key.chmod(0o600)
corpus.ROOT=corpus.ROOT.parent/'dmarc_extended'
source_expected=json.loads((corpus.ROOT/'expected.json').read_text())
expected=[dict(file=x['file'],sha256=x['sha256'],reports=[x['report']]) for x in source_expected if 'report' in x][:12]+[dict(x) for x in source_expected if 'reject' in x]
domains=sorted({r['domain'] for item in expected if 'reports' in item for r in item['reports']})
m.save(db,owner,'isolated-corpus',{'label':'Real IMAP public corpus fixture','report_address':'dmarc@example.test',
    'imap_host':'mail.example.test','username':'corpus@example.test','password':'fixture-imap-password',
    'imap_port':993,'domains':domains,'enabled':True})
db.execute("update dmarc_domains set verified_at=now(),proof='isolated-fixture' where owner_cid=%s",owner)
Path('/fixture/extended-corpus-owner.json').write_text(json.dumps({'owner':owner,'domains':domains,'expected_reports':12}))
print(json.dumps({'owner':owner,'domains':domains,'expected_reports':12}))
"""
    # The existing fixture mounts /devtools and /test; the corpus module derives
    # /test/fixtures from its path under /devtools, matching those mounts.
    seeded=json.loads(execute(seed)) if not doc.get('extended_corpus_owner') else json.loads((out/'extended-corpus-owner.json').read_text())
    doc['extended_corpus_owner']=seeded['owner'];META.write_text(json.dumps(doc,indent=2))
    append=r"""
import sys,ssl,imaplib,time,json
from pathlib import Path
sys.path[:0]=['/test','/devtools']
import build_dmarc_corpus as corpus
from test_dmarc_parser import xml,mail
corpus.ROOT=corpus.ROOT.parent/'dmarc_extended'
source_expected=json.loads((corpus.ROOT/'expected.json').read_text())
expected=[dict(file=x['file'],sha256=x['sha256'],reports=[x['report']]) for x in source_expected if 'report' in x][:12]+[dict(x) for x in source_expected if 'reject' in x]
entries={x['file']:x for x in corpus.read_manifest()['entries']}
messages=[]
for item in expected:
    if 'reports' not in item:continue
    for value in corpus.decoded_documents(entries[item['file']]):
        messages.extend(raw for _,raw in corpus.case_messages(value))
for item in expected:
    entry=entries[item['file']]
    if entry['file'].endswith('.eml'):messages.append((corpus.ROOT/entry['file']).read_bytes())
    else:messages.append(next(iter(corpus.case_messages(corpus.decoded_documents(entry)[0])))[1])
messages.append(b'Subject: unrelated fixture junk\r\n\r\nNo aggregate report')
messages.append(mail(b'<!DOCTYPE feedback [<!ENTITY x SYSTEM "file:///etc/passwd">]><feedback>&x;</feedback>'))
messages.append(mail(xml().replace(b'example.test',b'foreign.invalid')))
assert len(messages)==307,len(messages)
context=ssl.create_default_context(cafile='/fixture/imap-certs/fullchain.pem')
for attempt in range(50):
    try:client=imaplib.IMAP4_SSL('mail.example.test',993,ssl_context=context,timeout=10);break
    except OSError:time.sleep(.2)
else:raise AssertionError('IMAP did not become ready')
with client:
    assert client.login('corpus@example.test','fixture-imap-password')[0]=='OK'
    client.select('INBOX')
    for raw in messages:
        result=client.append('INBOX',None,None,raw)
        assert result[0]=='OK',result
    status,values=client.uid('SEARCH',None,'ALL');assert len(values[0].split())==307
    status,flags=client.uid('FETCH','1:*','(FLAGS)')
    assert b'\\Seen' not in b''.join(x for x in flags if isinstance(x,bytes))
print(json.dumps({'appended_messages':307,'all_unseen_before_collection':True,'tls_hostname_verified':True}))
"""
    appended=json.loads(execute(append,timeout=120))
    collect=r"""
import sys,json,os,socket
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=['/test','/devtools']
from api import dmarc_reporting as m,dmarc_mailbox as transport
from api.shared.db import DB
import build_dmarc_corpus as corpus
owner=json.loads(Path('/fixture/extended-corpus-owner.json').read_text())['owner'];db=DB()
corpus.ROOT=corpus.ROOT.parent/'dmarc_extended'
source_expected=json.loads((corpus.ROOT/'expected.json').read_text())
expected=[dict(file=x['file'],sha256=x['sha256'],reports=[x['report']]) for x in source_expected if 'report' in x][:12]+[dict(x) for x in source_expected if 'reject' in x]
os.environ['SSL_CERT_FILE']='/fixture/imap-certs/fullchain.pem'
# This single test-only resolver override is confined to this process. The
# production public-address/SSRF guard remains unchanged and separately tested.
with patch.object(transport,'public_addresses',side_effect=lambda host:(host,[socket.gethostbyname(host)])):
    for batch in range(12):
        state=m.collect(db,owner)
        count=db.single('select count(*) from dmarc_mail_receipts where owner_cid=%s',owner)
        if count==307:break
    assert count==307,(count,state)
reports=[row[0] for row in db.execute('select data from dmarc_reports where owner_cid=%s',owner)]
assert len(reports)==12,len(reports)
facts=[r for item in expected if 'reports' in item for r in item['reports']]
for actual in reports:
    target=next(r for r in facts if (r['domain'],r['reporter'],r['report_id'],r['begin'],r['end'])==
        (actual['domain'],actual['reporter'],actual['report_id'],actual['begin'],actual['end']))
    for key in ('domain','reporter','report_id','begin','end','policy','total','aligned','rows'):
        assert actual[key]==target[key],key
    assert actual.get('warnings',[])==target['warnings']
receipts=[r[0] for r in db.execute('select data from dmarc_mail_receipts where owner_cid=%s',owner)]
counts={key:sum(r['counts'][key] for r in receipts) for key in ['imported','duplicate','outside_scope']}
counts['unrecognised']=sum(r['status']=='unrecognised' for r in receipts)
assert counts=={'imported':12,'duplicate':288,'outside_scope':1,'unrecognised':6},counts
with transport.PinnedIMAP('mail.example.test',socket.gethostbyname('mail.example.test')) as client:
    assert client.login('corpus@example.test','fixture-imap-password')[0]=='OK'
    client.select('INBOX',readonly=True)
    _,values=client.uid('SEARCH',None,'ALL');assert len(values[0].split())==307
    _,flags=client.uid('FETCH','1:*','(FLAGS)')
    assert b'\\Seen' not in b''.join(x for x in flags if isinstance(x,bytes))
result={'messages_retained':307,'reports':12,'counts':counts,'all_unseen_after_collection':True,
    'frozen_independent_facts_match':True,'actual_tls_imap_wire':True}
Path('/fixture/imap-extended-corpus-receipt.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
"""
    receipt=json.loads(execute(collect,timeout=180))
    print(json.dumps({'fixture':doc['network'],'owner':seeded['owner'],'append':appended,'collection':receipt},indent=2))
if __name__=='__main__':
    try:main()
    except subprocess.CalledProcessError as error:
        print(error.stderr)
        raise SystemExit('IMAP corpus fixture command failed')
