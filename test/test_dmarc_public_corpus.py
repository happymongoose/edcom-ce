"""Public upstream samples plus clearly labelled, deterministic synthetic packaging."""
import importlib.util,json,hashlib,os
from pathlib import Path
import pytest
from api import dmarc_parser as p
spec=importlib.util.spec_from_file_location('corpus_reference',Path(os.environ.get('EDCOM_TEST_DEVTOOLS',str(Path(__file__).resolve().parents[1]/'dev')))/'build_dmarc_corpus.py')
reference=importlib.util.module_from_spec(spec);spec.loader.exec_module(reference)
MANIFEST=reference.read_manifest()
EXPECTED=json.loads((reference.ROOT/'expected.json').read_text())
ENTRIES={row['file']:row for row in MANIFEST['entries']}

def assert_report(actual,expected):
    for key in ('domain','reporter','report_id','begin','end','policy','total','aligned','rows'):
        assert actual[key]==expected[key],key
    assert actual.get('warnings',[])==expected['warnings']
    assert len(actual['content_hash'])==64 and len(actual['report_key'])==64

@pytest.mark.parametrize('expected',EXPECTED,ids=lambda e:'public-'+e['file'])
def test_frozen_public_report_expectations(expected):
    entry=ENTRIES[expected['file']];raw=(reference.ROOT/entry['file']).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==expected['sha256']
    def parse():
        return p.message_reports(raw,reference.AT) if entry['file'].endswith('.eml') else [p.parse_xml(x,reference.AT) for x in p.unpack(raw)]
    if 'reject' in expected:
        with pytest.raises(p.InvalidReport,match='^'+expected['reject']+'$'):parse()
    else:
        actual=parse();assert len(actual)==len(expected['reports'])
        for actual,report in zip(actual,expected['reports']):assert_report(actual,report)

def generated():
    for expected in EXPECTED:
        if 'reports' not in expected:continue
        for n,xml in enumerate(reference.decoded_documents(ENTRIES[expected['file']])):
            for index,raw in reference.case_messages(xml):
                yield pytest.param(raw,expected['reports'][n],id='synthetic-'+expected['file']+'-'+str(index))

@pytest.mark.parametrize('raw,expected',list(generated()))
def test_generated_mime_variations_preserve_frozen_report_facts(raw,expected):
    actual=p.message_reports(raw,reference.AT)
    assert len(actual)==1;assert_report(actual[0],expected)

def test_public_corpus_provenance_and_expected_results_are_complete():
    assert MANIFEST['license']=='Apache-2.0' and len(MANIFEST['commit'])==40
    assert len(EXPECTED)==20 and len(list(generated()))==360
    assert len([r for r in EXPECTED if 'reject' in r])==5
    assert (reference.ROOT/'LICENSE').is_file()
