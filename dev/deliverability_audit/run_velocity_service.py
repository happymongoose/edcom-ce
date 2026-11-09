#!/usr/bin/env python3
"""Full Velocity executable with real HTTP, DNS and SMTP; disposable --network none only."""
import email.policy
from email.parser import BytesParser
from email.utils import parseaddr
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
import base64
from pathlib import Path
import re
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

KEY='fixture-secret'
FIXTURE_OWNER='fixture-owner'
FIXTURE_SUBJECT=os.environ.get('EDCOM_FIXTURE_SUBJECT') or 'Full binary safety fixture'
DKIM_CONFIG=None
DKIM_PUBLIC=None
lock=threading.RLock()
messages=[];blocked=set();admissions=[];outcomes=[];batches={};event_ids=set();logs=[]
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))

class API(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        raw=self.rfile.read(int(self.headers.get('Content-Length','0')))
        if self.path.startswith('/api/track?'):
            query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            assert query.get('c')==['fixture-send'] and query.get('u') and query.get('t')==['unsub']
            assert urllib.parse.parse_qs(raw.decode()).get('List-Unsubscribe')==['One-Click']
            with lock:blocked.add('owned@recipient.fixture.invalid')
            self.send_response(200);self.send_header('X-EDCOM-Unsubscribe-Applied','1');self.end_headers();self.wfile.write(b'applied');return
        doc=json.loads(raw);assert doc['accesskey']==KEY
        result={}
        with lock:
            if self.path.endswith('/finish'):
                outcomes.append(doc);result={'recorded':True,'attempt_id':doc['attempt_id'],'outcome':doc['outcome']}
            elif self.path.startswith('/api/delivery-admissions/'):
                admissions.append(doc)
                if doc['recipient'] in blocked:result={'allowed':False,'reason':'unsubscribed'}
                else:result={'allowed':True,'attempt_id':doc['attempt_id'],'valid_for_ms':2000}
            elif self.path.startswith('/api/events/'):
                assert doc['format']==1 and re.fullmatch('[a-f0-9]{64}',doc['batch_id'])
                digest=hashlib.sha256(json.dumps(doc['events'],sort_keys=True).encode()).hexdigest()
                assert doc['batch_id'] not in batches or batches[doc['batch_id']]==digest
                batches[doc['batch_id']]=digest
                for item in doc['events']:
                    assert re.fullmatch('[a-f0-9]{32,64}',item['j']);event_ids.add(item['j'])
                    if item['t']=='unsub':
                        assert item['c']=='fixture-send' and item['u'];blocked.add('owned@recipient.fixture.invalid')
                result={'format':1,'batch_id':doc['batch_id'],'owned':True,'status':'applied'}
            elif self.path.startswith('/api/testlogs/'):logs.append(doc)
        self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps(result).encode())

class SMTP(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(15);self.wfile.write(b'220 fixture ESMTP\r\n');recipient=None
        while True:
            line=self.rfile.readline()
            if not line:return
            command=line.decode().strip()
            if command.startswith('EHLO'):reply=b'250 fixture\r\n'
            elif command.startswith('MAIL FROM:'):reply=b'250 sender\r\n'
            elif command.startswith('RCPT TO:'):recipient=command[8:].strip('<>');reply=b'250 recipient\r\n'
            elif command=='DATA':
                self.wfile.write(b'354 continue\r\n');parts=[]
                while True:
                    part=self.rfile.readline()
                    if not part:return
                    if part==b'.\r\n':break
                    parts.append(part[1:] if part.startswith(b'..') else part)
                with lock:messages.append((recipient,b''.join(parts)))
                reply=b'250 accepted\r\n'
            elif command=='QUIT':self.wfile.write(b'221 bye\r\n');return
            else:reply=b'250 ok\r\n'
            self.wfile.write(reply)

class SMTPServer(socketserver.ThreadingTCPServer):allow_reuse_address=True;daemon_threads=True
class DNS(socketserver.BaseRequestHandler):
    def handle(self):
        query,sock=self.request;offset=12
        while query[offset]:offset+=query[offset]+1
        qtype,qclass=struct.unpack('!HH',query[offset+1:offset+5]);end=offset+5
        def name(value):return b''.join(bytes([len(x)])+x.encode() for x in value.split('.'))+b'\0'
        rdata=None
        if qtype==15:rdata=struct.pack('!H',10)+name('mx.fixture.invalid')
        elif qtype==1:rdata=socket.inet_aton('127.0.0.3')
        answer=b'' if rdata is None else b'\xc0\x0c'+struct.pack('!HHIH',qtype,1,60,len(rdata))+rdata
        reply=query[:2]+struct.pack('!HHHHH',0x8180,1,int(rdata is not None),0,0)+query[12:end]+answer
        sock.sendto(reply,self.client_address)

class DNSserver(socketserver.ThreadingUDPServer):allow_reuse_address=True;daemon_threads=True

def wait_for(predicate,timeout=15):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        with lock:
            if predicate():return
        time.sleep(.025)
    raise AssertionError('Timed out waiting for fixture state')

def request(url,body=None,method=None):
    headers={}
    if isinstance(body,dict):body=json.dumps(body).encode();headers['Content-Type']='application/json'
    elif body is not None:headers['Content-Type']='application/x-www-form-urlencoded'
    with opener.open(urllib.request.Request(url,data=body,method=method,headers=headers),timeout=10) as response:
        return response.status,response.headers,response.read()

def telemetry():
    from api import native_telemetry
    req=urllib.request.Request('http://127.0.0.1:81/telemetry',headers={'Authorization':'Bearer '+KEY})
    with opener.open(req,timeout=5) as response:
        assert response.status==200 and response.headers.get('Cache-Control')=='no-store'
        raw=response.read(16385)
    value=native_telemetry.validate(raw)
    assert KEY.encode() not in raw and b'@recipient.fixture.invalid' not in raw
    assert b'/conf' not in raw and b'listdata' not in raw
    return value

def main():
    if os.environ.get('EDCOM_ISOLATED_VELOCITY_FIXTURE')!='1':raise SystemExit('Explicit disposable-fixture opt-in required')
    # Do not start fake port 25 servers or alter resolver files on a real host.
    routes=Path('/proc/net/route').read_text().splitlines()[1:]
    if any(line.split()[1]=='00000000' for line in routes):raise SystemExit('This fixture requires Docker --network none')
    for name in ('conf','mail','logs'):
        path=Path('/'+name)
        if list(path.iterdir()) and not (name=='logs' and os.environ.get('EDCOM_REAL_COUPLED_FIXTURE')=='1'):
            raise SystemExit('Fixture directories must be empty tmpfs mounts')
    global DKIM_CONFIG,DKIM_PUBLIC
    if os.environ.get('EDCOM_FIXTURE_DKIM')=='1':
        private=subprocess.check_output(['openssl','genrsa','2048'],stderr=subprocess.DEVNULL)
        public=subprocess.check_output(['openssl','rsa','-pubout','-outform','DER'],input=private,stderr=subprocess.DEVNULL)
        DKIM_PUBLIC=b'v=DKIM1; k=rsa; p='+base64.b64encode(public)
        DKIM_CONFIG={'selector':'fixture','entries':{'sender.fixture.invalid':{'private':private.decode()}}}
    Path('/conf/mta.conf').write_text('Platform URL: http://127.0.0.1:18000\nManagement IP: 127.0.0.1\nTLS Enabled: false\nMTA Password: '+KEY+'\n')
    Path('/conf/ipaddresses').write_text('127.0.0.2\n');Path('/conf/receiving_domains').write_text('sender.fixture.invalid\n')
    Path('/etc/resolv.conf').write_text('nameserver 127.0.0.1\noptions timeout:1 attempts:1\n')
    servers=[ThreadingHTTPServer(('127.0.0.1',18000),API),SMTPServer(('127.0.0.3',25),SMTP),DNSserver(('127.0.0.1',53),DNS)]
    for server in servers:threading.Thread(target=server.serve_forever,daemon=True).start()
    process=None
    trace=open('/logs/process.log','ab',buffering=0)
    def start():
        child=subprocess.Popen([sys.argv[1]],stdout=trace,stderr=trace)
        def ready():
            if child.poll() is not None:raise AssertionError('Velocity exited; inspect private fixture trace')
            try:
                with socket.create_connection(('127.0.0.1',81),timeout=.1):return True
            except OSError:return False
        wait_for(ready);return child
    try:
        process=start()
        domains={'127.0.0.2':{'domain':'sender.fixture.invalid','linkdomain':'127.0.0.2'}}
        settings={'accesskey':KEY,'unsubscribe_key':'11'*32,'sinkid':'fixture-sink','allips':['127.0.0.2'],'allsinks':['fixture-sink'],'ipdomains':domains,
            'mtasettings':{'fixture':{'numconns':4,'retryfor':1,'sendsperconn':10,'deferwaitsecs':[1],
                'connerrwaitsecs':[1],'ipsettings':{'allips':True,'captime':'2026-11-06T00:00:00Z'}}}}
        if DKIM_CONFIG:settings['dkim']=DKIM_CONFIG
        assert request('http://127.0.0.1:81/settings',settings)[0]==200
        if os.environ.get('EDCOM_FIXTURE_TELEMETRY')=='1':
            for method,auth,wanted in [('GET',False,401),('POST',True,405),('DELETE',True,405)]:
                headers={'Authorization':'Bearer '+KEY} if auth else {}
                req=urllib.request.Request('http://127.0.0.1:81/telemetry',method=method,headers=headers)
                try:
                    with opener.open(req,timeout=5) as response:status=response.status
                except urllib.error.HTTPError as error:status=error.code
                assert status==wanted
            # The public tracking listener must never expose management telemetry,
            # even if a valid management credential is supplied.
            req=urllib.request.Request('http://127.0.0.2/telemetry',headers={'Authorization':'Bearer '+KEY})
            try:
                with opener.open(req,timeout=5) as response:
                    public_status=response.status;public_body=response.read(16385)
            except urllib.error.HTTPError as error:
                public_status=error.code;public_body=error.read(16385)
            assert b'campaign_spools_and_feedback' not in public_body
            assert KEY.encode() not in public_body
            print('Public tracking listener does not expose telemetry; status='+str(public_status),flush=True)

        def send(recipient):
            doc={'accesskey':KEY,'id':'fixture-send','cid':FIXTURE_OWNER,'usedkim':bool(DKIM_CONFIG),
                'settingsid':'fixture','email':recipient,'to':recipient,'from':'sender@sender.fixture.invalid',
                'returnpath':'bounce@sender.fixture.invalid','subject':FIXTURE_SUBJECT,'bodydomain':'127.0.0.2',
                'template':'<p>Fixture body</p><img src="{{!!webroot}}/l?t=open&r={{!!trackingid}}&c={{!!campid}}&u={{!!uid}}">'}
            if os.environ.get('EDCOM_FIXTURE_CUSTOM_HEADERS')=='1':doc['headers']='From: {{!!from}}\nReply-To: {{!!replyto}}\nTo: {{!!to}}\nSubject: {{!!subject}}\nDate: {{!!date}}\nMIME-Version: 1.0\nContent-Type: text/html; charset=utf-8\nContent-Transfer-Encoding: quoted-printable\nMessage-ID: <{{!!msgid}}>\nList-Unsubscribe: <http://127.0.0.2/l?t=unsub&r={{!!trackingid}}&c={{!!campid}}&u={{!!uid}}>\nList-Unsubscribe-Post: List-Unsubscribe=One-Click\n'
            return request('http://127.0.0.1:81/send-addr',doc)
        send('owned@recipient.fixture.invalid');wait_for(lambda:len(messages)==1 and len(outcomes)==1)
        with lock:recipient,raw=messages[0]
        parsed=BytesParser(policy=email.policy.default).parsebytes(raw)
        assert recipient=='owned@recipient.fixture.invalid' and parseaddr(parsed['To'])[1]==recipient
        assert str(parsed['Subject'])==FIXTURE_SUBJECT and parsed['List-Unsubscribe-Post']=='List-Unsubscribe=One-Click'
        if DKIM_CONFIG:
            import dkim
            dns=lambda name,**kwargs:DKIM_PUBLIC
            assert dkim.verify(raw,dnsfunc=dns),'Independent DKIM verification failed'
            for old,new in ((b'List-Unsubscribe: <',b'List-Unsubscribe: <http://tampered.invalid/'),
                            (b'List-Unsubscribe=One-Click',b'List-Unsubscribe=Other')):
                assert old in raw and not dkim.verify(raw.replace(old,new,1),dnsfunc=dns),'One-click header not covered by signature'
        link=parsed['List-Unsubscribe'].strip().strip('<>')
        assert link.startswith('http://127.0.0.2/l?')
        confirmation=request(link)
        assert confirmation[0]==200 and request(link,method='HEAD')[0]==200
        public_pages=Path('/results/edcom-ui-public-pages');public_pages.mkdir(exist_ok=True)
        (public_pages/'confirmation.html').write_bytes(confirmation[2])
        assert not blocked
        try:request(link,b'')
        except urllib.error.HTTPError as exc:assert exc.code==400
        else:raise AssertionError('Empty POST succeeded')
        status,headers,success_page=request(link,b'List-Unsubscribe=One-Click')
        (public_pages/'success.html').write_bytes(success_page)
        assert status==200 and headers['X-EDCOM-Unsubscribe-Applied']=='1'
        assert blocked=={'owned@recipient.fixture.invalid'}
        send('owned@recipient.fixture.invalid');wait_for(lambda:len(admissions)>=2)
        send('control@recipient.fixture.invalid');wait_for(lambda:len(messages)==2)
        assert [x[0] for x in messages]==['owned@recipient.fixture.invalid','control@recipient.fixture.invalid']
        # Follow the actual tracking URL extracted from the delivered body.
        content=parsed.get_payload(decode=True).decode();open_link=re.search(r'src="([^"]+)"',content).group(1)
        assert request(open_link)[0]==200
        wait_for(lambda:len(event_ids)>=1)
        process.kill();process.wait(timeout=5);process=start()
        send('control@recipient.fixture.invalid');wait_for(lambda:len(messages)==3)
        assert [x[0] for x in messages].count('owned@recipient.fixture.invalid')==1
        assert [x[0] for x in messages].count('control@recipient.fixture.invalid')==2
        assert all(x['outcome']=='sent' for x in outcomes)
        print(json.dumps({'status':'passed','full_binary':True,'public_egress':False,'smtp_deliveries':len(messages),
            'blocked_retry_deliveries':0,'safe_scanner_methods':['GET','HEAD'],'one_click_post':True,
            'captured_email_tracking':True,'stable_feedback_events':len(event_ids),'process_restart':True,
            'generated_message_dkim_verified':bool(DKIM_CONFIG),
            'upstream':'real EDCOM HTTP and PostgreSQL' if os.environ.get('EDCOM_REAL_COUPLED_FIXTURE')=='1' else 'controlled HTTP fixture; real EDCOM DB covered separately'}))
    finally:
        if process and process.poll() is None:process.kill();process.wait(timeout=5)
        for server in servers:server.shutdown();server.server_close()
        trace.close()
        Path('/results/edcom-remediation-velocity-service-trace.log').write_bytes(Path('/logs/process.log').read_bytes())

if __name__=='__main__':main()
