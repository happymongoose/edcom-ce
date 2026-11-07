#!/usr/bin/env python3
"""Disposable real-Postfix SMTP/TLS/queue-restart acceptance. Never sends externally."""
import json,os,secrets,subprocess,sys,time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
RUN='managed-dmarc-'+secrets.token_hex(5)
OUT=ROOT/'.build'/RUN
IMAGE=os.environ.get('DMARC_RECEIVER_IMAGE','edcom-remediation/dmarc-inbound-candidate')
API='edcom-remediation/api-dmarc-tests'

def command(args,timeout=120,check=True):
    return subprocess.run(args,check=check,capture_output=True,text=True,timeout=timeout)

def client(code):
    result=command(['docker','run','--rm','--network',RUN,'-v',str(OUT)+':/fixture',
        '-v',str(ROOT)+':/repo','--entrypoint','python',API,'-c',code])
    return result.stdout

INIT=r"""
from pathlib import Path
from datetime import datetime,timedelta,timezone
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import os,sys
sys.path.insert(0,'/repo')
from api import dmarc_spool as s
root=Path('/fixture');(root/'certs').mkdir()
key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'reports.example.test')])
at=datetime.now(timezone.utc)
cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
    .serial_number(x509.random_serial_number()).not_valid_before(at-timedelta(minutes=1))
    .not_valid_after(at+timedelta(days=14)).add_extension(x509.SubjectAlternativeName([x509.DNSName('reports.example.test')]),False)
    .sign(key,hashes.SHA256()))
(root/'certs/fullchain.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
(root/'certs/privkey.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
(root/'certs/privkey.pem').chmod(0o600)
s.synchronize(root/'state/spool.sqlite',['r-'+'a'*48+'@reports.example.test','r-'+'b'*48+'@reports.example.test'])
os.chown(root/'state',1001,1001);os.chmod(root/'state',0o2770)
for p in (root/'state').iterdir():os.chown(p,1001,1001);os.chmod(p,0o660)
"""

SMTP=r"""
import json,smtplib,ssl,time
from pathlib import Path
a='r-'+'a'*48+'@reports.example.test'
b='r-'+'b'*48+'@reports.example.test'
context=ssl.create_default_context(cafile='/fixture/certs/fullchain.pem')
for _ in range(50):
    try:
        client=smtplib.SMTP('reports.example.test',25,timeout=5);break
    except OSError:time.sleep(.2)
else:raise AssertionError('Receiver never became ready')
with client:
    client.ehlo('fixture.example.test')
    assert 'starttls' in client.esmtp_features
    assert 'auth' not in client.esmtp_features
    assert 'dsn' not in client.esmtp_features and 'smtputf8' not in client.esmtp_features
    client.starttls(context=context);client.ehlo('fixture.example.test')
    assert 'dsn' not in client.esmtp_features and 'smtputf8' not in client.esmtp_features
    # A DSN-aware sending MTA chooses RCPT parameters from the advertised
    # extensions. Previously Postfix advertised DSN and forwarded ORCPT to
    # aiosmtpd, which rejected legitimate mail before DATA.
    client.mail('reporter@example.invalid')
    code,_=client.rcpt(a,options=['ORCPT=rfc822;'+a])
    assert code>=500,('Unadvertised DSN must not be silently accepted',code)
    client.rset()
    code,_=client.mail('reporter@example.invalid',options=['RET=HDRS','ENVID=owned-fixture'])
    assert code>=500,('Unadvertised MAIL DSN parameters',code)
    client.rset()
    for recipient in ['unknown@reports.example.test','outside@example.invalid']:
        client.mail('reporter@example.invalid')
        code,_=client.rcpt(recipient)
        assert code>=500,(recipient,code)
        client.rset()
    raw=('From: receiver@example.invalid\r\nTo: '+b+'\r\nDelivered-To: '+b+'\r\nSubject: synthetic acceptance\r\n\r\nOwned fixture')
    options=['ORCPT=rfc822;'+a] if client.has_extn('dsn') else []
    assert not options
    for index in range(SEND_COUNT):
        assert client.sendmail('reporter@example.invalid',[a],raw,rcpt_options=options)=={}
print(json.dumps({'tls_verified':True,'authentication_disabled':True,'unknown_and_relay_rejected':True,'smtp_accepted':SEND_COUNT,'unsupported_dsn_and_smtputf8_not_advertised':True,'dsn_aware_sender_fallback_delivered':True}))
"""

VERIFY=r"""
import sys,time,json
sys.path.insert(0,'/repo')
from api import dmarc_spool as s
path='/fixture/state/spool.sqlite'
for _ in range(100):
    rows=s.pending(path)
    if len(rows)>=EXPECTED:break
    time.sleep(.1)
assert len(rows)==EXPECTED,len(rows)
assert all(row[1]=='r-'+'a'*48+'@reports.example.test' for row in rows)
with s.database(path) as db:assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
print(json.dumps({'durable_messages':len(rows),'envelope_scope_correct':True,'sqlite_integrity':'ok'}))
"""

BURST_COLLECT=r"""
import sys,time,json
from pathlib import Path
sys.path.insert(0,'/repo')
from api import dmarc_spool as s
ids=[]
for attempt in range(300):
    for ident,address,raw in s.pending('/fixture/state/spool.sqlite'):
        assert address=='r-'+'a'*48+'@reports.example.test'
        ids.append(ident);s.acknowledge('/fixture/state/spool.sqlite',ident)
    s.cleanup('/fixture/state/spool.sqlite')
    if len(ids)>=62:break
    time.sleep(.05)
assert len(ids)==62 and len(set(ids))==62,(len(ids),len(set(ids)))
assert set(ids)==set(range(1,63)),ids
Path('/fixture/burst-processed.json').write_text(json.dumps(ids))
print(json.dumps({'processed':62,'unique_durable_ids':62,'concurrent_sqlite_versions':True}))
"""

QUOTA_FILL=r"""
import sys
sys.path.insert(0,'/repo')
from api import dmarc_spool as s
for i in range(100):s.accept('/fixture/state/spool.sqlite','r-'+'b'*48+'@reports.example.test',b'Synthetic quota fixture')
print('100 synthetic quota messages persisted')
"""

BACKPRESSURE=r"""
import smtplib,ssl,json
a='r-'+'a'*48+'@reports.example.test'
b='r-'+'b'*48+'@reports.example.test'
context=ssl.create_default_context(cafile='/fixture/certs/fullchain.pem')
for attempt in range(50):
    try:
        connection=smtplib.SMTP('reports.example.test',25,timeout=5);break
    except OSError:
        import time
        time.sleep(.2)
else:raise AssertionError('Backpressure fixture did not become ready')
with connection as client:
    client.ehlo('fixture.example.test');client.starttls(context=context);client.ehlo('fixture.example.test')
    try:client.sendmail('reporter@example.invalid',[TARGET],b'Subject: synthetic backpressure\r\n\r\nfixture')
    except smtplib.SMTPDataError as error:assert 400<=error.smtp_code<500,error.smtp_code
    except smtplib.SMTPRecipientsRefused as error:assert all(400<=value[0]<500 for value in error.recipients.values())
    else:raise AssertionError('Storage failure was acknowledged')
print(json.dumps({'temporary_failure_before_ack':True}))
"""

PROTOCOL=r"""
import smtplib,ssl,json
a='r-'+'a'*48+'@reports.example.test'
b='r-'+'b'*48+'@reports.example.test'
with smtplib.SMTP('reports.example.test',25,timeout=10) as client:
    client.ehlo('fixture.example.test');client.starttls(context=ssl.create_default_context(cafile='/fixture/certs/fullchain.pem'));client.ehlo('fixture.example.test')
    code,_=client.mail('reporter@example.invalid',options=['SIZE=12582913'])
    assert code==552,code
    client.rset();client.mail('reporter@example.invalid')
    assert client.rcpt(a)[0]==250
    assert client.rcpt(b)[0]>=400
print(json.dumps({'oversize_rejected':True,'multiple_recipients_rejected':True}))
"""

def smtp_code(count):
    assert count in (1,60)
    return 'SEND_COUNT='+str(count)+'\n'+SMTP

def main():
    OUT.mkdir(parents=True,mode=0o700)
    command(['docker','network','create','--internal',RUN])
    started=False
    try:
        client(INIT)
        command(['docker','run','-d','--name',RUN,'--network',RUN,'--network-alias','reports.example.test',
            '--memory','512m','--cpus','1','--pids-limit','128','--cap-drop','ALL','--cap-add','CHOWN','--cap-add','DAC_OVERRIDE','--cap-add','FOWNER','--cap-add','SETGID','--cap-add','SETUID','--cap-add','NET_BIND_SERVICE','--cap-add','SYS_CHROOT','-e','REPORTING_DOMAIN=reports.example.test',
            '-v',str(OUT/'state')+':/state','-v',str(OUT/'certs')+':/certs:ro',
            '-e','SSL_CERT_FILE=/certs/fullchain.pem','-v','/var/spool/postfix',IMAGE])
        started=True
        first=json.loads(client(smtp_code(1)))
        before=json.loads(client(VERIFY.replace('EXPECTED','1')))
        command(['docker','exec',RUN,'/venv/bin/python3','/receiver/health.py'])
        # Stop abruptly after SMTP acknowledgement; Postfix queue and SQLite
        # state are preserved. Either completed or queued delivery must survive.
        second=json.loads(client(smtp_code(1)))
        command(['docker','kill',RUN])
        command(['docker','start',RUN])
        after=json.loads(client(VERIFY.replace('EXPECTED','2')))
        burst=smtp_code(60)
        with ThreadPoolExecutor(max_workers=2) as pool:
            collecting=pool.submit(client,BURST_COLLECT)
            sent=pool.submit(client,burst)
            sent.result();burst_receipt=json.loads(collecting.result())
        client(QUOTA_FILL)
        quota=json.loads(client(BACKPRESSURE.replace('TARGET','b')))
        protocol=json.loads(client(PROTOCOL))
        queue=command(['docker','exec',RUN,'postqueue','-j']).stdout.strip()
        assert not queue,'Pre-queue failures unexpectedly created retry mail'
        # chmod is not reliable permission fault injection on Docker Desktop.
        # Mount the actual persistence filesystem read-only in a replacement
        # fixture instance. A valid TLS SMTP session must receive a 4xx reply.
        command(['docker','stop','-t','10',RUN])
        ro=RUN+'-readonly'
        try:
            command(['docker','run','-d','--name',ro,'--network',RUN,'--network-alias','reports.example.test',
                '--memory','512m','--pids-limit','128','--cap-drop','ALL','--cap-add','CHOWN','--cap-add','DAC_OVERRIDE','--cap-add','FOWNER','--cap-add','SETGID','--cap-add','SETUID','--cap-add','NET_BIND_SERVICE','--cap-add','SYS_CHROOT','-e','REPORTING_DOMAIN=reports.example.test',
                '-v',str(OUT/'state')+':/state:ro','-v',str(OUT/'certs')+':/certs:ro','-e','SSL_CERT_FILE=/certs/fullchain.pem','-v','/var/spool/postfix',IMAGE])
            readonly=json.loads(client(BACKPRESSURE.replace('TARGET','a')))
            assert command(['docker','exec',ro,'/venv/bin/python3','/receiver/health.py'],check=False).returncode!=0
            assert not command(['docker','exec',ro,'postqueue','-j']).stdout.strip()
        finally:
            command(['docker','rm','-fv',ro],check=False)
            command(['docker','start',RUN])
        result={'run':RUN,'first_smtp':first,'first_persistence':before,'second_smtp':second,
            'after_abrupt_restart':after,'concurrent_burst':burst_receipt,'quota':quota,
            'readonly':readonly,'protocol':protocol,'postfix_queue_empty':True,'smtp_tls_and_spool_health_verified':True,'reduced_capabilities_verified':True}
        (OUT/'receipt.json').write_text(json.dumps(result,indent=2))
        print(json.dumps(result,indent=2))
    except Exception as error:
        print('Managed receiver fixture failed: '+type(error).__name__)
        if isinstance(error,subprocess.CalledProcessError):print(error.stderr[-5000:]+error.stdout[-5000:])
        raise
    finally:
        if started:
            log=command(['docker','logs',RUN],check=False)
            (OUT/'receiver.log').write_text(log.stdout+log.stderr)
            command(['docker','rm','-fv',RUN],check=False)
        command(['docker','network','rm',RUN],check=False)
if __name__=='__main__':main()
