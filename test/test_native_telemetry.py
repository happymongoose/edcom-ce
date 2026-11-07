import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from datetime import datetime,timedelta,timezone
import copy
import json
import ssl
import threading
import time
import tempfile
import http.server
import unittest
from unittest.mock import patch
from api import native_telemetry as n

def config():
    return {'tracking':['links.sender.example'],'ips':['8.8.8.8'],
            'senders':[{'helo':'mta.sender.example'}]}

def sink():
    return {'url':'https://links.sender.example:8443','accesskey':'PRIVATE-KEY',
            'ipdata':[{'ip':'8.8.8.8'}]}

def report():
    part={'files':0,'bytes':0,'oldest_age_seconds':None,'temporary_files':0,
          'oldest_temporary_age_seconds':None,'complete':True,'issues':[]}
    return {'format':1,'scope':'campaign_spools_and_feedback',
            'observed_at':datetime.now(timezone.utc).isoformat(),
            'campaigns':{'spools':0,'active':0,'unknown_age':0,'oldest_age_seconds':None,
                         'complete':True,'issues':[]},
            'feedback':{name:copy.deepcopy(part) for name in ['records','batches','held']},
            'complete':True}

class TestNativeTelemetry(unittest.TestCase):
    def test_target_only_uses_existing_verified_management_and_ip_contract(self):
        self.assertEqual(n.target(sink(),config()),('links.sender.example',8443,['8.8.8.8'],'PRIVATE-KEY'))
        for url in ['http://links.sender.example:8443','https://evil.example:8443',
                    'https://user:secret@links.sender.example:8443',
                    'https://links.sender.example:22','https://links.sender.example:8443/other',
                    'https://links.sender.example:8443?token=PRIVATE','https://links.sender.example:8443#x',
                    'https://127.0.0.1:8443','https://links.sender.example:bad']:
            with self.subTest(url=url):
                with self.assertRaises(n.TelemetryError):n.target(dict(sink(),url=url),config())
        for change in [{'accesskey':''},{'accesskey':'x\r\nInjected: y'},{'accesskey':'x'*513},
                       {'ipdata':[{'ip':'127.0.0.1'}]},{'ipdata':[]},{'ipdata':[{'ip':'1.1.1.1'}]}]:
            with self.assertRaises(n.TelemetryError):n.target(dict(sink(),**change),config())
        bad=config();bad['ips']=['127.0.0.1']
        with self.assertRaises(n.TelemetryError):n.target(dict(sink(),ipdata=[{'ip':'127.0.0.1'}]),bad)

    def test_rejected_target_does_not_connect(self):
        with patch.object(n,'_fetch_one') as get:
            with self.assertRaises(n.TelemetryError):n.fetch(dict(sink(),url='http://127.0.0.1'),config())
            get.assert_not_called()

    def test_valid_empty_and_known_nonempty_ages(self):
        doc=report();self.assertEqual(n.validate(json.dumps(doc).encode()),doc)
        self.assertEqual(n.summary(doc)[0],'pass')
        doc['campaigns'].update(spools=1,oldest_age_seconds=3601)
        self.assertEqual(n.summary(n.validate(json.dumps(doc).encode()))[0],'warning')

    def test_bad_types_unknown_fields_nan_duplicate_keys_and_oversize_are_rejected(self):
        changes=[{'format':True},{'format':2},{'scope':'all-queues'},{'private':'SECRET'},
                 {'complete':'true'},{'feedback':{}},{'campaigns':[]},
                 {'observed_at':'2026-11-07'},{'observed_at':'x'*100}]
        for change in changes:
            with self.subTest(change=change):
                with self.assertRaises(n.TelemetryError):n.validate(json.dumps(dict(report(),**change)).encode())
        for key,value in [('spools',True),('spools',-1),('active',-1),
                          ('unknown_age',1),('oldest_age_seconds',float('nan')),
                          ('oldest_age_seconds',-1),('oldest_age_seconds',10**30)]:
            doc=report();doc['campaigns'][key]=value
            with self.assertRaises(n.TelemetryError):n.validate(json.dumps(doc).encode())
        raw=json.dumps(report()).encode()
        with self.assertRaises(n.TelemetryError):n.validate(raw[:-1]+b',"format":1}')
        with self.assertRaises(n.TelemetryError):n.validate(b' '* (n.MAX_RESPONSE+1))
        with self.assertRaises(n.TelemetryError):n.validate(b'\xff')

    def test_nonempty_missing_age_and_inconsistent_completion_are_not_passes(self):
        for part in ['records','batches','held']:
            doc=report();doc['feedback'][part]['files']=1
            with self.assertRaises(n.TelemetryError):n.validate(json.dumps(doc).encode())
        doc=report();doc['campaigns']['complete']=False
        with self.assertRaises(n.TelemetryError):n.validate(json.dumps(doc).encode())
        doc['complete']=False;self.assertEqual(n.summary(n.validate(json.dumps(doc).encode()))[0],'unknown')
        doc['campaigns']['issues']=['SECRET recipient@example.test']
        with self.assertRaises(n.TelemetryError):n.validate(json.dumps(doc).encode())

    def test_stale_future_and_naive_timestamps_are_explicit(self):
        now=datetime.now(timezone.utc)
        for seconds,reason in [(-121,'stale'),(31,'clock_skew')]:
            doc=report();doc['observed_at']=(now+timedelta(seconds=seconds)).isoformat()
            with self.assertRaises(n.TelemetryError) as err:n.validate(json.dumps(doc).encode(),now)
            self.assertEqual(err.exception.code,reason)
        doc=report();doc['observed_at']=now.replace(tzinfo=None).isoformat()
        with self.assertRaises(n.TelemetryError):n.validate(json.dumps(doc).encode(),now)

    def test_feedback_failure_cannot_be_hidden_by_held_or_partial_state(self):
        doc=report();doc['feedback']['records'].update(files=2,bytes=10,oldest_age_seconds=301)
        doc['feedback']['held'].update(files=1,bytes=10,oldest_age_seconds=50)
        self.assertEqual(n.summary(n.validate(json.dumps(doc).encode()))[0],'failure')
        doc['complete']=False;doc['campaigns'].update(complete=False,issues=['entry_limit'])
        self.assertEqual(n.summary(n.validate(json.dumps(doc).encode()))[0],'failure')
        doc['feedback']['records'].update(files=0,bytes=0,oldest_age_seconds=None)
        doc['complete']=True;doc['campaigns'].update(complete=True,issues=[])
        self.assertEqual(n.summary(n.validate(json.dumps(doc).encode()))[0],'warning')

    def test_retained_temporary_files_are_separate_and_visible(self):
        doc=report();doc['feedback']['records'].update(temporary_files=1,oldest_temporary_age_seconds=301)
        self.assertEqual(n.summary(n.validate(json.dumps(doc).encode()))[0],'warning')
        self.assertEqual(doc['feedback']['records']['files'],0)

    def test_unknown_and_legacy_queue_age_stays_unknown(self):
        doc=report();doc['complete']=False
        doc['campaigns'].update(spools=1,unknown_age=1,complete=False,issues=['queue_timestamp_unavailable'])
        self.assertEqual(n.summary(n.validate(json.dumps(doc).encode()))[0],'unknown')

    def test_failed_address_can_try_another_verified_ip_without_redirect_or_secret_leak(self):
        cfg=config();cfg['ips'].append('1.1.1.1')
        data=sink();data['ipdata'].append({'ip':'1.1.1.1'})
        with patch.object(n,'_fetch_one',side_effect=[n.TelemetryError('unavailable'),json.dumps(report()).encode()]) as get:
            value=n.fetch(data,cfg);self.assertTrue(value['complete']);self.assertEqual(get.call_count,2)
            self.assertEqual({call.args[2] for call in get.call_args_list},{'8.8.8.8','1.1.1.1'})
        with patch.object(n,'_fetch_one',side_effect=n.TelemetryError('authentication_failed')) as get:
            with self.assertRaises(n.TelemetryError) as err:n.fetch(data,cfg)
            self.assertEqual(get.call_count,1);self.assertNotIn('PRIVATE',str(err.exception))

class TestRealTLSTelemetry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cryptography import x509
        from cryptography.x509.oid import NameOID,ExtendedKeyUsageOID
        from cryptography.hazmat.primitives import hashes,serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        cls.temp=tempfile.TemporaryDirectory();cls.root=Path(cls.temp.name)
        now=datetime.now(timezone.utc);key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Owned telemetry fixture CA')])
        ca=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True).sign(key,hashes.SHA256()))
        leafkey=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        leaf=(x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'links.sender.example')]))
            .issuer_name(name).public_key(leafkey.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName('links.sender.example')]),critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False).sign(key,hashes.SHA256()))
        (cls.root/'ca.pem').write_bytes(ca.public_bytes(serialization.Encoding.PEM))
        (cls.root/'server.pem').write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
        (cls.root/'key.pem').write_bytes(leafkey.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.TraditionalOpenSSL,serialization.NoEncryption()))
        cls.context=ssl.create_default_context(cafile=str(cls.root/'ca.pem'))
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def serve(self,mode='ok'):
        requests=[]
        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version='HTTP/1.1'
            def log_message(self,*args):pass
            def do_GET(self):
                requests.append((self.path,self.headers.get('Authorization')))
                body=json.dumps(report()).encode()
                if mode=='redirect':
                    self.send_response(302);self.send_header('Location','https://untrusted.example/PRIVATE');self.send_header('Content-Length','0');self.end_headers();return
                if mode=='oversize':body=b' '* (n.MAX_RESPONSE+1)
                self.send_response(200);self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(body)));self.end_headers()
                try:
                    if mode=='slow':
                        self.wfile.write(body[:1]);self.wfile.flush();time.sleep(8)
                    else:self.wfile.write(body)
                except (BrokenPipeError,ConnectionResetError,ssl.SSLError):pass
        server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(str(self.root/'server.pem'),str(self.root/'key.pem'))
        server.socket=ctx.wrap_socket(server.socket,server_side=True)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        return server.server_address[1],requests
    def test_real_tls_pinned_ip_sni_and_bearer_header(self):
        port,requests=self.serve()
        body=n._fetch_one('links.sender.example',port,'127.0.0.1','PRIVATE-KEY',self.context)
        self.assertTrue(n.validate(body)['complete'])
        self.assertEqual(requests,[('/telemetry','Bearer PRIVATE-KEY')])
    def test_real_tls_hostname_validation_is_not_disabled(self):
        port,requests=self.serve()
        with self.assertRaises(n.TelemetryError):n._fetch_one('wrong.example',port,'127.0.0.1','PRIVATE-KEY',self.context)
        self.assertEqual(requests,[])
    def test_real_redirect_is_never_followed(self):
        port,requests=self.serve('redirect')
        with self.assertRaises(n.TelemetryError):n._fetch_one('links.sender.example',port,'127.0.0.1','PRIVATE-KEY',self.context)
        self.assertEqual(len(requests),1)
    def test_real_oversize_response_is_bounded(self):
        port,_=self.serve('oversize')
        with self.assertRaises(n.TelemetryError):n._fetch_one('links.sender.example',port,'127.0.0.1','PRIVATE-KEY',self.context)
    def test_real_slow_response_has_total_deadline(self):
        port,_=self.serve('slow');start=time.monotonic()
        with self.assertRaises(n.TelemetryError):n._fetch_one('links.sender.example',port,'127.0.0.1','PRIVATE-KEY',self.context)
        self.assertLess(time.monotonic()-start,7)
