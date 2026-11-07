"""Bounded DMARC aggregate parsing. Reports are received claims, never delivery or consent commands."""
import gzip
import hashlib
import io
import ipaddress
import json
import re
import time
import zipfile
import zlib
from email.utils import parseaddr
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser

from defusedxml import ElementTree

MAX_ATTACHMENT = 8 * 1024 * 1024
MAX_XML = 8 * 1024 * 1024
MAX_MESSAGE = 12 * 1024 * 1024
MAX_RECORDS = 10000
NAMESPACES = ('', '{urn:ietf:params:xml:ns:dmarc-2.0}', '{urn:ietf:params:xml:ns:dmarc-1.0}', '{http://dmarc.org/dmarc-xml/0.1}')

class InvalidReport(ValueError):
    """Fixed safe code only; never includes mailbox content."""
    pass

def domain(value):
    if not isinstance(value,str) or value != value.strip() or len(value)>253:
        raise InvalidReport('invalid_domain')
    try:value=value.rstrip('.').encode('idna').decode('ascii').lower()
    except UnicodeError:raise InvalidReport('invalid_domain') from None
    labels=value.split('.')
    if value.replace('.','').isdigit() or len(labels)<2 or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',x) for x in labels):
        raise InvalidReport('invalid_domain')
    return value

def integer(text,maximum):
    if not isinstance(text,str) or not re.fullmatch(r'[0-9]{1,16}',text):
        raise InvalidReport('invalid_integer')
    value=int(text)
    if value>maximum:raise InvalidReport('integer_limit')
    return value

def parse_xml(payload, at=None):
    if not isinstance(payload,bytes) or not payload or len(payload)>MAX_XML:
        raise InvalidReport('xml_size')
    try:
        parser=ElementTree.iterparse(io.BytesIO(payload),events=('start','end'),
                                    forbid_dtd=True,forbid_entities=True,forbid_external=True)
        depth=0;elements=0
        for event,node in parser:
            if event=='start':
                depth+=1;elements+=1
                if depth>32 or elements>250000:raise InvalidReport('element_limit')
            else:depth-=1
        root=parser.root
    except InvalidReport:raise
    except Exception:raise InvalidReport('invalid_xml') from None
    ns=next((p for p in NAMESPACES if root.tag==p+'feedback'),None)
    if ns is None:raise InvalidReport('unsupported_report')
    if sum(1 for _ in root.iter())>250000:raise InvalidReport('element_limit')
    def nodes(parent,name):
        values=parent.findall(ns+name)
        if ns and ns!='{urn:ietf:params:xml:ns:dmarc-2.0}':values+=parent.findall(name)
        return values
    def one(parent,name,required=True):
        values=nodes(parent,name)
        if len(values)>1 or (required and not values):raise InvalidReport('missing_or_duplicate_field')
        return values[0] if values else None
    def text(parent,name,required=True,limit=512):
        item=one(parent,name,required)
        if item is None:return ''
        if list(item):raise InvalidReport('nested_text')
        value=(item.text or '').strip()
        if len(value)>limit or (required and not value):raise InvalidReport('invalid_text')
        return value
    metadata=one(root,'report_metadata')
    report_id=text(metadata,'report_id')
    warnings=[]
    reporter=text(metadata,'org_name',required=False,limit=256)
    if not reporter:
        contact=text(metadata,'email',limit=320)
        if (parseaddr(contact)[1]!=contact or contact.count('@')!=1
                or any(char.isspace() or ord(char)<32 for char in contact)):
            raise InvalidReport('invalid_reporter')
        domain(contact.rsplit('@',1)[-1])
        reporter=contact
        warnings.append('missing_org_name')
    period=one(metadata,'date_range')
    begin=integer(text(period,'begin'),4102444800)
    end=integer(text(period,'end'),4102444800)
    if end<begin or end-begin>31*86400 or end>(at if at is not None else time.time())+86400:
        raise InvalidReport('invalid_period')
    if end==begin:warnings.append('zero_length_period')
    published=one(root,'policy_published')
    policy_domain=domain(text(published,'domain'))
    p=text(published,'p')
    if p not in ('none','quarantine','reject'):raise InvalidReport('invalid_policy')
    rows=nodes(root,'record')
    if len(rows)>MAX_RECORDS:raise InvalidReport('record_limit')
    result=[]
    for record in rows:
        row=one(record,'row')
        try:source=str(ipaddress.ip_address(text(row,'source_ip',limit=64)))
        except ValueError:raise InvalidReport('invalid_source_ip') from None
        count=integer(text(row,'count'),10**12)
        if not count:raise InvalidReport('invalid_count')
        evaluation=one(row,'policy_evaluated')
        disposition=text(evaluation,'disposition')
        dkim=text(evaluation,'dkim')
        spf=text(evaluation,'spf')
        if disposition not in ('none','pass','quarantine','reject') or dkim not in ('pass','fail') or spf not in ('pass','fail'):
            raise InvalidReport('invalid_result')
        identifiers=one(record,'identifiers')
        header_from=domain(text(identifiers,'header_from'))
        if header_from!=policy_domain and not header_from.endswith('.'+policy_domain):
            raise InvalidReport('policy_domain_mismatch')
        result.append({'source_ip':source,'count':count,'disposition':disposition,
                       'dkim':dkim,'spf':spf,'header_from':header_from})
    errors=[(x.text or '').strip()[:512] for x in nodes(metadata,'error')][:10]
    if not result and not errors:raise InvalidReport('empty_report')
    result.sort(key=lambda x:json.dumps(x,sort_keys=True))
    total=sum(x['count'] for x in result)
    if total>10**15:raise InvalidReport('total_limit')
    data={'domain':policy_domain,'report_id':report_id,'reporter':reporter,
          'begin':begin,'end':end,'policy':p,'rows':result,'errors':errors,
          'total':total,'aligned':sum(x['count'] for x in result if x['dkim']=='pass' or x['spf']=='pass')}
    if warnings:data['warnings']=warnings
    canonical=json.dumps(data,sort_keys=True,separators=(',',':')).encode()
    data['content_hash']=hashlib.sha256(canonical).hexdigest()
    identity=[policy_domain,reporter,report_id,begin,end]
    data['report_key']=hashlib.sha256(json.dumps(identity,separators=(',',':')).encode()).hexdigest()
    return data

def unpack(payload):
    if not isinstance(payload,bytes) or not payload or len(payload)>MAX_ATTACHMENT:
        raise InvalidReport('attachment_size')
    if payload.startswith(bytes([31,139])):
        # Some real receivers append CRLF to gzip attachment bytes. Accept bounded
        # whitespace/zero padding after a verified stream, never arbitrary garbage.
        pending=payload;decoded=bytearray();members=0
        try:
            while pending.startswith(bytes([31,139])):
                members+=1
                if members>10:raise InvalidReport('gzip_member_limit')
                decoder=zlib.decompressobj(31)
                value=decoder.decompress(pending,MAX_XML-len(decoded)+1)
                decoded.extend(value)
                if len(decoded)>MAX_XML:raise InvalidReport('xml_size')
                if not decoder.eof:raise InvalidReport('invalid_gzip')
                pending=decoder.unused_data
            if len(pending)>1024 or pending.strip(bytes([0,9,10,13,32])):
                raise InvalidReport('invalid_gzip')
        except InvalidReport:raise
        except zlib.error:raise InvalidReport('invalid_gzip') from None
        return [bytes(decoded)]
    if payload.startswith(b'PK\x03\x04'):
        try:
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                members=archive.infolist()
                if len(members)>10:raise InvalidReport('archive_member_limit')
                result=[];total=0
                for member in members:
                    if member.is_dir():continue
                    if member.filename.startswith('/') or '\\' in member.filename or '..' in member.filename.split('/'):
                        raise InvalidReport('invalid_archive_path')
                    if member.flag_bits&1 or member.file_size>MAX_XML or member.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED):raise InvalidReport('invalid_archive_member')
                    if not member.filename.lower().endswith('.xml'):continue
                    with archive.open(member) as stream:xml=stream.read(MAX_XML+1)
                    total+=len(xml)
                    if len(xml)>MAX_XML or total>MAX_XML:raise InvalidReport('xml_size')
                    result.append(xml)
                if not result:raise InvalidReport('empty_archive')
                return result
        except InvalidReport:raise
        except Exception:raise InvalidReport('invalid_zip') from None
    return [payload]

def message_reports(raw, at=None):
    if not isinstance(raw,bytes) or len(raw)>MAX_MESSAGE:raise InvalidReport('message_size')
    created=0
    def bounded_message(*args,**kwargs):
        nonlocal created
        created+=1
        # FeedParser probes its factory once before constructing the MIME tree.
        if created>31:raise InvalidReport('mime_part_limit')
        return EmailMessage(*args,**kwargs)
    try:message=BytesParser(_class=bounded_message,policy=policy.default).parsebytes(raw)
    except InvalidReport:raise
    except Exception:raise InvalidReport('invalid_message') from None
    parts=[];pending=[message]
    while pending:
        part=pending.pop();parts.append(part)
        if len(parts)>30:raise InvalidReport('mime_part_limit')
        children=part.get_payload()
        if isinstance(children,list):
            if len(children)+len(pending)+len(parts)>30:raise InvalidReport('mime_part_limit')
            pending.extend(reversed(children))
    candidates=[]
    for part in parts:
        if part.is_multipart():continue
        name=(part.get_filename() or '').lower()
        if part.get_content_type() in ('text/xml','application/xml','application/gzip','application/zip','application/x-gzip') or name.endswith(('.xml','.xml.gz','.zip','.gz')):
            candidates.append(part)
    if not candidates or len(candidates)>10:raise InvalidReport('attachment_count')
    reports=[];decoded_bytes=0;record_count=0
    for part in candidates:
        payload=part.get_payload(decode=True)
        if not isinstance(payload,bytes):raise InvalidReport('invalid_attachment')
        for xml in unpack(payload):
            decoded_bytes+=len(xml)
            if decoded_bytes>MAX_XML:raise InvalidReport('message_xml_limit')
            report=parse_xml(xml,at);record_count+=len(report['rows'])
            if record_count>MAX_RECORDS:raise InvalidReport('message_record_limit')
            reports.append(report)
            if len(reports)>10:raise InvalidReport('report_count')
    return reports
