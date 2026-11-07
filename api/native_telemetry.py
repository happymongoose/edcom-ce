"""Authenticated, pinned-TLS, read-only native aggregate telemetry.

No public URL overrides, redirects, cookies, recipient identifiers or payloads.
Campaign ages cover persisted list spools after audience download, not every
individual direct-send request or a recipient-server delivery ledger.
"""
from datetime import datetime, timezone
import http.client
import ipaddress
import json
import math
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

MAX_RESPONSE = 16384
ISSUES = {'cancelled','scan_timeout','entry_limit','directory_unavailable',
          'unexpected_entry','changed_during_scan','clock_or_timestamp_invalid',
          'size_limit','state_unavailable','queue_timestamp_unavailable','runtime_busy'}

class TelemetryError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)

def target(sink, config):
    url = sink.get('url')
    if not isinstance(url, str) or len(url) > 2048:
        raise TelemetryError('not_configured')
    try:
        parsed = urlsplit(url)
        port = parsed.port or 443
    except ValueError:
        raise TelemetryError('not_configured') from None
    allowed = set(config.get('tracking', []))
    allowed.update(s['helo'] for s in config.get('senders', []))
    if (parsed.scheme != 'https' or parsed.hostname not in allowed or port not in (443,8443)
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in ('','/')):
        raise TelemetryError('not_configured')
    configured = set(config['ips'])
    ips = sorted({x.get('ip') for x in sink.get('ipdata', []) if isinstance(x,dict)
                  and x.get('ip') in configured})
    if not ips or len(ips)>4 or any(not ipaddress.ip_address(ip).is_global for ip in ips):
        raise TelemetryError('not_configured')
    key = sink.get('accesskey')
    if (not isinstance(key,str) or not 1<=len(key)<=512
            or any(not 33<=ord(char)<=126 for char in key)):
        raise TelemetryError('not_configured')
    return parsed.hostname, port, ips, key

def _fetch_one(host, port, ip, key, context=None):
    deadline=time.monotonic()+5
    context=context or ssl.create_default_context()
    raw=tls=conn=response=timer=None
    try:
        raw=socket.create_connection((ip,port),timeout=3)
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TelemetryError('unavailable')
        raw.settimeout(remaining)
        tls=context.wrap_socket(raw,server_hostname=host)
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TelemetryError('unavailable')
        def expire():
            try:tls.shutdown(socket.SHUT_RDWR)
            except (OSError,ValueError):pass
        timer=threading.Timer(remaining,expire);timer.daemon=True;timer.start()
        conn=http.client.HTTPSConnection(host,port,timeout=remaining,context=context)
        conn.sock=tls
        conn.request('GET','/telemetry',headers={
            'Authorization':'Bearer '+key,'Accept':'application/json',
            'Accept-Encoding':'identity'})
        response=conn.getresponse()
        if response.status in (400,404,405):raise TelemetryError('unsupported')
        if response.status in (401,403):raise TelemetryError('authentication_failed')
        if response.status!=200:raise TelemetryError('unavailable')
        if (response.getheader('Content-Encoding','identity')!='identity'
                or response.getheader('Content-Type','').split(';')[0].lower()!='application/json'):
            raise TelemetryError('invalid_response')
        length=response.getheader('Content-Length')
        if length is not None and (not length.isdecimal() or int(length)>MAX_RESPONSE):
            raise TelemetryError('invalid_response')
        body=response.read(MAX_RESPONSE+1)
        if time.monotonic()>=deadline:raise TelemetryError('unavailable')
        if len(body)>MAX_RESPONSE or (length is not None and len(body)!=int(length)):
            raise TelemetryError('invalid_response')
        return body
    except TelemetryError:
        raise
    except Exception:
        # Exceptions can contain URLs, certificate/provider prose or credentials.
        raise TelemetryError('unavailable') from None
    finally:
        if timer is not None:timer.cancel()
        if response is not None:response.close()
        if conn is not None:conn.close()
        if tls is not None:tls.close()
        elif raw is not None:raw.close()

def _number(value, maximum=(1<<53)-1):
    return type(value) in (int,float) and math.isfinite(value) and 0<=value<=maximum

def _integer(value, maximum=1000000000):
    return type(value) is int and 0<=value<=maximum

def _issues(doc):
    return (type(doc.get('complete')) is bool and isinstance(doc.get('issues'),list)
            and len(doc['issues'])<=len(ISSUES)
            and all(isinstance(x,str) and x in ISSUES for x in doc['issues'])
            and len(doc['issues'])==len(set(doc['issues']))
            and (not doc['complete'] or not doc['issues']))

def validate(body, at=None):
    try:
        if not isinstance(body,bytes) or len(body)>MAX_RESPONSE:raise ValueError()
        def unique(pairs):
            result={}
            for key,value in pairs:
                if key in result:raise ValueError()
                result[key]=value
            return result
        doc=json.loads(body.decode('utf-8'),object_pairs_hook=unique)
        if not isinstance(doc,dict) or set(doc)!={'format','scope','observed_at','campaigns','feedback','complete'}:raise ValueError()
        if type(doc['format']) is not int or doc['format']!=1 or doc['scope']!='campaign_spools_and_feedback':raise ValueError()
        stamp=doc['observed_at']
        if not isinstance(stamp,str) or len(stamp)>40:raise ValueError()
        observed=datetime.fromisoformat(stamp.replace('Z','+00:00'))
        if observed.tzinfo is None:raise ValueError()
        at=at or datetime.now(timezone.utc)
        age=(at-observed).total_seconds()
        if age < -30:raise TelemetryError('clock_skew')
        if age>120:raise TelemetryError('stale')
        campaigns=doc['campaigns']
        if not isinstance(campaigns,dict) or set(campaigns)!={'spools','active','unknown_age','oldest_age_seconds','complete','issues'}:raise ValueError()
        if (not _integer(campaigns['spools']) or not _integer(campaigns['unknown_age'])
                or campaigns['unknown_age']>campaigns['spools']
                or (campaigns['active'] is not None and not _integer(campaigns['active']))
                or not _issues(campaigns)):raise ValueError()
        oldest=campaigns['oldest_age_seconds']
        if oldest is not None and not _number(oldest):raise ValueError()
        if campaigns['spools']==0 and oldest is not None:raise ValueError()
        if campaigns['complete'] and (campaigns['unknown_age'] or campaigns['active'] is None):raise ValueError()
        if campaigns['complete'] and campaigns['spools']>0 and oldest is None:raise ValueError()
        feedback=doc['feedback']
        if not isinstance(feedback,dict) or set(feedback)!={'records','batches','held'}:raise ValueError()
        for part in feedback.values():
            if not isinstance(part,dict) or set(part)!={'files','bytes','oldest_age_seconds','temporary_files','oldest_temporary_age_seconds','complete','issues'}:raise ValueError()
            if (not _integer(part['files']) or not _integer(part['temporary_files'])
                    or not _integer(part['bytes'],(1<<53)-1) or not _issues(part)):raise ValueError()
            for count_key,age_key in [('files','oldest_age_seconds'),('temporary_files','oldest_temporary_age_seconds')]:
                value=part[age_key]
                if value is not None and not _number(value):raise ValueError()
                if part[count_key]==0 and value is not None:raise ValueError()
                if part['complete'] and part[count_key]>0 and value is None:raise ValueError()
        complete=campaigns['complete'] and all(v['complete'] for v in feedback.values())
        if type(doc['complete']) is not bool or doc['complete']!=complete:raise ValueError()
        return doc
    except TelemetryError:
        raise
    except Exception:
        raise TelemetryError('invalid_response') from None

def fetch(sink,config,at=None):
    host,port,ips,key=target(sink,config)
    error=None
    for ip in ips:
        try:return validate(_fetch_one(host,port,ip,key),at)
        except TelemetryError as exc:
            error=exc
            if exc.code!='unavailable':raise
    raise error or TelemetryError('unavailable')

def summary(report):
    campaigns=report['campaigns'];feedback=report['feedback']
    for part in ('records','batches'):
        data=feedback[part]
        if (data['oldest_age_seconds'] or 0)>300:
            return 'failure','Sender feedback acknowledgement is overdue'
    if not report['complete']:return 'unknown','Sender telemetry is incomplete'
    if feedback['held']['files']:
        return 'warning','Sender feedback is held for review'
    for data in feedback.values():
        if (data['oldest_temporary_age_seconds'] or 0)>300:
            return 'warning','Sender has retained temporary feedback files'
    if (campaigns['oldest_age_seconds'] or 0)>3600:
        return 'warning','Sender has retained campaign work over one hour old'
    return 'pass','Native sender campaign and feedback telemetry'
