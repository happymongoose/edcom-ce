"""Database replay of frozen public facts and explicitly synthetic MIME variants."""
import json,tempfile
from pathlib import Path
from cryptography.fernet import Fernet
from unittest.mock import patch
import test_base
import test_dmarc_reporting as fixture
from test_dmarc_public_corpus import reference,EXPECTED,ENTRIES,assert_report
from api import dmarc_reporting as m

class TestDmarcCorpusIngestion(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.owner=self.user_cookie['cid'];self.other=self.admin_cookie['cid']
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        key=Path(self.temp.name)/'key';key.write_bytes(Fernet.generate_key());key.chmod(0o600)
        environment=patch.dict('os.environ',{'DMARC_MAILBOX_KEY_FILE':str(key)})
        environment.start();self.addCleanup(environment.stop)
        self.clear();self.addCleanup(self.clear)
    clear=fixture.TestDmarcReporting.clear
    headers=fixture.TestDmarcReporting.headers
    config=fixture.TestDmarcReporting.config
    save=fixture.TestDmarcReporting.save
    verified=fixture.TestDmarcReporting.verified

    def test_corpus_replay_matches_frozen_facts_and_never_crosses_owner(self):
        accepted=[r for r in EXPECTED if 'reports' in r]
        domains=sorted({report['domain'] for entry in accepted for report in entry['reports']})
        self.save(domains=domains)
        for name in domains:self.verified(name=name)
        identity,revision,_,_=m.current(self.db,self.owner)
        counts={'imported':0,'duplicate':0};uid=0;expected_by_key={}
        with patch('api.dmarc_parser.time.time',return_value=reference.AT):
            for expected in accepted:
                for index,xml in enumerate(reference.decoded_documents(ENTRIES[expected['file']])):
                    for variant,raw in reference.case_messages(xml):
                        uid+=1
                        receipt=m.ingest(self.db,self.owner,identity,revision,'corpus-1',uid,raw)
                        self.assertEqual(receipt['status'],'processed')
                        for key in counts:counts[key]+=receipt['counts'][key]
            self.assertEqual(uid,360)
            self.assertEqual(counts,{'imported':15,'duplicate':345})
            stored=list(self.db.execute('select report_key,data from dmarc_reports where owner_cid=%s',self.owner))
            self.assertEqual(len(stored),15)
            expected_reports=[r for entry in accepted for r in entry['reports']]
            for key,data in stored:
                expected=next(r for r in expected_reports if (r['domain'],r['reporter'],r['report_id'],r['begin'],r['end'])==
                    (data['domain'],data['reporter'],data['report_id'],data['begin'],data['end']))
                assert_report(data,expected)
                own=self.simulate_get('/api/dmarc-reporting/reports/'+key,headers=self.headers())
                self.assertEqual(own.status_code,200)
                self.assertEqual(own.json['total'],expected['total'])
                self.assertEqual(own.json['row_count'],len(expected['rows']))
                other=self.simulate_get('/api/dmarc-reporting/reports/'+key,headers=self.headers(self.admin_cookie))
                self.assertEqual(other.status_code,404)
            before=json.dumps(sorted(stored),sort_keys=True)
            # UIDVALIDITY reset replays the same messages without duplicating reports.
            for expected in accepted:
                xml=reference.decoded_documents(ENTRIES[expected['file']])[0]
                raw=next(iter(reference.case_messages(xml)))[1];uid+=1
                receipt=m.ingest(self.db,self.owner,identity,revision,'corpus-reset',uid,raw)
                self.assertEqual(receipt['counts']['duplicate'],1)
            after=list(self.db.execute('select report_key,data from dmarc_reports where owner_cid=%s',self.owner))
            self.assertEqual(before,json.dumps(sorted(after),sort_keys=True))
            self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.other),0)

class TestExtendedCorpusIngestion(TestDmarcCorpusIngestion):
    def test_300_extended_sources_duplicate_replay_and_scope(self):
        from test_dmarc_extended_corpus import ROOT,EXPECTED as extended
        expected_count=0
        with patch('api.dmarc_parser.time.time',return_value=reference.AT):
            for uid,entry in enumerate(extended,1):
                # Use the normal customer settings/verification fixture for each domain.
                # Never bypass the configured domain limit by provisioning 295 at once.
                name=entry.get('report',{}).get('domain','example.test')
                self.save(domains=[name]);self.verified(name=name)
                identity,revision,_,_=m.current(self.db,self.owner)
                message=next(iter(reference.case_messages((ROOT/entry['file']).read_bytes())))[1]
                receipt=m.ingest(self.db,self.owner,identity,revision,'extended-corpus',uid,message)
                if 'reject' in entry:
                    self.assertEqual(receipt['status'],'unrecognised')
                    continue
                self.assertEqual(receipt['counts']['imported'],1);expected_count+=1
                again=m.ingest(self.db,self.owner,identity,revision,'extended-reset',uid,message)
                self.assertEqual(again['counts']['duplicate'],1)
            stored=list(self.db.execute('select report_key,data from dmarc_reports where owner_cid=%s',self.owner))
            self.assertEqual(expected_count,296)
            self.assertEqual(len(stored),296)
            facts={(x['report']['domain'],x['report']['reporter'],x['report']['report_id'],x['report']['begin'],x['report']['end']):x['report'] for x in extended if 'report' in x}
            for key,data in stored:
                assert_report(data,facts[tuple(data[k] for k in ('domain','reporter','report_id','begin','end'))])
                self.assertEqual(self.simulate_get('/api/dmarc-reporting/reports/'+key,headers=self.headers()).status_code,200)
                self.assertEqual(self.simulate_get('/api/dmarc-reporting/reports/'+key,headers=self.headers(self.admin_cookie)).status_code,404)
