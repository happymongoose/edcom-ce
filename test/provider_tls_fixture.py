"""Owned loopback TLS peers; never contacts a real provider."""
import base64,json,socket,ssl,tempfile,threading
from datetime import datetime,timedelta
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

class TLSPeer:
    def __init__(self,kind='smtp',mode='accepted'):
        self.kind=kind;self.mode=mode;self.commands=[];self.wire=None;self.payload=None;self.authorization=None;self.errors=[]
        self.temp=tempfile.TemporaryDirectory();root=Path(self.temp.name);key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Owned provider fixture')]);now=datetime.utcnow()
        cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=1)).add_extension(x509.SubjectAlternativeName([x509.DNSName('smtp.postmarkapp.com'),x509.DNSName('ntfy.sh')]),False).sign(key,hashes.SHA256()))
        self.cert=root/'cert.pem';self.cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM));private=root/'key.pem';private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.TraditionalOpenSSL,serialization.NoEncryption()));private.chmod(0o600)
        self.context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);self.context.load_cert_chain(self.cert,private)
        self.listener=socket.socket();self.listener.bind(('127.0.0.1',0));self.listener.listen(1);self.listener.settimeout(8)
        self.address=self.listener.getsockname();self.thread=threading.Thread(target=self.serve,daemon=True);self.thread.start()
    def serve(self):
        conn=None;stream=None
        try:
            conn,_=self.listener.accept();conn.settimeout(5)
            if self.kind=='ntfy':
                conn=self.context.wrap_socket(conn,server_side=True);stream=conn.makefile('rb')
                request=stream.readline().decode('ascii').strip();self.commands.append(request);headers={}
                while True:
                    line=stream.readline()
                    if line in (b'\r\n',b''):break
                    k,v=line.decode().split(':',1);headers[k.lower()]=v.strip()
                self.authorization=headers.get('authorization');self.payload=json.loads(stream.read(int(headers.get('content-length',0))))
                status=200 if self.mode=='accepted' else int(self.mode)
                body=json.dumps({'id':'ownedTLSMessage','event':'message','topic':self.payload['topic']}).encode()
                conn.sendall(('HTTP/1.1 '+str(status)+' fixture\r\nContent-Type: application/json\r\nContent-Length: '+str(len(body))+'\r\nConnection: close\r\n\r\n').encode()+body);return
            stream=conn.makefile('rb');conn.sendall(b'220 owned fixture\r\n');encrypted=False;authenticated=False
            while True:
                line=stream.readline()
                if not line:break
                command=line.decode('ascii').strip();self.commands.append(command.split(' ',1)[0]);verb=command.split(' ',1)[0].upper()
                if verb=='EHLO':conn.sendall(b'250-owned\r\n250-STARTTLS\r\n250 AUTH PLAIN\r\n')
                elif verb=='STARTTLS':
                    conn.sendall(b'220 TLS ready\r\n');stream.close();conn=self.context.wrap_socket(conn,server_side=True);stream=conn.makefile('rb');encrypted=True
                elif verb=='AUTH':
                    assert encrypted,'Credentials must never precede TLS'
                    auth=base64.b64decode(command.split(' ',2)[2]).split(b'\0');authenticated=auth[-2:]==[b'owned-key',b'owned-smtp-secret'];conn.sendall(b'235 authenticated\r\n' if authenticated else b'535 rejected\r\n')
                elif verb in ('MAIL','RCPT'):conn.sendall(b'250 accepted\r\n' if authenticated else b'530 authenticate first\r\n')
                elif verb=='DATA':
                    conn.sendall(b'354 data\r\n');parts=[]
                    while True:
                        part=stream.readline()
                        if part==b'.\r\n':break
                        if not part:raise RuntimeError('Incomplete fixture DATA')
                        parts.append(part[1:] if part.startswith(b'..') else part)
                    self.wire=b''.join(parts)
                    if self.mode=='disconnect_after_data':return
                    conn.sendall(b'250 accepted owned fixture\r\n')
                elif verb=='QUIT':conn.sendall(b'221 bye\r\n');return
                else:raise RuntimeError('Unexpected fixture SMTP verb')
        except Exception as exc:self.errors.append(type(exc).__name__)
        finally:
            if stream:stream.close()
            if conn:conn.close()
    def close(self):
        self.listener.close();self.thread.join(9);self.temp.cleanup()
    def connect(self,address,timeout=None):
        assert address==('8.8.8.8',587 if self.kind=='smtp' else 443)
        return socket.create_connection(self.address,timeout=timeout)
    def client_context(self):
        return ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
