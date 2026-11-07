"""Local SMTP/TLS, expiry, private-filter and writable-spool readiness."""
import os,smtplib,socket,ssl,sys,time
from dmarc_spool import database

class LocalSMTP(smtplib.SMTP):
    def _get_socket(self,host,port,timeout):
        return socket.create_connection(('127.0.0.1',port),timeout)

def main():
    try:
        host=os.environ['REPORTING_DOMAIN']
        with LocalSMTP(host,25,timeout=3) as client:
            client.ehlo('health.invalid')
            if 'starttls' not in client.esmtp_features:raise ValueError()
            client.starttls(context=ssl.create_default_context())
            cert=client.sock.getpeercert()
            if ssl.cert_time_to_seconds(cert['notAfter'])<time.time()+7*86400:raise ValueError()
            client.ehlo('health.invalid')
        with smtplib.SMTP('127.0.0.1',10025,timeout=3) as client:
            if client.ehlo('health.invalid')[0]!=250:raise ValueError()
        os.setgroups([]);os.setgid(1001);os.setuid(1001)
        with database('/state/spool.sqlite') as db:
            db.execute('begin immediate')
            try:
                db.execute("insert into recipients(address,enabled) values('__health_probe__',0)")
            finally:db.execute('rollback')
        print('Receiver SMTP/TLS and persistence ready')
        return 0
    except Exception:
        print('Receiver SMTP/TLS or persistence unavailable')
        return 1
if __name__=='__main__':raise SystemExit(main())
