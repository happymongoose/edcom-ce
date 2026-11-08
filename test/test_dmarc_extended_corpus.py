"""Independent frozen facts for 300 additional licensed upstream DMARC fixtures."""
import hashlib,json
from pathlib import Path
import pytest
from api import dmarc_parser as parser
from test_dmarc_public_corpus import reference,assert_report
ROOT=Path(__file__).parent/'fixtures/dmarc_extended'
MANIFEST=json.loads((ROOT/'manifest.json').read_text())
EXPECTED=json.loads((ROOT/'expected.json').read_text())

@pytest.mark.parametrize('entry',EXPECTED,ids=lambda e:'extended-'+e['file'])
def test_extended_frozen_report_facts(entry):
    raw=(ROOT/entry['file']).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==entry['sha256']
    if 'reject' in entry:
        with pytest.raises(parser.InvalidReport,match='^'+entry['reject']+'$'):parser.parse_xml(raw,reference.AT)
    else:assert_report(parser.parse_xml(raw,reference.AT),entry['report'])

def wrappers():
    # Keep packaging variations separately labelled, rather than calling them real reports.
    for entry in EXPECTED[::25]+[e for e in EXPECTED if 'reject' in e]:
        raw=(ROOT/entry['file']).read_bytes()
        for number,message in reference.case_messages(raw):
            yield pytest.param(message,entry,id='generated-'+entry['file']+'-'+str(number))

@pytest.mark.parametrize('raw,expected',list(wrappers()))
def test_extended_generated_mime_facts(raw,expected):
    if 'reject' in expected:
        with pytest.raises(parser.InvalidReport,match='^'+expected['reject']+'$'):parser.message_reports(raw,reference.AT)
    else:
        reports=parser.message_reports(raw,reference.AT)
        assert len(reports)==1
        assert_report(reports[0],expected['report'])

def test_extended_provenance_and_oracle_are_complete():
    assert MANIFEST['license']=='MIT'
    assert len(MANIFEST['commit'])==40
    assert len(MANIFEST['entries'])==len(EXPECTED)==300
    assert len({e['sha256'] for e in EXPECTED})==300
    assert {e['file']:e['sha256'] for e in MANIFEST['entries']}=={e['file']:e['sha256'] for e in EXPECTED}
    assert (ROOT/'LICENSE.DmarcRua').is_file()


@pytest.mark.parametrize('entry',[e for e in EXPECTED[::25] if 'report' in e],ids=lambda e:e['file'])
def test_encoding_order_and_extension_variations_preserve_identity(entry):
    import xml.etree.ElementTree as ET
    import gzip
    raw=(ROOT/entry['file']).read_bytes()
    original=parser.parse_xml(raw,reference.AT)
    tree=ET.fromstring(raw)
    tree[:]=list(reversed(list(tree)))
    for record in tree:
        if record.tag.rsplit('}',1)[-1]=='record':record[:]=list(reversed(list(record)))
    extension=ET.SubElement(tree,'{urn:edcom:ignored-extension}details')
    extension.text='Ignored untrusted extension, not instructions'
    variants=[ET.tostring(tree,encoding='utf-8'),ET.tostring(tree,encoding='utf-16')]
    for value in variants:
        report=parser.parse_xml(value,reference.AT)
        assert_report(report,entry['report'])
        assert report['report_key']==original['report_key']
        assert report['content_hash']==original['content_hash']
        split=len(value)//2
        members=gzip.compress(value[:split],mtime=0)+gzip.compress(value[split:],mtime=0)
        assert parser.unpack(members)==[value]
