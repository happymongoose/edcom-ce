import test_base
from datetime import datetime,timedelta,timezone
from api import delivery_delays as m
from api.shared.utils import create_txnid,parse_txnid
class TestDeliveryDelays(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.owner=self.db.companies.add({'name':'delay operator'})
        self.cid=self.db.companies.add({'name':'delay customer'})
        self.db.execute('update companies set cid=%s where id=%s',self.owner,self.cid)
        self.at=datetime(2026,11,8,12,tzinfo=timezone.utc)
        self.ids=[];self.queueids=[];self.addCleanup(self.clean)
    def clean(self):
        for item in self.ids:self.db.execute('delete from txnsends where id=%s',item)
        for item in self.queueids:self.db.execute('delete from txnqueue where id=%s',item)
        self.db.execute('delete from companies where id=any(%s)',[self.cid,self.owner])
    def event(self,campid,event,seconds,cid=None):
        import shortuuid
        key=shortuuid.uuid();self.ids.append(key)
        self.db.execute('insert into txnsends(id,cid,ts,msgid,data) values(%s,%s,%s,%s,%s)',
            key,cid or self.cid,(self.at-timedelta(seconds=seconds)).replace(tzinfo=None),parse_txnid(campid)[0],{'event':event,'to':'private-recipient@example.test'})
    def queue(self,campid,cid=None):
        key=self.db.single('insert into txnqueue(cid,data) values(%s,%s) returning id',cid or self.cid,{'campid':campid});self.queueids.append(key)
    def test_thresholds_outcomes_nonterminal_soft_bounce_privacy(self):
        a,b,c,d,e,f=[create_txnid('A'*22) for _ in range(6)]
        for camp,seconds in [(a,600),(b,300),(c,299),(d,900),(e,1200),(f,200)]:self.event(camp,'Injection',seconds)
        self.queue(a);self.event(d,'Delivery',800);self.event(e,'Error',1100);self.event(f,'Hard Bounce',100)
        self.event(b,'Soft Bounce',200)
        result=m.collect(self.db,self.owner,self.at)
        assert result['complete']
        assert result['application_queue']=={'count':1,'oldest_age_seconds':600,'over_five_minutes':1,'unknown_age':0}
        assert result['awaiting_recorded_result']=={'count':2,'oldest_age_seconds':300,'over_five_minutes':1,'unknown_age':0}
        assert m.status(result)=='warning'
        import json
        assert 'private-recipient' not in json.dumps(result) and a not in json.dumps(result)
    def test_legacy_queue_and_clock_skew_are_unknown(self):
        self.queue(None);camp=create_txnid('B'*22);self.event(camp,'Injection',-10)
        r=m.collect(self.db,self.owner,self.at)
        assert not r['complete'] and r['application_queue']['unknown_age']==1
        assert r['awaiting_recorded_result']['unknown_age']==1 and m.status(r)=='unknown'
    def test_foreign_result_cannot_hide_owned_wait(self):
        foreign=self.db.companies.add({'name':'delay isolated foreign'})
        self.db.execute('update companies set cid=%s where id=%s',self.cid,foreign)
        self.addCleanup(lambda:self.db.execute('delete from companies where id=%s',foreign))
        camp=create_txnid('C'*22);self.event(camp,'Injection',500);self.event(camp,'Delivery',100,cid=foreign)
        r=m.collect(self.db,self.owner,self.at)
        assert r['awaiting_recorded_result']['count']==1 and r['awaiting_recorded_result']['oldest_age_seconds']==500
    def test_duplicate_injections_caps_and_inconsistent_queue(self):
        from unittest.mock import patch
        camp=create_txnid('D'*22);self.event(camp,'Injection',800);self.event(camp,'Injection',700)
        assert m.collect(self.db,self.owner,self.at)['awaiting_recorded_result']['count']==1
        self.event(camp,'Delivery',600);self.queue(camp)
        assert m.collect(self.db,self.owner,self.at)['inconsistent_queued_results']==1
        with patch.object(m,'MAX_EVENTS',1):assert not m.collect(self.db,self.owner,self.at)['complete']

    def test_feedback_copies_metadata_only_from_its_owner(self):
        from api.events import write_txnsend
        foreign=self.db.companies.add({'name':'feedback foreign'})
        self.addCleanup(lambda:self.db.execute('delete from companies where id=%s',foreign))
        camp=create_txnid('E'*22)
        self.event(camp,'Injection',100);self.event(camp,'Injection',50,cid=foreign)
        self.db.execute("update txnsends set data=data || %s where id=%s",{'to':'foreign-secret@example.test'},self.ids[-1])
        write_txnsend(self.db,self.cid,parse_txnid(camp)[0],'send','250 accepted')
        row=self.db.row("select id,data from txnsends where cid=%s and msgid=%s and data->>'event'='Delivery'",self.cid,parse_txnid(camp)[0])
        assert row and row[1]['to']=='private-recipient@example.test'
        self.ids.append(row[0])
    def test_engagement_update_cannot_touch_another_owner_with_same_message_id(self):
        from api.events import write_txn
        foreign=self.db.companies.add({'name':'engagement foreign'})
        self.addCleanup(lambda:self.db.execute('delete from companies where id=%s',foreign))
        camp=create_txnid('F'*22);msgid=parse_txnid(camp)[0]
        self.event(camp,'Injection',100);self.event(camp,'Injection',50,cid=foreign)
        try:
            write_txn(self.db,'private-recipient@example.test','open','tx-'+self.cid,'delay-ownership',msgid,'','','',self.owner,'',None,'',0,True,'','')
            owned=self.db.single('select data from txnsends where id=%s',self.ids[0])
            other=self.db.single('select data from txnsends where id=%s',self.ids[1])
            assert owned.get('open') is True and not other.get('open')
        finally:
            self.db.execute('delete from txnlogs where msgid=%s',msgid)
            self.db.execute("delete from txnstats where tag='delay-ownership'")

    def test_completed_preview_without_id_is_outside_pending_tracking_but_broken_injection_is_unknown(self):
        import shortuuid
        for status in ('Sent','Queued'):
            key=shortuuid.uuid();self.ids.append(key)
            self.db.execute('insert into txnsends(id,cid,ts,msgid,data) values(%s,%s,%s,null,%s)',key,self.cid,self.at.replace(tzinfo=None),{'event':'Injection','status':status})
        result=m.collect(self.db,self.owner,self.at)
        assert result['invalid_event_identities']==1 and not result['complete']
        self.db.execute('delete from txnsends where id=%s',self.ids[-1])
        assert m.collect(self.db,self.owner,self.at)['complete']
