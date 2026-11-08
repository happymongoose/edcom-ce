import test_base
from datetime import datetime,timedelta,timezone
import json
from api import delivery_trends as t
from api import deliverability_checks as c
from test_deliverability_checks import config,Lookup

def test_blocklist_reference_parser_is_exact_and_never_follows_text():
    assert t.references('550 5.7.1 blocked https://check.spamhaus.org/query/ip/192.0.2.1')==('Spamhaus',)
    assert t.references('451 temporarily deferred; see bl.spamcop.net')==('SpamCop',)
    for value in ['250 listed at spamhaus.org','550 https://spamhaus.org.attacker.test/','550 https://notspamhaus.org/','550 support@spamhaus.org','550 Spamhaus says hello','550 https://evil.example/spamhaus.org/','550 https://spamhaus.org@evil.example/','550 https://evil@spamhaus.org/','250 text mentions 550 spamhaus.org',None]:
        assert t.references(value)==()
    assert t.references('550 https://spamhaus.org and https://spamcop.net')==('SpamCop','Spamhaus')

def test_spamcop_controls_codes_errors_and_ipv6_do_not_become_clean():
    base={('2.0.0.127.bl.spamcop.net','A'):['127.0.0.2']}
    name='8.8.8.8.bl.spamcop.net'
    for codes,status in [([], 'pass'),(['127.0.0.2'],'failure'),(['127.255.255.254'],'unavailable'),(['127.0.0.2','127.0.0.3'],'unavailable')]:
        lookup=Lookup(dict(base,**{}));lookup.rows[(name,'A')]=codes
        row=c.spamcop_checks(config(),lookup)[0]
        assert row['status']==status and row['evidence']['known_controls_passed']
    assert c.spamcop_checks(config(),Lookup())[0]['status']=='unavailable'
    positive_and_negative=dict(base);positive_and_negative[('1.0.0.127.bl.spamcop.net','A')]=['127.0.0.2']
    assert c.spamcop_checks(config(),Lookup(positive_and_negative))[0]['status']=='unavailable'
    assert c.spamcop_checks(dict(config(),ips=['2001:4860:4860::8888']),Lookup(base))[0]['status']=='not applicable'

class TestDeliveryTrends(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.owner=self.admin_cookie['cid'];self.child=self.user_cookie['cid']
        self.at=datetime(2026,11,8,10,37,tzinfo=timezone.utc)
        self.cleanup();self.addCleanup(self.cleanup)
    def cleanup(self):
        self.db.execute("delete from hourstats where settingsid='trend-owned-fixture'")
        self.db.execute("delete from statmsgs where settingsid='trend-owned-fixture'")
        self.db.execute("delete from txnstats where tag='trend-owned-fixture'")
        self.db.execute("delete from txnstatmsgs where tag='trend-owned-fixture'")
    def test_real_aggregates_boundaries_scoping_privacy_and_repeated_events(self):
        from api.events import hourstats_insert,txnstats_insert,txnmsgs_insert,statmsgs_insert
        end=self.at.replace(minute=0)
        current=(end-timedelta(hours=2)).replace(tzinfo=None)
        previous=(end-timedelta(hours=26)).replace(tzinfo=None)
        for ts,n in [(current,10),(previous,3),(end.replace(tzinfo=None),999),((end-timedelta(hours=49)).replace(tzinfo=None),999)]:
            hourstats_insert(self.db,self.owner,self.child,ts,'sink-owned','group-owned','192.0.2.4','trend-owned-fixture','camp',0,0,0,0,send=n,soft=2,hard=1,defercnt=4)
            txnstats_insert(self.db,self.child,ts,'trend-owned-fixture','recipient.example',0,0,0,0,send=n,soft=2,hard=1)
        # A real but unrelated tenant must not appear through transactional counters.
        foreign=self.db.companies.add({'name':'trend foreign'})
        self.db.execute('update companies set cid=%s where id=%s',self.child,foreign)
        self.addCleanup(lambda:self.db.execute('delete from companies where id=%s',foreign))
        txnstats_insert(self.db,foreign,current,'trend-owned-fixture','private.other',0,0,0,0,send=777)
        # Native/broadcast aggregate owner has no authority over foreign campaign ownership.
        hourstats_insert(self.db,self.owner,foreign,current,'sink-owned','foreign-group','192.0.2.5','trend-owned-fixture','camp',0,0,0,0,send=777)
        txnmsgs_insert(self.db,self.child,current,'trend-owned-fixture','recipient.example','550 blocked: https://check.spamhaus.org/query/ip/192.0.2.4 user-secret@example.test','hard',2)
        statmsgs_insert(self.db,self.owner,current,'sink-owned','group-owned','192.0.2.4','trend-owned-fixture','camp','451 see https://bl.spamcop.net/','soft',3)
        txnmsgs_insert(self.db,foreign,current,'trend-owned-fixture','private.other','550 https://spamhaus.org/','hard',888)
        value=t.collect(self.db,self.owner,self.at)
        assert value['complete'] and value['end']=='2026-11-08T10:00:00+00:00'
        rows=[x for x in value['rows'] if x['destination'] in ('group-owned','recipient.example')]
        assert len(rows)==2
        for row in rows:
            assert row['current']['accepted']==10 and row['previous']['accepted']==3
            assert row['current']['temporary']==2 and row['current']['permanent']==1
        assert not any(x['destination'] in ('private.other','foreign-group') for x in value['rows'])
        refs={(x['provider'],x['channel']):x['current'] for x in value['blocklist_references']}
        assert refs[('Spamhaus','transactional')]==2 and refs[('SpamCop','broadcast')]==3
        assert 'user-secret' not in json.dumps(value) and '550 blocked' not in json.dumps(value)

    def test_missing_data_is_empty_not_a_delivery_success_claim(self):
        result=t.collect(self.db,self.owner,self.at)
        # Other suite-owned historical rows may exist, but no invented empty-domain rows.
        assert all(x['destination'] for x in result['rows'])
        assert 'not unique recipients' in result['scope']
