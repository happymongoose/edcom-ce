"""Offline DMARC corpus oracle and deterministic, explicitly generated MIME cases.
This module does not import the production parser. expected.json is reviewed/frozen.
"""
from pathlib import Path
import base64,gzip,hashlib,io,ipaddress,json,quopri,xml.etree.ElementTree as ET,zipfile,zlib
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
ROOT=Path(__file__).resolve().parents[1]/'test/fixtures/dmarc_public'
REJECT={8:'policy_domain_mismatch',9:'invalid_xml',10:'invalid_xml',11:'invalid_xml',20:'invalid_result'}
AT=1794000000

def read_manifest():
    doc=json.loads((ROOT/'manifest.json').read_text())
    for row in doc['entries']:
        assert hashlib.sha256((ROOT/row['file']).read_bytes()).hexdigest()==row['sha256']
    return doc

def expand_reference(raw):
    if raw.startswith(bytes([31,139])):
        obj=zlib.decompressobj(31);value=obj.decompress(raw,8*1024*1024+1)
        assert len(value)<=8*1024*1024 and obj.eof and not obj.unused_data.strip(bytes([0,9,10,13,32]))
        return [value]
    if raw.startswith(b'PK'):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            return [archive.open(row).read(8*1024*1024+1) for row in archive.infolist()
                    if not row.is_dir() and row.filename.lower().endswith('.xml')]
    return [raw]

def decoded_documents(entry):
    raw=(ROOT/entry['file']).read_bytes()
    if entry['file'].endswith('.eml'):
        mail=BytesParser(policy=policy.default).parsebytes(raw);result=[]
        for part in mail.walk():
            name=(part.get_filename() or '').lower()
            if name.endswith(('.xml','.zip','.gz')):
                value=part.get_payload(decode=True)
                if isinstance(value,bytes):result+=expand_reference(value)
        assert result
        return result
    return expand_reference(raw)

def oracle(raw):
    assert len(raw)<=8*1024*1024 and b'<!DOCTYPE' not in raw.upper()
    tree=ET.fromstring(raw)
    def child(node,name):return next((x for x in node if x.tag.rsplit('}',1)[-1]==name),None)
    def text(node,name):
        value=child(node,name)
        return (value.text or '').strip() if value is not None else ''
    metadata=child(tree,'report_metadata');period=child(metadata,'date_range');published=child(tree,'policy_published')
    warnings=[]
    reporter=text(metadata,'org_name')
    if not reporter:reporter=text(metadata,'email');warnings.append('missing_org_name')
    begin=int(text(period,'begin'));end=int(text(period,'end'))
    if begin==end:warnings.append('zero_length_period')
    rows=[]
    for record in tree:
        if record.tag.rsplit('}',1)[-1]!='record':continue
        row=child(record,'row');evaluation=child(row,'policy_evaluated')
        rows.append({'source_ip':str(ipaddress.ip_address(text(row,'source_ip'))),
            'count':int(text(row,'count')),'disposition':text(evaluation,'disposition'),
            'dkim':text(evaluation,'dkim'),'spf':text(evaluation,'spf'),
            'header_from':text(child(record,'identifiers'),'header_from').lower().rstrip('.')})
    return {'domain':text(published,'domain').lower().rstrip('.'),'reporter':reporter,
        'report_id':text(metadata,'report_id'),'begin':begin,'end':end,'policy':text(published,'p'),
        'total':sum(r['count'] for r in rows),
        'aligned':sum(r['count'] for r in rows if r['dkim']=='pass' or r['spf']=='pass'),
        'rows':sorted(rows,key=lambda x:json.dumps(x,sort_keys=True)),
        'warnings':warnings}

def freeze_expectations():
    result=[]
    for index,entry in enumerate(read_manifest()['entries'],1):
        row={'file':entry['file'],'sha256':entry['sha256']}
        if index in REJECT:row['reject']=REJECT[index]
        else:row['reports']=[oracle(value) for value in decoded_documents(entry)]
        result.append(row)
    (ROOT/'expected.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    return result

def zip_xml(xml,stored=False,name='report.xml',readme=False):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name,xml)
        if readme:archive.writestr('README.txt','Generated fixture; ignored non-report member.')
    return stream.getvalue()

def case_messages(xml):
    for index in range(24):
        msg=EmailMessage();msg['From']='reporter@example.test';msg['To']='owned-dmarc@example.test'
        msg['Subject']='Synthetic corpus packaging '+str(index);msg.set_content('Generated wrapper around an upstream public XML sample.')
        value=xml;name='report.xml';maintype='application';subtype='xml';cte='base64'
        if index in (1,2,3,4,5,6,7):
            value=gzip.compress(xml,compresslevel=[0,1,9][index%3],mtime=0);name='report.xml.gz';subtype='gzip'
            if index==4:value+=bytes([13,10])
            if index==5:value+=bytes([0,0])
            if index==6:subtype='x-gzip'
            if index==7:subtype='octet-stream'
        if index in (8,9,10,11,12):
            value=zip_xml(xml,stored=index==9,name='REPORT.XML' if index==10 else 'nested/report.xml' if index==11 else 'report.xml',readme=index==12);name='report.zip';subtype='zip'
        if index==13:cte='quoted-printable'
        if index==14:cte='8bit'
        if index==15:name='REPORT.XML'
        if index==16:name='résumé.xml'
        if index==17:name=None
        if index==18:maintype='text';subtype='xml'
        if index==19:subtype='octet-stream'
        if index==20:msg.add_alternative('<p>Generated harmless HTML body</p>',subtype='html')
        if index==21:name='../report.xml'  # Outer names are labels, never filesystem paths.
        msg.add_attachment(value,maintype=maintype,subtype=subtype,filename=name,cte=cte)
        if index in (22,23):
            outer=EmailMessage();outer['From']='forwarder@example.test';outer['To']='owned-dmarc@example.test';outer.set_content('Forwarded generated fixture')
            outer.add_attachment(msg);msg=outer
            if index==23:
                outer=EmailMessage();outer.set_content('Second forwarding wrapper');outer.add_attachment(msg);msg=outer
        yield index,msg.as_bytes(policy=policy.SMTP if index%2 else policy.default)



def freeze_extended_expectations(root=None):
    """Rebuild frozen facts with the independent oracle, never production parsing."""
    root=root or ROOT.parent/'dmarc_extended'
    manifest=json.loads((root/'manifest.json').read_text())
    reviews={'059.xml': {'sha256': '047448f0f44a258099a1ccfec6e474ab0f7c05f73e3e745ad0500c075ca94fb8', 'reject': 'invalid_result', 'review': 'policy_evaluated/spf contains none; the aggregate DMARC alignment result permits pass/fail only.'}, '119.xml': {'sha256': '091538fa5ae98820b8c1ed59826c3871b61c9373f7bbdc58fe56443a715356c8', 'reject': 'invalid_result', 'review': 'policy_evaluated/spf contains none; raw SPF authentication results and DMARC alignment results have different enumerations.'}, '140.xml': {'sha256': '0afb7a6e5e887772dbdffa2b5e77ad28d9b4a9e3462a1c925516b617051f4d90', 'reject': 'invalid_result', 'review': 'policy_evaluated/spf contains none; reject the ambiguous report rather than inventing alignment.'}, '298.xml': {'sha256': 'dc2ff2d4d0668e24dde7fdbd9c2647c9c9974aa1ea6b6e687534f3450436c52d', 'reject': 'unsupported_report', 'review': 'The namespace is http//dmarc.org/dmarc-xml/0.1 (missing colon), not an accepted DMARC namespace.'}}
    result=[]
    for entry in manifest['entries']:
        name=entry['file']
        assert Path(name).name==name and name.endswith('.xml')
        raw=(root/name).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==entry['sha256']
        row={'file':name,'sha256':entry['sha256']}
        if name in reviews:
            assert reviews[name]['sha256']==entry['sha256'], 'Re-review changed nonconforming fixture'
            row.update(reject=reviews[name]['reject'],review=reviews[name]['review'])
        else:row['report']=oracle(raw)
        result.append(row)
    (root/'expected.json').write_text(json.dumps(result,indent=2)+'\n')
    return result

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--freeze-reviewed-expectations',action='store_true');parser.add_argument('--freeze-extended-reviewed-expectations',action='store_true');args=parser.parse_args()
    if args.freeze_extended_reviewed_expectations:
        entries=freeze_extended_expectations()
        print(json.dumps({'extended_samples':len(entries),'valid':sum('report' in x for x in entries),'rejected':sum('reject' in x for x in entries)}))
        raise SystemExit(0)
    if not args.freeze_reviewed_expectations:parser.error('Explicit expectation refresh required; review the resulting diff independently.')
    entries=freeze_expectations()
    print(json.dumps({'public_samples':len(entries),'expected_reports':sum(len(e.get('reports',[])) for e in entries),
        'generated_packaging_cases':24*sum('reports' in e for e in entries),'expected_rejections':sum('reject' in e for e in entries)}))
