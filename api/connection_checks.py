"""Bounded, pinned-TLS provider authentication checks. Never submits a message."""
import base64
import http.client
import ipaddress
import json
import smtplib
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

import dns.resolver

MESSAGES = {
    'postmark_authenticated':'Postmark accepted the saved SMTP login over STARTTLS. No email was sent. Sender approval, stream access and delivery still require a test email.',
    'ntfy_authenticated':'ntfy accepted the saved login. No notification was sent. Topic publishing and device delivery still require a test notification.',
    'authentication_failed':'The provider rejected the saved login. Check the username and password or access token.',
    'not_public':'The server must resolve only to public Internet addresses.',
    'dns_unavailable':'The server address could not be resolved. Try again later.',
    'tls_failed':'The server did not provide a valid encrypted connection.',
    'unsupported':'This server does not support the required authentication check.',
    'invalid_response':'The server returned an unexpected response; authentication was not verified.',
    'rate_limited':'The provider is rate limiting requests. Wait before trying again.',
    'unavailable':'The server could not complete the check. Try again later.',
}

class CheckError(ValueError):
    pass


def public_addresses(host):
    resolver=dns.resolver.Resolver();resolver.lifetime=3;resolver.timeout=2
    addresses=[]
    for family in ('A','AAAA'):
        try:addresses.extend(str(x) for x in resolver.resolve(host,family))
        except (dns.resolver.NoAnswer,dns.resolver.NXDOMAIN):continue
        except Exception:raise CheckError('dns_unavailable') from None
    if not addresses or len(addresses)>16:raise CheckError('dns_unavailable')
    for raw in addresses:
        ip=ipaddress.ip_address(raw)
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or
            (ip.version==6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or
             ip in ipaddress.ip_network('64:ff9b::/96') or ip in ipaddress.ip_network('64:ff9b:1::/48')))):
            raise CheckError('not_public')
    return list(dict.fromkeys(addresses))


def expire_socket(get_socket):
    def expire():
        sock=get_socket()
        if sock is not None:
            try:sock.shutdown(socket.SHUT_RDWR)
            except (OSError,ValueError):pass
    timer=threading.Timer(12,expire);timer.daemon=True;timer.start()
    return timer


def smtp_authenticate(config,secret):
    host=config['smtp_host']
    if host!='smtp.postmarkapp.com' or config['smtp_port']!=587 or config['tls']!='starttls':
        raise CheckError('unsupported')
    ip=public_addresses(host)[0]
    smtp=smtplib.SMTP(timeout=3,local_hostname='edcom-connection-check')
    timer=None
    try:
        smtp._host=host
        smtp.sock=socket.create_connection((ip,587),timeout=3)
        deadline=time.monotonic()+12
        timer=expire_socket(lambda:smtp.sock)
        if smtp.getreply()[0]!=220:raise CheckError('unavailable')
        smtp.ehlo()
        smtp.starttls(context=ssl.create_default_context())
        smtp.ehlo()
        smtp.login(config['username'],secret)
        if time.monotonic()>=deadline:raise CheckError('unavailable')
        # AUTH only: MAIL FROM, RCPT TO and DATA are never issued.
        return 'postmark_authenticated'
    except smtplib.SMTPAuthenticationError:raise CheckError('authentication_failed') from None
    except ssl.SSLError:raise CheckError('tls_failed') from None
    except smtplib.SMTPNotSupportedError:raise CheckError('unsupported') from None
    finally:
        if timer:timer.cancel()
        smtp.close()


def ntfy_authenticate(config,secret):
    parsed=urlsplit(config['server_url'])
    if (parsed.scheme!='https' or not parsed.hostname or parsed.port not in (None,443)
            or parsed.username is not None or parsed.password is not None
            or parsed.path not in ('','/') or parsed.query or parsed.fragment):
        raise CheckError('unsupported')
    host=parsed.hostname
    ip=public_addresses(host)[0]
    raw=tls=conn=response=timer=None
    try:
        context=ssl.create_default_context()
        raw=socket.create_connection((ip,443),timeout=3)
        tls=context.wrap_socket(raw,server_hostname=host)
        deadline=time.monotonic()+12
        timer=expire_socket(lambda:tls)
        conn=http.client.HTTPSConnection(host,443,timeout=3,context=context);conn.sock=tls
        auth='Bearer '+secret if config['auth_mode']=='token' else 'Basic '+base64.b64encode((config['username']+':'+secret).encode()).decode('ascii')
        conn.request('GET','/v1/account',headers={'Authorization':auth,'Accept':'application/json','Accept-Encoding':'identity'})
        response=conn.getresponse()
        if response.status in (401,403):raise CheckError('authentication_failed')
        if response.status==429:raise CheckError('rate_limited')
        if response.status in (404,405,501):raise CheckError('unsupported')
        if response.status!=200:raise CheckError('invalid_response')
        # No redirects and no proxy/environment inheritance. Never echo the
        # account response, which can contain personal information and tokens.
        if (response.getheader('Content-Encoding','identity')!='identity' or
            response.getheader('Content-Type','').split(';')[0].lower()!='application/json'):
            raise CheckError('invalid_response')
        length=response.getheader('Content-Length')
        if length is not None and (not length.isdecimal() or int(length)>65536):raise CheckError('invalid_response')
        body=response.read(65537)
        if time.monotonic()>=deadline:raise CheckError('unavailable')
        if len(body)>65536:raise CheckError('invalid_response')
        doc=json.loads(body)
        # /v1/account also returns 200 to anonymous visitors. Require an
        # authenticated identity; HTTP 200 alone is never success.
        if not isinstance(doc,dict) or not isinstance(doc.get('username'),str) or not doc['username']:
            raise CheckError('authentication_failed')
        if config['auth_mode']=='password' and doc['username']!=config['username']:
            raise CheckError('authentication_failed')
        return 'ntfy_authenticated'
    except ssl.SSLError:raise CheckError('tls_failed') from None
    finally:
        if timer:timer.cancel()
        if response:response.close()
        if conn:conn.close()
        if tls:tls.close()
        elif raw:raw.close()


def check_connection(provider,config,secret):
    try:
        if provider not in ('postmark','ntfy'):raise CheckError('unsupported')
        code=(smtp_authenticate if provider=='postmark' else ntfy_authenticate)(config,secret)
        return {'passed':True,'code':code,'message':MESSAGES[code],'message_sent':False}
    except CheckError as exc:
        code=str(exc) if str(exc) in MESSAGES else 'unavailable'
    except Exception:
        # Do not serialize provider prose, exceptions, account bodies or secrets.
        code='unavailable'
    return {'passed':False,'code':code,'message':MESSAGES[code],'message_sent':False}
