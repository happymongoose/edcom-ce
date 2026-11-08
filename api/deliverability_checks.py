"""Bounded, read-only probes. No sending, delisting, consent or AI actions."""
import base64
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import socket
import ssl
import smtplib
import time

try:
    import dns.exception
    import dns.resolver
    import dns.reversename
    import dns.query
    import dns.message
    import dns.flags
    import dns.rcode
except ImportError:
    dns = None  # Read-only monitoring may be unavailable; authentication must still start.
from cryptography.hazmat.primitives.serialization import load_der_public_key
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from psycopg2 import sql
from . import native_telemetry,host_health,dmarc_managed

CONFIG = Path('/config/deliverability-monitoring.json')
ACCEPTANCE = Path('/config/deliverability-acceptance.json')
CADENCE = {'operations': 300, 'dns': 86400, 'blocklists': 3600}
GUIDANCE = {
 'spf': 'https://www.rfc-editor.org/rfc/rfc7208',
 'dkim': 'https://www.rfc-editor.org/rfc/rfc6376',
 'dmarc': 'https://support.google.com/mail/answer/81126',
 'spamhaus': 'https://check.spamhaus.org/',
 'spamcop': 'https://www.spamcop.net/bl.shtml',
 'spamhaus_setup': 'https://docs.spamhaus.com/datasets/docs/source/70-access-methods/data-query-service/000-intro.html',
}
STATES = {'pass','warning','failure','unknown','unavailable','not configured','stale','not applicable'}

def domain(value):
    if not isinstance(value,str) or len(value)>253 or value!=value.lower() or '.' not in value:
        raise ValueError('Invalid configured domain')
    if any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',part) for part in value.split('.')):
        raise ValueError('Invalid configured domain')
    try: ipaddress.ip_address(value)
    except ValueError: return value
    raise ValueError('An IP address is not a domain')

def validate(doc):
    if not isinstance(doc,dict) or set(doc)-{'format','enabled','owner_cid','ips','senders','tracking','spamhaus_dqs_key','spf_baselines','owned_domains','dkim_selectors','spamcop_enabled'}:
        raise ValueError('Unknown monitoring settings')
    if doc.get('format')!=1 or type(doc.get('enabled')) is not bool:
        raise ValueError('Invalid monitoring format')
    if not re.fullmatch(r'[A-Za-z0-9_-]{5,64}',doc.get('owner_cid','')):
        raise ValueError('Invalid monitoring owner')
    ips=doc.get('ips',[]);senders=doc.get('senders',[]);tracking=doc.get('tracking',[])
    if not (isinstance(ips,list) and 1<=len(ips)<=4 and len(set(ips))==len(ips)
            and isinstance(senders,list) and 1<=len(senders)<=4
            and isinstance(tracking,list) and len(tracking)<=4):
        raise ValueError('Monitoring asset bounds exceeded')
    for value in ips:
        if not ipaddress.ip_address(value).is_global:raise ValueError('Only verified public sender IPs are allowed')
    identities=set()
    for sender in senders:
        if not isinstance(sender,dict) or set(sender)!={'from_domain','mailfrom_domain','helo','selector','ip'}:
            raise ValueError('Invalid sender contract')
        for key in ('from_domain','mailfrom_domain','helo'):domain(sender[key])
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,63}',sender['selector']) or sender['ip'] not in ips:
            raise ValueError('Invalid selector or sender IP')
        key=(sender['from_domain'],sender['mailfrom_domain'],sender['ip'])
        if key in identities:raise ValueError('Duplicate sender contract')
        identities.add(key)
    for host in tracking:domain(host)
    owned=doc.get('owned_domains',sorted({s['from_domain'] for s in senders}))
    if not isinstance(owned,list) or not 1<=len(owned)<=4:raise ValueError('Invalid owned-domain scope')
    for host in owned:domain(host)
    hosts=tracking+[s[k] for s in senders for k in ('from_domain','mailfrom_domain','helo')]
    if any(not any(host==root or host.endswith('.'+root) for root in owned) for host in hosts):
        raise ValueError('Assets must belong to verified owned domains')
    selectors=doc.get('dkim_selectors',[])
    if not isinstance(selectors,list) or len(selectors)>8:raise ValueError('Too many signing selectors')
    for entry in selectors:
        if not isinstance(entry,dict) or set(entry)!={'domain','selector'}:raise ValueError('Invalid signing selector')
        domain(entry['domain'])
        if not any(entry['domain']==root or entry['domain'].endswith('.'+root) for root in owned) or not re.fullmatch(r'[A-Za-z0-9_-]{1,63}',entry['selector']):
            raise ValueError('Signing selector outside owned scope')
    baselines=doc.get('spf_baselines',{})
    known=set(owned)|{s['from_domain'] for s in senders}|{s['mailfrom_domain'] for s in senders}|{s['helo'] for s in senders}
    if not isinstance(baselines,dict) or set(baselines)-known or any(not isinstance(v,str) or len(v)>2048 or not v.startswith('v=spf1 ') for v in baselines.values()):
        raise ValueError('Invalid verified SPF baseline')
    key=doc.get('spamhaus_dqs_key','')
    if key and (not isinstance(key,str) or not re.fullmatch(r'[a-zA-Z0-9]{26}',key)):
        raise ValueError('Invalid DQS key')
    if 'spamcop_enabled' in doc and type(doc['spamcop_enabled']) is not bool:raise ValueError('Invalid SpamCop setting')
    return doc

def configuration(path=None):
    path=path or CONFIG
    if not path.exists():return None
    if path.is_symlink() or not path.is_file() or path.stat().st_size>16384:
        raise ValueError('Invalid monitoring configuration')
    return validate(json.loads(path.read_text()))

def public_configuration(config):
    return {k:v for k,v in config.items() if k!='spamhaus_dqs_key'}

def observation(key,asset,category,status,title,evidence=None,action='',owner='EDCOM operator',link=None):
    assert status in STATES
    return {'key':key,'asset':asset,'category':category,'status':status,
            'severity':'danger' if status=='failure' else 'success' if status=='pass' else 'warning',
            'title':title,'evidence':evidence or {},'recommendation':action,'responsible_party':owner,
            'guidance_url':GUIDANCE.get(link),'adapter_version':1}

class ProbeError(Exception): pass

class DNS:
    def __init__(self,budget=100,seconds=90):
        if dns is None:raise ProbeError("DNS monitoring dependency unavailable")
        self.resolver=dns.resolver.Resolver()
        self.resolver.timeout=1.5;self.resolver.lifetime=2
        self.budget=budget;self.deadline=time.monotonic()+seconds;self.cache={};self.publication_mismatch={}
    def records(self,name,kind):
        key=(name,kind)
        if key in self.cache:return self.cache[key]
        if self.budget<=0 or time.monotonic()>self.deadline:raise ProbeError('DNS budget exceeded')
        self.budget-=1
        try:
            rows=self.resolver.resolve(name,kind,lifetime=min(2,max(.05,self.deadline-time.monotonic())))
            values=[b''.join(x.strings).decode('utf-8','replace') if kind=='TXT' else str(x).rstrip('.') for x in rows]
            if len(values)>32 or any(len(x)>8192 for x in values):raise ProbeError('DNS response exceeds bounds')
        except (dns.resolver.NXDOMAIN,dns.resolver.NoAnswer):values=[]
        except (dns.exception.DNSException,OSError):raise ProbeError('DNS lookup unavailable') from None
        self.cache[key]=values
        return values

    def authoritative_spf(self,name,zone):
        servers=self.records(zone,'NS')
        if not servers or len(servers)>8:raise ProbeError('Authoritative server inventory unavailable')
        results={}
        for server in servers:
            addresses=self.records(server,'A')
            address=next((ip for ip in addresses if ipaddress.ip_address(ip).is_global),None)
            if address is None or self.budget<=0 or time.monotonic()>self.deadline:
                raise ProbeError('Authoritative DNS unavailable within bounds')
            self.budget-=1
            try:
                response=dns.query.udp(dns.message.make_query(name,'TXT'),address,timeout=min(1.5,max(.05,self.deadline-time.monotonic())))
                if not response.flags & dns.flags.AA or response.flags & dns.flags.TC or response.rcode() not in (dns.rcode.NOERROR,dns.rcode.NXDOMAIN):
                    raise ProbeError('Authoritative DNS reply cannot be verified')
                records=[b''.join(record.strings).decode('utf-8','replace')
                    for answer in response.answer if answer.rdtype==dns.rdatatype.TXT for record in answer]
                if len(records)>32 or any(len(record)>8192 for record in records):raise ProbeError('Authoritative response exceeds bounds')
                results[server]=[record for record in records if record.lower().startswith('v=spf1')]
            except (dns.exception.DNSException,OSError):raise ProbeError('Authoritative DNS lookup unavailable') from None
        return results

def tags(record):
    result={}
    for term in record.split(';'):
        if not term.strip():continue
        key,sep,value=term.strip().partition('=')
        if not sep or key.lower() in result:raise ValueError('Invalid or duplicate tag')
        result[key.lower()]=value.strip()
    return result

def spf_check(sender,lookup,identity='mailfrom'):
    name=sender['helo'] if identity=='helo' else sender['mailfrom_domain']
    key=('spf-helo:' if identity=='helo' else 'spf:')+name+':'+sender['ip']
    records=[x for x in lookup.records(name,'TXT') if x.lower().startswith('v=spf1')]
    if len(records)!=1:
        return observation(key,name,'dns','failure','SPF must have exactly one record',{'spf_record_count':len(records)},
                           'Ask the DNS owner to correct the existing SPF record; preserve authorised senders.',link='spf')
    import spf
    # A fresh evaluator owns RFC syntax, recursion, lookup/void limits and macros.
    # Its per-call cache is local to this separate monitor process.
    query=spf.query(i=sender['ip'],s='' if identity=='helo' else 'postmaster@'+name,h=sender['helo'],timeout=2,querytime=8)
    result,_,_=query.check(spf=records[0])
    broad_allow=any(term in ('all','+all') for term in records[0].split()[1:])
    status='failure' if broad_allow else 'pass' if result=='pass' else 'unknown' if result=='temperror' else 'failure'
    cached=getattr(lookup,'publication_mismatch',{}).get(name,False)
    if cached:status='warning'
    return observation(key,name,'dns',status,('SPF recursive cache differs from published permissions' if cached else 'SPF permits every sender' if broad_allow else 'SPF authorisation: '+result),
        {'record':records[0],'evaluation_result':result,'identity':identity,'known_outbound_ip':sender['ip'],'dns_mechanisms_evaluated':query.lookups,
         'void_lookups':query.void_lookups,'authorises_every_sender':broad_allow,'scope':'Configured test identity; not a fresh receiving-server result'},
        '' if status=='pass' else 'Authoritative permissions are correct; allow cached DNS to expire before making further edits.' if cached else 'DNS owner: investigate SPF authorisation, syntax and the ten-lookup budget.',link='spf')

def dkim_check(sender,lookup):
    name=sender['selector']+'._domainkey.'+sender['from_domain'];records=lookup.records(name,'TXT')
    key='dkim:'+name
    try:
        if len(records)!=1:raise ValueError()
        data=tags(records[0])
        if data.get('v','DKIM1').upper()!='DKIM1' or data.get('k','rsa')!='rsa':raise ValueError()
        public=load_der_public_key(base64.b64decode(data.get('p',''),validate=True))
        if not isinstance(public,RSAPublicKey) or public.key_size<1024:raise ValueError()
        bits=public.key_size;status='pass' if bits>=2048 else 'warning'
    except (ValueError,TypeError):
        return observation(key,name,'dns','failure','DKIM selector unavailable or invalid',
          {'record_count':len(records)},'Check the configured selector and public key with the DNS owner.',link='dkim')
    return observation(key,name,'dns',status,'DKIM public key available',{'key_bits':bits,
        'scope':'DNS availability only; signature validity requires a received message'},
        'Plan a 2048-bit signing-key rotation.' if bits<2048 else '',link='dkim')

def dmarc_check(sender,lookup):
    name='_dmarc.'+sender['from_domain']
    records=[x for x in lookup.records(name,'TXT') if x.upper().startswith('V=DMARC1')]
    try:
        if len(records)!=1:raise ValueError()
        data=tags(records[0])
        if data.get('v')!='DMARC1' or data.get('p') not in ('none','quarantine','reject'):raise ValueError()
        if data.get('adkim','r') not in ('r','s') or data.get('aspf','r') not in ('r','s'):raise ValueError()
        if 'pct' in data and (not data['pct'].isdigit() or not 0<=int(data['pct'])<=100):raise ValueError()
    except ValueError:
        return observation('dmarc:'+name,name,'dns','failure','DMARC record missing or invalid',
            {'record_count':len(records)},'DNS owner: review the DMARC record without blindly increasing enforcement.',link='dmarc')
    return observation('dmarc:'+name,name,'dns','warning' if data['p']=='none' else 'pass','DMARC policy published',
        {'policy':data['p'],'aggregate_reporting_configured':bool(data.get('rua')),
         'scope':'Published policy only; does not prove report access or received-message alignment'},
        'Review authentication evidence before changing policy.' if data['p']=='none' else '',link='dmarc')

def ptr_check(ip,senders,lookup):
    names=lookup.records(str(dns.reversename.from_address(ip)),'PTR')
    expected={s['helo'] for s in senders if s['ip']==ip}
    matched=[]
    for name in names[:4]:
        kind='AAAA' if ':' in ip else 'A'
        if ip in lookup.records(name,kind):matched.append(name)
    good=bool(expected & set(matched))
    return observation('ptr:'+ip,ip,'dns','pass' if good else 'failure','Reverse/forward DNS and SMTP identity',
        {'ptr_names':names,'forward_confirmed':matched,'expected_helo':sorted(expected)},
        '' if good else 'Ask the IP host/DNS owner to align PTR, forward DNS and the configured SMTP identity.')

def tls_check(host,ips,lookup,smtp=False):
    addresses=lookup.records(host,'A')+lookup.records(host,'AAAA')
    chosen=next((ip for ip in addresses if ip in ips and ipaddress.ip_address(ip).is_global),None)
    key=('smtp-tls:' if smtp else 'https-tls:')+host
    if chosen is None:
        return observation(key,host,'dns','failure','Endpoint address differs from the verified inventory',
            {'resolved_addresses':addresses},'Review the asset inventory and DNS before connecting.')
    context=ssl.create_default_context()
    try:
        if smtp:
            with smtplib.SMTP(timeout=3) as client:
                client.connect(chosen,25);client._host=host
                client.ehlo('monitor.edcom.invalid')
                if not client.has_extn('starttls'):raise smtplib.SMTPNotSupportedError('STARTTLS not offered')
                client.starttls(context=context);certificate=client.sock.getpeercert()
        else:
            with socket.create_connection((chosen,443),timeout=3) as raw:
                with context.wrap_socket(raw,server_hostname=host) as tls:certificate=tls.getpeercert()
        expiry=datetime.fromtimestamp(ssl.cert_time_to_seconds(certificate['notAfter']),timezone.utc)
        days=(expiry-datetime.now(timezone.utc)).days
    except smtplib.SMTPNotSupportedError:
        return observation(key,host,'dns','warning','SMTP listener does not offer STARTTLS',
            {'error_code':'starttls_not_offered','scope':'Inbound listener only; this is not an outbound transport result'},
            'Review SMTP listener TLS configuration separately from HTTPS management. No sender setting is changed by this check.')
    except ssl.SSLCertVerificationError:
        return observation(key,host,'dns','unavailable','Endpoint TLS certificate could not be verified',
            {'error_code':'certificate_validation_failed','scope':'Configured listener only'},
            'Check the certificate name, trust chain and renewal without bypassing verification.')
    except (OSError,ssl.SSLError,smtplib.SMTPException,KeyError,ValueError):
        return observation(key,host,'dns','unavailable','TLS endpoint could not be verified',{},
            'Check endpoint availability, STARTTLS where applicable, certificate name, chain and renewal.')
    return observation(key,host,'dns','warning' if days<21 else 'pass',
        'SMTP listener STARTTLS' if smtp else 'Tracking HTTPS certificate',
        {'certificate_expires_at':expiry.isoformat(),'days_remaining':days,'verified_ip':chosen,
         'scope':'Listener check; does not prove outbound TLS to every mailbox provider'},
        'Review certificate renewal before expiry.' if days<21 else '')

ZEN={'127.0.0.'+str(x) for x in (2,3,4,9,10,11,30)}
DBL={'127.0.1.'+str(x) for x in (2,4,5,6,102,103,104,105,106)}
def listing(codes,zone):
    allowed=ZEN if zone=='zen' else DBL
    if not codes:return 'pass'
    if any(code not in allowed for code in codes):return 'unavailable'
    return 'failure'

def blocklist_checks(config,lookup):
    key=config.get('spamhaus_dqs_key')
    assets=[('zen',ip) for ip in config['ips']]+[('dbl',d) for d in sorted(
        set(config['tracking'])|set(config.get('owned_domains',[]))|{s[k] for s in config['senders'] for k in ('from_domain','mailfrom_domain','helo')})]
    controls={}
    if key:
        for zone,positive,negative in [('zen','2.0.0.127','1.0.0.127'),('dbl','dbltest.com','example.com')]:
            try:
                prefix='.'+key+'.'+zone+'.dq.spamhaus.net'
                controls[zone]=(listing(lookup.records(positive+prefix,'A'),zone)=='failure'
                    and lookup.records(negative+prefix,'A')==[])
            except ProbeError:controls[zone]=False
    rows=[]
    for zone,asset in assets:
        if not key:
            status='not configured';evidence={'provider':'Spamhaus','dataset':zone,'queries_performed':False}
            title='Blocklist access not configured'
            action='Arrange suitable Spamhaus DQS access and install its key in protected server configuration.'
        elif not controls.get(zone):
            status='unavailable';evidence={'provider':'Spamhaus','dataset':zone,'known_controls_passed':False}
            title='Blocklist controls failed; listing status is unknown'
            action='Check the provider key, access terms, DNS resolver and service availability.'
        else:
            query=ipaddress.ip_address(asset).reverse_pointer.split('.in-addr.arpa')[0].split('.ip6.arpa')[0] if zone=='zen' else asset
            try:
                codes=lookup.records(query+'.'+key+'.'+zone+'.dq.spamhaus.net','A')
                status=listing(codes,zone);evidence={'provider':'Spamhaus','dataset':zone,'return_codes':codes,'known_controls_passed':True}
            except ProbeError:
                status='unavailable';evidence={'provider':'Spamhaus','dataset':zone,'known_controls_passed':True}
            title='Blocklist listing detected' if status=='failure' else 'No listing observed' if status=='pass' else 'Blocklist lookup unavailable'
            action='Investigate the cause and use the official provider review/removal process.' if status=='failure' else 'Retry using supported provider access.' if status=='unavailable' else ''
        rows.append(observation('spamhaus:'+zone+':'+asset,asset,'blocklists',status,title,evidence,action,link='spamhaus'))
    if config.get('spamcop_enabled'):rows.extend(spamcop_checks(config,lookup))
    return rows

def acceptance_check(config,path=None,now=None):
    now=now or datetime.now(timezone.utc);path=path or ACCEPTANCE
    if not path.exists():return observation('received-authentication','Owned acceptance','operations','not configured',
        'No controlled received-message receipt installed',{},'Record a fresh owner-authorised test receipt; do not schedule automatic test sends.')
    try:
        if path.is_symlink() or path.stat().st_size>16384:raise ValueError()
        doc=json.loads(path.read_text());checked=datetime.fromisoformat(doc['checked_at'])
        if doc.get('format')!=1 or doc.get('owner_cid')!=config['owner_cid'] or checked.tzinfo is None or checked>now:raise ValueError()
        sender=doc['sender']
        if sender not in config['senders']:raise ValueError()
        results=doc['results']
        if set(results)!={'spf','dkim','dmarc'} or any(v not in ('pass','fail','softfail','none','temperror','permerror','neutral') for v in results.values()):raise ValueError()
        status='stale' if (now-checked).total_seconds()>7*86400 else 'pass' if all(v=='pass' for v in results.values()) else 'failure'
        return observation('received-authentication',sender['from_domain'],'operations',status,'Latest controlled received-message authentication',
            {'checked_at':checked.isoformat(),'results':results,'scope':'One owned mailbox provider and message only'},
            '' if status=='pass' else 'Investigate the recorded receiver result and DNS caching; repeat an explicitly authorised test after changes settle.')
    except (ValueError,KeyError,TypeError,OSError):
        return observation('received-authentication','Owned acceptance','operations','unknown','Controlled receipt could not be validated',{},
            'Check the protected, sanitised receipt file.')

def operational_checks(db,config):
    owner=config['owner_cid'];sinks=list(db.execute('select id,data from sinks where cid=%s',owner))
    native=[(sid,data) for sid,data in sinks if data.get('url')]
    actual=sorted({d.get('ip') for _,data in native for d in data.get('ipdata',[]) if d.get('ip')})
    rows=[observation('inventory','Native Velocity','operations','pass' if actual==sorted(config['ips']) else 'failure',
        'Configured native outbound inventory',{'observed_ips':actual,'expected_ips':sorted(config['ips']),'native_servers':len(native)},
        '' if actual==sorted(config['ips']) else 'Review server configuration and the verified monitoring inventory.')]
    signing=db.single('select data from dkimentries where cid=%s limit 1',owner) or {}
    configured=set(signing.get('entries',{}))
    monitored={s['from_domain'] for s in config['senders']}|{s['domain'] for s in config.get('dkim_selectors',[])}
    missing=sorted(monitored-configured);uncovered=sorted(configured-monitored)
    rows.append(observation('signing-inventory','EDCOM DKIM','operations','failure' if missing else 'warning' if uncovered else 'pass',
        'Configured signing-domain monitoring coverage',
        {'configured_domains':sorted(configured),'monitored_domains':sorted(monitored),'missing_from_signer':missing,'outside_current_monitoring_scope':uncovered},
        'Review additional configured signing domains and verify their purpose before extending monitored assets.' if missing or uncovered else ''))
    ids=[sid for sid,_ in native]
    feedback=list(db.execute("""select status,count(*),min(created_at) from native_feedback_batches
        where sink_id=any(%s) and status<>'applied' group by status""",ids))
    now=datetime.now(timezone.utc)
    groups={status:count for status,count,_ in feedback}
    stuck=sum(count for status,count,earliest in feedback if status in ('pending','processing') and (now-earliest).total_seconds()>300)
    held=groups.get('held',0)
    rows.append(observation('feedback','Native Velocity','operations','failure' if stuck else 'warning' if held else 'pass',
        'Durable feedback receiver health',{'counts':groups,'older_than_five_minutes':stuck},
        'Review held/abandoned evidence without blindly replaying uncertain events.' if stuck or held else ''))
    admissions={status:count for status,count in db.execute("""select status,count(*) from delivery_admissions
        where sink_id=any(%s) and status in ('admitted','unknown') and created_at<now()-interval '5 minutes' group by status""",ids)}
    ambiguous=admissions.get('admitted',0)+admissions.get('unknown',0)
    rows.append(observation('admissions','Native Velocity','operations','warning' if ambiguous else 'pass',
        'Delivery admission reconciliation',{'older_than_five_minutes':admissions},
        'Reconcile uncertain outcomes; never resend solely because an acknowledgement is missing.' if ambiguous else ''))
    customers=[cid for cid, in db.execute('select id from companies where cid=%s or id=%s order by id limit 101',owner,owner)]
    if len(customers)>100:raise ProbeError('Contact-partition monitoring bound exceeded')
    mismatches=0;active=0;partitions=0
    from . import automations
    for cid in customers:
        table=sql.Identifier('contacts','contacts_'+cid)
        if not db.single('select to_regclass(%s)',table.as_string(db.conn)):continue
        partitions+=1;conditions=[];missing=[]
        for prop,column in [('Unsubscribed','unsubscribed'),('Complained','complained'),('Bounced','bounced')]:
            truth=sql.SQL("coalesce((nullif(c.props->{}->>0,''))::boolean,false)").format(sql.Literal(prop))
            conditions.append(truth)
            missing.append(sql.SQL('(u.{} and not ({}))').format(sql.Identifier(column),truth))
        mismatches+=db.single(sql.SQL('select count(*) from {} c join unsublogs u on u.cid=%s and u.email=lower(c.email) where {}').format(table,sql.SQL(' or ').join(missing)),cid)
        conditions.append(sql.SQL("coalesce((nullif(c.props->'Soft Bounced'->>0,''))::boolean,false)"))
        conditions.append(sql.SQL('coalesce(u.unsubscribed or u.complained or u.bounced,false)'))
        twin_predicates=[sql.SQL("coalesce((nullif(twin.props->{}->>0,''))::boolean,false)").format(sql.Literal(prop))
            for prop in ('Unsubscribed','Complained','Bounced','Soft Bounced')]
        conditions.append(sql.SQL('exists(select 1 from {} twin where lower(twin.email)=lower(c.email) and ({}))')
            .format(table,sql.SQL(' or ').join(twin_predicates)))
        active+=db.single(sql.SQL("""select count(*) from automation_enrolments e join {} c on c.contact_id=e.contact_id
            left join unsublogs u on u.cid=e.cid and u.email=lower(c.email) where e.cid=%s
            and coalesce(e.data->>'status','')<>all(%s) and ({})""").format(table,sql.SQL(' or ').join(conditions)),
            cid,list(automations.TERMINAL_ENROLMENT_STATUSES))
    rows.append(observation('suppression','EDCOM contacts','operations','failure' if mismatches or active else 'pass',
        'Retained suppression and automation consistency',{'partitions_checked':partitions,'profile_mismatches':mismatches,'active_blocked_enrolments':active},
        'Investigate the exact affected scope; monitoring never clears consent or repairs records automatically.' if mismatches or active else ''))
    if not native:
        rows.append(observation('sender-queue','Native Velocity','operations','not configured',
            'Native sender telemetry is not configured',{},
            'Configure an owned native sender and its restricted HTTPS management endpoint.'))
    if len(native)>4:
        rows.append(observation('sender-queue','Native Velocity','operations','unknown',
            'Native sender telemetry inventory exceeds its bound',{'native_servers':len(native)},
            'Review the configured native inventory; no telemetry requests were made.'))
    for sid, data in (native if len(native)<=4 else []):
        try:
            report=native_telemetry.fetch(data,config)
            status,title=native_telemetry.summary(report)
            rows.append(observation('sender-queue:'+sid,'Native Velocity','operations',status,title,
                {'scope':'Campaign spools after audience download, current recipient connection waits and durable feedback. Connection wait ages start at the latest request and reset after retry/restart; total per-recipient delivery age is not fully covered.',
                 'sender_observed_at':report['observed_at'],'complete':report['complete'],
                 'connection_waits':report.get('connection_waits'),
                 'campaigns':report['campaigns'],'feedback':report['feedback']},
                'Review exact retained work, pauses and rate limits; never replay or clear records solely because of age.' if status!='pass' else ''))
        except native_telemetry.TelemetryError as error:
            status={'not_configured':'not configured','unsupported':'not configured',
                    'stale':'stale','clock_skew':'unknown','invalid_response':'unknown',
                    'authentication_failed':'failure','unavailable':'unavailable'}.get(error.code,'unknown')
            rows.append(observation('sender-queue:'+sid,'Native Velocity','operations',status,
                'Native sender telemetry could not be verified',{'reason':error.code},
                'Check the supported sender release, restricted management TLS, configured identity and credentials. Missing telemetry is not an empty queue.'))
    rows.append(observation('provider-feedback','Mailbox providers','operations','not configured','Provider complaint-loop enrolments unverified',{},
        'Establish eligible provider enrolments and trusted feedback identities. Do not fabricate live complaints.'))
    rows.extend(host_health.observations(db,owner,observation))
    rows.extend(dmarc_managed.observations(db,owner,observation))
    rows.append(acceptance_check(config))
    return rows

def collect(config,groups):
    lookup=DNS();rows=[]
    def probe(key,asset,fn):
        try:rows.append(fn())
        except Exception:
            # Provider prose, secrets and recipient data must not reach reports.
            rows.append(observation(key,asset,'dns','unknown','Check could not be completed',{},
                'Retry and review bounded server diagnostics; this result is not a pass.'))
    if 'dns' in groups or ('operations' in groups and Path('/config/dkim-rotation.json').is_file()):
        def rotation():
            from . import dkim_rotation
            row=dkim_rotation.observation(config,lookup,observation)
            return row or observation('dkim-rotation','Email signing upgrade','dns','not applicable','No signing-key change is staged',{})
        probe('dkim-rotation','Email signing upgrade',rotation)
    if 'dns' in groups:
        for host,expected in config.get('spf_baselines',{}).items():
            def baseline(host=host,expected=expected):
                observed=[r for r in lookup.records(host,'TXT') if r.lower().startswith('v=spf1')]
                owned=config.get('owned_domains',[s['from_domain'] for s in config['senders']])
                zone=max((root for root in owned if host==root or host.endswith('.'+root)),key=len)
                authority=lookup.authoritative_spf(host,zone)
                published=all(records==[expected] for records in authority.values())
                cached=published and observed!=[expected]
                lookup.publication_mismatch[host]=cached
                good=published and observed==[expected]
                return observation('spf-baseline:'+host,host,'dns','pass' if good else 'warning' if cached else 'failure',
                    'DNS cache propagation pending' if cached else 'Verified SPF permissions baseline',
                    {'expected_record':expected,'recursive_records':observed,'authoritative_records':authority,'all_authoritative_correct':published},
                    '' if good else 'Authoritative records are correct; wait for recursive caches to expire. Do not repeatedly edit DNS.' if cached else 'DNS owner: compare authoritative values with the approved sending permissions.',link='spf')
            probe('spf-baseline:'+host,host,baseline)
        for sender in config['senders']:
            for prefix,asset,fn in [
                ('spf:'+sender['mailfrom_domain']+':'+sender['ip'],sender['mailfrom_domain'],lambda s=sender:spf_check(s,lookup)),
                ('dkim:'+sender['selector']+'._domainkey.'+sender['from_domain'],sender['from_domain'],lambda s=sender:dkim_check(s,lookup)),
                ('dmarc:_dmarc.'+sender['from_domain'],sender['from_domain'],lambda s=sender:dmarc_check(s,lookup))]:
                probe(prefix,asset,fn)
        for sender in config['senders']:
            probe('spf-helo:'+sender['helo']+':'+sender['ip'],sender['helo'],lambda s=sender:spf_check(s,lookup,'helo'))
        for entry in config.get('dkim_selectors',[]):
            probe('dkim:'+entry['selector']+'._domainkey.'+entry['domain'],entry['domain'],
                lambda e=entry:dkim_check({'selector':e['selector'],'from_domain':e['domain']},lookup))
        for ip in config['ips']:probe('ptr:'+ip,ip,lambda ip=ip:ptr_check(ip,config['senders'],lookup))
        for host in config['tracking']:probe('https-tls:'+host,host,lambda host=host:tls_check(host,config['ips'],lookup))
        for host in sorted({s['helo'] for s in config['senders']}):probe('smtp-tls:'+host,host,lambda host=host:tls_check(host,config['ips'],lookup,True))
    if 'blocklists' in groups:rows.extend(blocklist_checks(config,lookup))
    if 'operations' in groups:
        from .shared.db import open_db
        try:
            with open_db() as db:
                with db.transaction():
                    db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                    db.execute("SET LOCAL statement_timeout='5s'")
                    rows.extend(operational_checks(db,config))
                    rows.append(observation('operations-health','EDCOM/Velocity','operations','pass','Read-only operational audit completed',{'scope':'Collection health, separate from findings'}))
        except Exception:
            rows.append(observation('operations-health','EDCOM/Velocity','operations','unknown','Operational audit unavailable',{},
                'Review the bounded read-only audit; no delivery or contact changes were attempted.'))
    if 'operations' in groups:
        try:
            from . import delivery_delays
            from .shared.db import open_db
            with open_db() as db:
                with db.transaction():
                    db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                    db.execute("SET LOCAL statement_timeout='5s'")
                    delays=delivery_delays.collect(db,config['owner_cid'])
            rows.append(observation('transactional-delays','Transactional mail','operations',delivery_delays.status(delays),
                'Transactional queue and recorded result delays',delays,
                'Check workers, rate limits and recipient-provider deferrals. Reconcile recorded outcomes before considering any retry; monitoring never resends messages.'))
        except Exception:
            rows.append(observation('transactional-delays','Transactional mail','operations','unavailable',
                'Transactional delay evidence could not be collected',{},'Check bounded read-only collection. Missing evidence does not establish an empty queue.'))
    if 'operations' in groups:
        try:
            from .delivery_trends import collect as delivery_trends
            with open_db() as db:
                with db.transaction():
                    db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                    db.execute("SET LOCAL statement_timeout='5s'")
                    trends=delivery_trends(db,config['owner_cid'])
            mentions=sum(x['current'] for x in trends['blocklist_references'])
            rows.append(observation('delivery-trends','Recorded delivery feedback','operations',
                'unknown' if not trends['complete'] else 'warning' if mentions else 'unknown' if not trends['rows'] else 'warning' if any(x['current']['permanent'] for x in trends['rows']) else 'pass',
                'Delivery feedback trends and blocklist references',trends,
                'Review recorded delivery errors and the official blocklist checker; a reference does not independently confirm a current listing.' if mentions else 'Compare recorded feedback between windows; missing data does not establish successful delivery.'))
        except Exception:
            rows.append(observation('delivery-trends','Recorded delivery feedback','operations','unavailable',
                'Delivery trends could not be collected',{},'Review bounded statistics collection; other operational checks remain independent.'))
    return {row['key']:row for row in rows}.values()


def spamcop_checks(config,lookup):
    try:
        controls=(lookup.records('2.0.0.127.bl.spamcop.net','A')==['127.0.0.2'] and lookup.records('1.0.0.127.bl.spamcop.net','A')==[])
    except ProbeError:controls=False
    rows=[]
    for asset in config['ips']:
        ip=ipaddress.ip_address(asset)
        evidence={'provider':'SpamCop','known_controls_passed':controls,'queries_performed':False}
        if ip.version!=4:status='not applicable';title='SpamCop IPv6 checks are not supported'
        elif not controls:status='unavailable';title='SpamCop control checks failed; listing status is unknown'
        else:
            try:
                codes=lookup.records('.'.join(reversed(asset.split('.')))+'.bl.spamcop.net','A')
                status='pass' if not codes else 'failure' if set(codes)=={'127.0.0.2'} else 'unavailable'
                evidence.update(return_codes=codes,queries_performed=True)
            except ProbeError:status='unavailable'
            title='SpamCop listing detected' if status=='failure' else 'No SpamCop listing observed' if status=='pass' else 'SpamCop lookup could not be verified'
        rows.append(observation('spamcop:'+asset,asset,'blocklists',status,title,evidence,
            'Review the provider result and official guidance. This check does not establish Spamhaus status or Inbox placement.' if status!='pass' else '',link='spamcop'))
    return rows
