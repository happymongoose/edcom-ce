import gzip,io,zipfile
from email.message import EmailMessage
import pytest
from api import dmarc_parser as p

AT=1794000000
def xml(namespace='',rows=None):
    rows=rows or [('192.0.2.1',3,'pass','fail'),('2001:db8::1',2,'fail','fail')]
    body=''.join('<record><row><source_ip>%s</source_ip><count>%s</count><policy_evaluated><disposition>none</disposition><dkim>%s</dkim><spf>%s</spf></policy_evaluated></row><identifiers><header_from>example.test</header_from></identifiers></record>'%row for row in rows)
    return ('<feedback'+(' xmlns="'+namespace+'"' if namespace else '')+'><report_metadata><org_name>Owned fixture</org_name><report_id>fixture-1</report_id><date_range><begin>1793800000</begin><end>1793886400</end></date_range></report_metadata><policy_published><domain>example.test</domain><p>reject</p></policy_published>'+body+'</feedback>').encode()
def zipped(payload,name='report.xml',compression=zipfile.ZIP_DEFLATED):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',compression=compression) as z:z.writestr(name,payload)
    return out.getvalue()
def mail(payload,name='report.xml'):
    m=EmailMessage();m['From']='fixture@example.test';m['To']='dmarc@example.test';m['Subject']='Owned test report';m.set_content('Synthetic acceptance only')
    m.add_attachment(payload,maintype='application',subtype='octet-stream',filename=name)
    return m.as_bytes()

@pytest.mark.parametrize('ns',['','urn:ietf:params:xml:ns:dmarc-2.0','urn:ietf:params:xml:ns:dmarc-1.0','http://dmarc.org/dmarc-xml/0.1'])
def test_namespace_counts_and_alignment(ns):
    report=p.parse_xml(xml(ns),AT)
    assert report['domain']=='example.test'
    assert (report['total'],report['aligned'])==(5,3)
    assert {r['source_ip']:r['count'] for r in report['rows']}=={'192.0.2.1':3,'2001:db8::1':2}
@pytest.mark.parametrize('pack,name',[(lambda b:b,'report.xml'),(gzip.compress,'report.xml.gz'),(zipped,'report.zip')])
def test_real_mime_attachment_paths(pack,name):
    reports=p.message_reports(mail(pack(xml()),name),AT)
    assert len(reports)==1 and reports[0]['total']==5
def test_same_report_whitespace_order_and_compression_have_same_identity():
    a=p.parse_xml(xml(),AT)
    b=p.parse_xml(xml(rows=[('2001:db8::1',2,'fail','fail'),('192.0.2.1',3,'pass','fail')]).replace(b'><',b'>\n<'),AT)
    assert a['content_hash']==b['content_hash']
    assert a['report_key']==b['report_key']
    c=p.parse_xml(xml().replace(b'<count>3</count>',b'<count>4</count>'),AT)
    assert c['report_key']==a['report_key']
    assert c['content_hash']!=a['content_hash']
@pytest.mark.parametrize('bad',[
 b'<!DOCTYPE feedback [<!ENTITY external SYSTEM "file:///owned-sentinel">]><feedback>&external;</feedback>',
 b'<!DOCTYPE feedback [<!ENTITY a "boom"><!ENTITY b "&a;&a;">]><feedback>&b;</feedback>',
 b'<html><body>Not a report</body></html>',
 b'<feedback xmlns="urn:unrecognised"/>',
 b'<feedback>',
])
def test_hostile_xml_and_wrong_formats_rejected(bad):
    with pytest.raises(p.InvalidReport):p.parse_xml(bad,AT)
@pytest.mark.parametrize('old,new',[
 (b'<count>3</count>',b'<count>-3</count>'),
 (b'<count>3</count>',b'<count>0</count>'),
 (b'<count>3</count>',b'<count>10000000000001</count>'),
 (b'<count>3</count>',b'<count>3</count><count>99</count>'),
 (b'192.0.2.1',b'not-an-address'),
 (b'<dkim>pass</dkim>',b'<dkim>unknown</dkim>'),
 (b'<p>reject</p>',b'<p>execute</p>'),
 (b'<header_from>example.test</header_from>',b'<header_from>foreign.test</header_from>'),
 (b'<end>1793886400</end>',b'<end>1793799999</end>'),
 (b'<end>1793886400</end>',b'<end>1800000000</end>'),
 (b'<domain>example.test</domain>',b'<domain>127.0.0.1</domain>'),
])
def test_ambiguous_or_invalid_records_are_not_partial_success(old,new):
    with pytest.raises(p.InvalidReport):p.parse_xml(xml().replace(old,new),AT)
def test_decompression_limits_and_archive_members(monkeypatch):
    monkeypatch.setattr(p,'MAX_XML',100)
    for raw in [gzip.compress(b'x'*1000),zipped(b'x'*1000)]:
        with pytest.raises(p.InvalidReport):p.unpack(raw)
@pytest.mark.parametrize('name',['../outside.xml','/absolute.xml','sub/../../escape.xml'])
def test_archive_paths_rejected_without_extraction(name):
    with pytest.raises(p.InvalidReport):p.unpack(zipped(xml(),name))
def test_lzma_archive_and_excess_entries_rejected():
    with pytest.raises(p.InvalidReport):p.unpack(zipped(xml(),compression=zipfile.ZIP_LZMA))
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        for i in range(11):z.writestr(str(i)+'.xml',xml())
    with pytest.raises(p.InvalidReport):p.unpack(out.getvalue())
def test_deep_xml_is_bounded_before_a_tree_is_built():
    raw=b'<feedback>'+b'<x>'*100+b'</x>'*100+b'</feedback>'
    with pytest.raises(p.InvalidReport):p.parse_xml(raw,AT)
def test_junk_mail_is_rejected_without_actions():
    m=EmailMessage();m.set_content('Unrelated message')
    with pytest.raises(p.InvalidReport):p.message_reports(m.as_bytes(),AT)
def test_domain_canonicalization_and_bad_hosts():
    assert p.domain('Example.TEST.')=='example.test'
    assert p.domain('café.example')=='xn--caf-dma.example'
    for bad in ['localhost','example.test/',' example.test','x..test','x@domain.test']:
        with pytest.raises(p.InvalidReport):p.domain(bad)

def test_total_xml_budget_covers_all_attachments_not_each_individually(monkeypatch):
    payload=xml();monkeypatch.setattr(p,'MAX_XML',len(payload)+10)
    m=EmailMessage();m.set_content('Owned cumulative-budget fixture')
    for i in range(2):m.add_attachment(payload,maintype='application',subtype='xml',filename=str(i)+'.xml')
    with pytest.raises(p.InvalidReport,match='message_xml_limit'):p.message_reports(m.as_bytes(),AT)

def test_total_record_budget_covers_multiple_reports(monkeypatch):
    monkeypatch.setattr(p,'MAX_RECORDS',3)
    m=EmailMessage();m.set_content('Owned cumulative-row fixture')
    for i in range(2):m.add_attachment(xml(),maintype='application',subtype='xml',filename=str(i)+'.xml')
    with pytest.raises(p.InvalidReport,match='message_record_limit'):p.message_reports(m.as_bytes(),AT)

def test_mime_tree_is_bounded_during_construction_not_after_materialization(monkeypatch):
    original=p.EmailMessage;created=[]
    def counted(*args,**kwargs):
        created.append(1);return original(*args,**kwargs)
    monkeypatch.setattr(p,'EmailMessage',counted)
    raw=b'MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=b\r\n\r\n'+b'--b\r\nContent-Type: text/plain\r\n\r\nx\r\n'*10000+b'--b--\r\n'
    with pytest.raises(p.InvalidReport,match='mime_part_limit'):p.message_reports(raw,AT)
    assert len(created)<=31

@pytest.mark.parametrize('unrelated,accepted',[(28,True),(29,False)])
def test_mime_part_boundary_keeps_a_valid_report_at_the_exact_limit(unrelated,accepted):
    m=EmailMessage();m.make_mixed()
    for i in range(unrelated):
        part=EmailMessage();part.set_content('Unrelated section');m.attach(part)
    m.add_attachment(xml(),maintype='application',subtype='xml',filename='report.xml')
    if accepted:assert p.message_reports(m.as_bytes(),AT)[0]['total']==5
    else:
        with pytest.raises(p.InvalidReport,match='mime_part_limit'):p.message_reports(m.as_bytes(),AT)

@pytest.mark.parametrize('padding',[b'',bytes([13,10]),bytes([0,0]),b' '+bytes([9])])
def test_gzip_provider_padding_is_bounded_and_crc_is_verified(padding):
    source=xml()
    assert p.unpack(gzip.compress(source)+padding)==[source]
    damaged=bytearray(gzip.compress(source));damaged[-5]^=1
    with pytest.raises(p.InvalidReport,match='invalid_gzip'):p.unpack(bytes(damaged)+padding)
@pytest.mark.parametrize('tail',[b'not-a-member',b' '*1025,gzip.compress(b'a')[:-4]])
def test_gzip_non_padding_and_truncated_members_rejected(tail):
    with pytest.raises(p.InvalidReport,match='invalid_gzip'):p.unpack(gzip.compress(xml())+tail)
def test_gzip_concatenated_xml_chunks_are_bounded():
    source=xml();chunks=[source[i:i+100] for i in range(0,len(source),100)]
    assert p.unpack(b''.join(gzip.compress(x) for x in chunks))==[source]
    with pytest.raises(p.InvalidReport,match='gzip_member_limit'):p.unpack(b''.join(gzip.compress(b'x') for _ in range(11)))
    with pytest.raises(p.InvalidReport,match='xml_size'):p.unpack(gzip.compress(b'x'*(p.MAX_XML+1)))
def test_missing_reporter_requires_explicit_contact_and_warns():
    raw=xml().replace(b'<org_name>Owned fixture</org_name>',b'<org_name/><email>contact@example.test</email>')
    report=p.parse_xml(raw,AT);assert report['reporter']=='contact@example.test'
    assert report['warnings']==['missing_org_name']
    with pytest.raises(p.InvalidReport):p.parse_xml(raw.replace(b'contact@example.test',b'invalid'),AT)
    with pytest.raises(p.InvalidReport):p.parse_xml(raw.replace(b'<email>contact@example.test</email>',b''),AT)
def test_zero_length_legacy_period_warns_but_reversed_period_rejected():
    raw=xml().replace(b'1793886400',b'1793800000')
    assert p.parse_xml(raw,AT)['warnings']==['zero_length_period']
    with pytest.raises(p.InvalidReport,match='invalid_period'):p.parse_xml(raw.replace(b'<end>1793800000',b'<end>1793799999'),AT)
