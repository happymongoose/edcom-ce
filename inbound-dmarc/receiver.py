"""Postfix pipe delivery and local Unix socketmap, with bounded protocol input."""
import os,socketserver,sys
from pathlib import Path
from dmarc_spool import database,known,accept,MAX_MESSAGE,UnknownRecipient
SPOOL=Path('/state/spool.sqlite')
SOCKET=Path('/run/edcom/recipients')

class Lookup(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(5)
        for _ in range(100):
            length=b''
            while True:
                try:char=self.rfile.read(1)
                except (TimeoutError,OSError):return
                if not char:return
                if char==b':':break
                if char not in b'0123456789' or len(length)>=4:return
                length+=char
            if not length:return
            size=int(length)
            if not 1<=size<=512:return
            query=self.rfile.read(size)
            if len(query)!=size or self.rfile.read(1)!=b',':return
            try:
                name,key=query.decode('ascii').split(' ',1)
                answer=b'OK 1' if name=='aliases' and known(SPOOL,key) else b'NOTFOUND '
            except Exception:answer=b'TEMP lookup unavailable'
            self.wfile.write(str(len(answer)).encode()+b':'+answer+b',')
            self.wfile.flush()

class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads=True
    request_queue_size=20

def serve():
    SOCKET.parent.mkdir(parents=True,exist_ok=True)
    if SOCKET.exists():SOCKET.unlink()
    with Server(str(SOCKET),Lookup) as server:
        os.chmod(SOCKET,0o666)
        server.serve_forever()

class Incoming:
    async def handle_RCPT(self,server,session,envelope,address,rcpt_options):
        if envelope.rcpt_tos:return '452 4.5.3 One reporting destination per message'
        try:
            if not known(SPOOL,address):return '550 5.1.1 Unknown reporting destination'
        except Exception:return '451 4.3.0 Reporting storage temporarily unavailable'
        envelope.rcpt_tos.append(address)
        return '250 2.1.5 Reporting destination accepted'

    async def handle_DATA(self,server,session,envelope):
        if len(envelope.rcpt_tos)!=1:return '451 4.3.0 Reporting destination unavailable'
        try:
            import asyncio
            ident=await asyncio.to_thread(accept,SPOOL,envelope.rcpt_tos[0],envelope.original_content)
            return '250 2.0.0 Stored report message '+str(ident)
        except Exception:return '451 4.3.0 Reporting storage temporarily unavailable'

def smtp():
    import signal,time
    from aiosmtpd.controller import Controller
    os.setgroups([]);os.setgid(1001);os.setuid(1001)
    controller=Controller(Incoming(),hostname='127.0.0.1',port=10025,ready_timeout=5,
        data_size_limit=MAX_MESSAGE,decode_data=False,enable_SMTPUTF8=False,timeout=60)
    controller.start()
    stopped=False
    def stop(signum,frame):
        nonlocal stopped
        stopped=True
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    while not stopped:time.sleep(.2)
    controller.stop()

if __name__=='__main__':
    if len(sys.argv)==2 and sys.argv[1]=='lookup':serve()
    elif len(sys.argv)==2 and sys.argv[1]=='smtp':smtp()
    else:raise SystemExit(64)
