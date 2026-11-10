"""Bounded customer transports. Provider acceptance is not delivery or device read."""
import base64
import http.client
import json
import re
import smtplib
import socket
import ssl
import time
from urllib.parse import urlsplit
from .connection_checks import public_addresses,expire_socket,CheckError

class TransportError(ValueError):
    def __init__(self,code,uncertain=False,retryable=False,retry_after=0):
        super().__init__(code);self.code=code;self.uncertain=uncertain;self.retryable=retryable;self.retry_after=retry_after


def postmark_submit(config,secret,wire,sender,recipient):
    if config['smtp_host']!='smtp.postmarkapp.com' or config['smtp_port']!=587 or config['tls']!='starttls':
        raise TransportError('invalid_connection')
    smtp=None;timer=None;submitting=False
    try:
        ip=public_addresses(config['smtp_host'])[0]
        smtp=smtplib.SMTP(timeout=3,local_hostname='edcom-automation')
        smtp._host=config['smtp_host'];smtp.sock=socket.create_connection((ip,587),timeout=3)
        deadline=time.monotonic()+12;timer=expire_socket(lambda:smtp.sock)
        if smtp.getreply()[0]!=220:raise TransportError('provider_unavailable',retryable=True)
        smtp.ehlo();smtp.starttls(context=ssl.create_default_context());smtp.ehlo();smtp.login(config['username'],secret)
        if time.monotonic()>=deadline:raise TransportError('provider_unavailable',retryable=True)
        submitting=True
        refused=smtp.sendmail(sender,[recipient],wire)
        if refused:raise TransportError('recipient_rejected')
        return {'accepted':True,'delivery_confirmed':False}
    except TransportError:raise
    except CheckError as exc:raise TransportError('provider_dns_unavailable' if str(exc)=='dns_unavailable' else 'invalid_connection',retryable=str(exc)=='dns_unavailable') from None
    except smtplib.SMTPAuthenticationError:raise TransportError('authentication_failed') from None
    except smtplib.SMTPRecipientsRefused:raise TransportError('recipient_rejected') from None
    except smtplib.SMTPResponseException as exc:
        raise TransportError('provider_rejected',retryable=400<=exc.smtp_code<500) from None
    except (ssl.SSLError,smtplib.SMTPNotSupportedError):raise TransportError('tls_or_auth_unsupported') from None
    except Exception:
        raise TransportError('submission_uncertain' if submitting else 'provider_unavailable',uncertain=submitting,retryable=not submitting) from None
    finally:
        if timer:timer.cancel()
        if smtp:
            try:smtp.close()
            except OSError:pass


def ntfy_publish(config,secret,payload):
    parsed=urlsplit(config['server_url'])
    if parsed.scheme!='https' or not parsed.hostname or parsed.port not in (None,443) or parsed.path not in ('','/') or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise TransportError('invalid_connection')
    if (set(payload)-{'topic','title','message','priority','click'} or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',payload.get('topic',''))
        or type(payload.get('priority')) is not int or not 1<=payload['priority']<=5):
        raise TransportError('invalid_notification')
    body=json.dumps(payload,ensure_ascii=False).encode()
    if len(body)>8192:raise TransportError('notification_too_large')
    raw=tls=conn=response=timer=None;submitting=False
    try:
        host=parsed.hostname;ip=public_addresses(host)[0];context=ssl.create_default_context()
        raw=socket.create_connection((ip,443),timeout=3);tls=context.wrap_socket(raw,server_hostname=host)
        deadline=time.monotonic()+12;timer=expire_socket(lambda:tls)
        conn=http.client.HTTPSConnection(host,443,timeout=3,context=context);conn.sock=tls
        auth='Bearer '+secret if config['auth_mode']=='token' else 'Basic '+base64.b64encode((config['username']+':'+secret).encode()).decode('ascii')
        submitting=True
        conn.request('POST','/',body=body,headers={'Authorization':auth,'Content-Type':'application/json','Accept':'application/json','Accept-Encoding':'identity'})
        response=conn.getresponse()
        if response.status in (401,403):raise TransportError('authentication_failed')
        if response.status==429:
            retry=response.getheader('Retry-After','')
            delay=min(86400,int(retry)) if retry.isdecimal() and len(retry)<=8 else 300
            raise TransportError('rate_limited',retryable=True,retry_after=delay)
        if 300<=response.status<500:raise TransportError('provider_rejected')
        if response.status!=200:raise TransportError('submission_uncertain',uncertain=True)
        if (response.getheader('Content-Encoding','identity')!='identity' or response.getheader('Content-Type','').split(';')[0].lower()!='application/json'):
            raise TransportError('submission_uncertain',uncertain=True)
        length=response.getheader('Content-Length')
        if length is not None and (not length.isdecimal() or int(length)>65536):raise TransportError('submission_uncertain',uncertain=True)
        body=response.read(65537)
        if len(body)>65536 or time.monotonic()>=deadline:raise TransportError('submission_uncertain',uncertain=True)
        ack=json.loads(body)
        if (not isinstance(ack,dict) or ack.get('topic')!=payload['topic'] or ack.get('event')!='message'
            or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',ack.get('id',''))):
            raise TransportError('submission_uncertain',uncertain=True)
        return {'accepted':True,'provider_message_id':ack['id'],'device_receipt_confirmed':False}
    except TransportError:raise
    except CheckError as exc:raise TransportError('provider_dns_unavailable' if str(exc)=='dns_unavailable' else 'invalid_connection',retryable=str(exc)=='dns_unavailable') from None
    except Exception:
        raise TransportError('submission_uncertain' if submitting else 'provider_unavailable',uncertain=submitting,retryable=not submitting) from None
    finally:
        if timer:timer.cancel()
        if response:response.close()
        if conn:conn.close()
        if tls:tls.close()
        elif raw:raw.close()
