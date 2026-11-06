import test_base  # Establish the repository import path used by the isolated runner.
import base64
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat

from api import deliverability_checks as c

class Lookup:
    def __init__(self,rows=None):self.rows=rows or {};self.calls=[];self.publication_mismatch={};self.authority={}
    def records(self,name,kind):
        self.calls.append((name,kind));value=self.rows.get((name,kind),[])
        if isinstance(value,Exception):raise value
        return value
    def authoritative_spf(self,name,zone):
        return {'ns.fixture.example':self.authority.get(name,self.records(name,'TXT'))}

def config():
    return {'format':1,'enabled':True,'owner_cid':'owner-fixture','ips':['8.8.8.8'],
        'senders':[{'ip':'8.8.8.8','from_domain':'sender.example','mailfrom_domain':'bounce.sender.example',
                    'helo':'mta.sender.example','selector':'edcom'}],
        'tracking':['links.sender.example']}

class TestDeliverabilityChecks(unittest.TestCase):
    def test_configuration_is_bounded_and_never_exposes_provider_key(self):
        doc=config();doc['spamhaus_dqs_key']='a'*26
        self.assertEqual(c.validate(doc),doc)
        self.assertNotIn('spamhaus_dqs_key',c.public_configuration(doc))
        for change in [{'ips':['127.0.0.1']},{'ips':['10.1.1.1']},{'ips':['169.254.169.254']},
                       {'ips':['::1']},{'owner_cid':'../bad'},{'tracking':['https://evil.example/']},
                       {'url':'http://private.example'},{'spamhaus_dqs_key':'bad.key'}]:
            with self.subTest(change=change):
                bad=dict(config(),**change)
                with self.assertRaises(ValueError):c.validate(bad)
        with self.assertRaises(ValueError):c.domain('Sender.example')
        with self.assertRaises(ValueError):c.domain('8.8.8.8')
        with self.assertRaises(ValueError):c.validate(dict(config(),spf_baselines={'unowned.example':'v=spf1 -all'}))

    def test_configuration_rejects_symlinks_and_oversized_files(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'config.json';p.write_text(json.dumps(config()))
            self.assertTrue(c.configuration(p)['enabled'])
            link=root/'link';link.symlink_to(p)
            with self.assertRaises(ValueError):c.configuration(link)
            p.write_text(' '*17000)
            with self.assertRaises(ValueError):c.configuration(p)

    def test_real_spf_evaluator_checks_authorisation_and_invalid_syntax(self):
        sender=config()['senders'][0];name=sender['mailfrom_domain']
        for record,status,result in [
            ('v=spf1 ip4:8.8.8.8 -all','pass','pass'),
            ('v=spf1 ip4:1.1.1.1 ~all','failure','softfail'),
            ('v=spf1 ip4:broken -all','failure','permerror'),
            ('v=spf1 +all','failure','pass'),
            ('v=spf1 ip4:8.8.8.8 invalid_mechanism','failure','permerror')]:
            with self.subTest(record=record):
                row=c.spf_check(sender,Lookup({(name,'TXT'):[record]}))
                self.assertEqual(row['status'],status);self.assertEqual(result,row['evidence']['evaluation_result'])
                self.assertLessEqual(row['evidence']['dns_mechanisms_evaluated'],10)
        self.assertEqual(c.spf_check(sender,Lookup())['status'],'failure')
        self.assertEqual(c.spf_check(sender,Lookup({(name,'TXT'):['v=spf1 -all','v=spf1 ~all']}))['status'],'failure')

    def test_spf_include_redirect_and_lookup_limits_use_standard_evaluator(self):
        sender=config()['senders'][0];name=sender['mailfrom_domain']
        def dns(name,kind,*args,**kwargs):
            record='v=spf1 ip4:8.8.8.8 -all'
            return [((name,kind),(record.encode(),))] if kind=='TXT' else []
        with patch('spf.DNSLookup',side_effect=dns):
            for record in ['v=spf1 include:allowed.example -all','v=spf1 redirect=allowed.example']:
                self.assertEqual(c.spf_check(sender,Lookup({(name,'TXT'):[record]}))['status'],'pass')
        def loop(name,kind,*args,**kwargs):
            return [((name,kind),(b'v=spf1 include:loop.example -all',))] if kind=='TXT' else []
        with patch('spf.DNSLookup',side_effect=loop):
            self.assertEqual(c.spf_check(sender,Lookup({(name,'TXT'):['v=spf1 include:loop.example -all']}))['status'],'failure')

    def test_dkim_record_validation_is_distinct_from_message_signing(self):
        sender=config()['senders'][0];name='edcom._domainkey.sender.example'
        for bits,status in [(1024,'warning'),(2048,'pass')]:
            key=rsa.generate_private_key(public_exponent=65537,key_size=bits).public_key()
            encoded=base64.b64encode(key.public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)).decode()
            row=c.dkim_check(sender,Lookup({(name,'TXT'):['v=DKIM1; k=rsa; p='+encoded]}))
            self.assertEqual(row['status'],status);self.assertEqual(row['evidence']['key_bits'],bits)
            self.assertNotIn(encoded,json.dumps(row));self.assertIn('DNS availability only',row['evidence']['scope'])
        for records in [[],['v=DKIM1; p='],['v=DKIM1; p=broken'],['v=DKIM1; p=a','v=DKIM1; p=b']]:
            self.assertEqual(c.dkim_check(sender,Lookup({(name,'TXT'):records}))['status'],'failure')

    def test_dmarc_missing_duplicate_invalid_and_reporting_coverage(self):
        sender=config()['senders'][0];name='_dmarc.sender.example'
        for records,status in [
            (['v=DMARC1; p=reject'],'pass'),(['v=DMARC1; p=none'],'warning'),
            (['v=DMARC1; p=reject; p=none'],'failure'),(['v=DMARC1; p=reject; pct=101'],'failure'),
            (['v=DMARC1; p=reject; aspf=wrong'],'failure'),([], 'failure'),
            (['v=DMARC1; p=reject','v=DMARC1; p=reject'],'failure')]:
            self.assertEqual(c.dmarc_check(sender,Lookup({(name,'TXT'):records}))['status'],status)
        row=c.dmarc_check(sender,Lookup({(name,'TXT'):['v=DMARC1; p=reject']}))
        self.assertFalse(row['evidence']['aggregate_reporting_configured'])

    def test_ptr_requires_forward_confirmation_and_expected_smtp_identity(self):
        reverse='8.8.8.8.in-addr.arpa.'
        look=Lookup({(reverse,'PTR'):['mta.sender.example'],('mta.sender.example','A'):['8.8.8.8']})
        self.assertEqual(c.ptr_check('8.8.8.8',config()['senders'],look)['status'],'pass')
        look.rows[('mta.sender.example','A')]=['1.1.1.1']
        self.assertEqual(c.ptr_check('8.8.8.8',config()['senders'],look)['status'],'failure')

    def test_tls_never_connects_to_an_unverified_or_private_dns_address(self):
        with patch('api.deliverability_checks.socket.create_connection') as connect:
            row=c.tls_check('links.sender.example',['8.8.8.8'],Lookup({('links.sender.example','A'):['127.0.0.1']}))
            self.assertEqual(row['status'],'failure');connect.assert_not_called()

    def test_spamhaus_errors_and_unknown_codes_are_never_clean(self):
        for code in ['127.255.255.250','127.255.255.251','127.255.255.252','127.255.255.254','127.0.1.255','8.8.8.8']:
            for zone in ['zen','dbl']:
                self.assertEqual(c.listing([code],zone),'unavailable')
        self.assertEqual(c.listing(['127.0.0.2','127.255.255.250'],'zen'),'unavailable')
        self.assertEqual(c.listing(['127.0.0.2'],'zen'),'failure')
        self.assertEqual(c.listing(['127.0.1.2'],'dbl'),'failure')
        self.assertEqual(c.listing([],'zen'),'pass')

    def test_blocklists_need_credentials_and_working_controls(self):
        look=Lookup()
        rows=c.blocklist_checks(config(),look)
        self.assertTrue(all(r['status']=='not configured' for r in rows));self.assertEqual(look.calls,[])
        doc=dict(config(),spamhaus_dqs_key='x'*26)
        rows=c.blocklist_checks(doc,Lookup())
        self.assertTrue(all(r['status']=='unavailable' for r in rows))
        self.assertNotIn('x'*26,json.dumps(rows))
        prefix='.'+'x'*26
        look=Lookup({('2.0.0.127'+prefix+'.zen.dq.spamhaus.net','A'):['127.0.0.2'],
            ('dbltest.com'+prefix+'.dbl.dq.spamhaus.net','A'):['127.0.1.2'],
            ('8.8.8.8'+prefix+'.zen.dq.spamhaus.net','A'):['127.0.0.3']})
        rows=c.blocklist_checks(doc,look)
        self.assertEqual(next(r for r in rows if r['asset']=='8.8.8.8')['status'],'failure')
        self.assertTrue(all(r['status']=='pass' for r in rows if r['asset']!='8.8.8.8'))

    def test_controlled_receipt_is_scoped_fresh_and_never_an_inbox_guarantee(self):
        at=datetime.now(timezone.utc);doc=config()
        receipt={'format':1,'owner_cid':doc['owner_cid'],'sender':doc['senders'][0],
            'checked_at':at.isoformat(),'results':{'spf':'pass','dkim':'pass','dmarc':'pass'}}
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'receipt'
            self.assertEqual(c.acceptance_check(doc,p,at)['status'],'not configured')
            p.write_text(json.dumps(receipt));self.assertEqual(c.acceptance_check(doc,p,at)['status'],'pass')
            self.assertEqual(c.acceptance_check(doc,p,at+timedelta(days=8))['status'],'stale')
            receipt['results']['spf']='softfail';p.write_text(json.dumps(receipt))
            self.assertEqual(c.acceptance_check(doc,p,at)['status'],'failure')
            receipt['owner_cid']='unrelated-owner';p.write_text(json.dumps(receipt))
            self.assertEqual(c.acceptance_check(doc,p,at)['status'],'unknown')

    def test_partial_dns_preserves_other_checks_and_sanitises_provider_errors(self):
        doc=config()
        with patch('api.deliverability_checks.DNS',return_value=Lookup()),patch('api.deliverability_checks.spf_check',side_effect=RuntimeError('secret-token recipient@example.test')):
            rows=list(c.collect(doc,['dns','blocklists']))
        self.assertTrue(any(r['key'].startswith('spf:') and r['status']=='unknown' for r in rows))
        self.assertTrue(any(r['key'].startswith('dmarc:') for r in rows))
        self.assertNotIn('secret-token',json.dumps(rows));self.assertNotIn('recipient@example.test',json.dumps(rows))

    def test_verified_root_spf_permissions_changes_are_detected(self):
        doc=config();expected='v=spf1 a mx ip4:8.8.8.8 -all'
        doc['spf_baselines']={'sender.example':expected}
        c.validate(doc)
        for record,status in [(expected,'pass'),('v=spf1 ip4:8.8.8.8 -all','failure')]:
            with patch('api.deliverability_checks.DNS',return_value=Lookup({('sender.example','TXT'):[record]})):
                rows=list(c.collect(doc,['dns']))
            baseline=next(row for row in rows if row['key']=='spf-baseline:sender.example')
            self.assertEqual(baseline['status'],status)
            self.assertEqual(baseline['evidence']['expected_record'],expected)

    def test_helo_spf_and_owned_signing_inventory_are_explicit(self):
        doc=config();sender=doc['senders'][0]
        row=c.spf_check(sender,Lookup({(sender['helo'],'TXT'):['v=spf1 ip4:8.8.8.8 -all']}),'helo')
        self.assertEqual(row['status'],'pass');self.assertEqual(row['evidence']['identity'],'helo')
        doc['owned_domains']=['sender.example']
        doc['dkim_selectors']=[{'domain':'bounce.sender.example','selector':'infrastructure'}]
        c.validate(doc)
        doc['dkim_selectors'][0]['domain']='unowned.example'
        with self.assertRaises(ValueError):c.validate(doc)

    def test_correct_authority_with_old_recursive_cache_is_propagation_not_an_edit_request(self):
        doc=config();expected='v=spf1 ip4:8.8.8.8 -all';host='bounce.sender.example'
        doc['spf_baselines']={host:expected}
        lookup=Lookup({(host,'TXT'):['v=spf1 ~all']});lookup.authority[host]=[expected]
        with patch('api.deliverability_checks.DNS',return_value=lookup):rows=list(c.collect(doc,['dns']))
        row=next(x for x in rows if x['key']=='spf-baseline:'+host)
        self.assertEqual(row['status'],'warning');self.assertTrue(row['evidence']['all_authoritative_correct'])
        self.assertIn('Do not repeatedly edit DNS',row['recommendation'])
        row=next(x for x in rows if x['key']=='spf:'+host+':8.8.8.8')
        self.assertEqual(row['status'],'warning')

    def test_inbound_starttls_absence_is_not_labelled_as_an_outbound_failure(self):
        host='mta.sender.example'
        with patch('api.deliverability_checks.smtplib.SMTP') as smtp:
            smtp.return_value.__enter__.return_value.has_extn.return_value=False
            row=c.tls_check(host,['8.8.8.8'],Lookup({(host,'A'):['8.8.8.8']}),smtp=True)
        self.assertEqual(row['status'],'warning')
        self.assertEqual(row['evidence']['error_code'],'starttls_not_offered')
        self.assertIn('Inbound listener only',row['evidence']['scope'])
