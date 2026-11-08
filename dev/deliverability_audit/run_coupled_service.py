#!/usr/bin/env python3
"""Couple the actual Velocity executable to the real EDCOM WSGI app and fixture DB."""
import io
import json
import os
from pathlib import Path
import socket
import sys
from wsgiref.simple_server import WSGIServer,WSGIRequestHandler
import run_velocity_service as fixture
from callback_receipts import CallbackLedger


def main():
    if os.environ.get('EDCOM_REAL_COUPLED_FIXTURE')!='1' or os.environ.get('EDCOM_DISPOSABLE_VOLUME_CHECK')!='1':
        raise SystemExit('Explicit disposable coupled fixture required')
    # Resolve private fixture services before installing the synthetic SMTP DNS.
    import psycopg2.extensions
    dsn=psycopg2.extensions.parse_dsn(os.environ['postgres_conn'])
    dsn['host']=socket.gethostbyname(dsn['host']);os.environ['postgres_conn']=psycopg2.extensions.make_dsn(**dsn)
    for key in ('redis_host','queue_host'):
        if os.environ.get(key):os.environ[key]=socket.gethostbyname(os.environ[key])
    os.environ['SYNC_TASKS']='1'
    sys.path.insert(0,'/')
    from api.app import application
    from api.shared.db import open_db
    from falcon import testing
    client=testing.TestClient(application)
    with open_db() as db:
        cookie=db.cookies.find_one({'admin':False});cid=cookie['cid']
        fixture.FIXTURE_OWNER=cid
        db.execute('insert into sinks(id,cid,data) values(%s,%s,%s)','fixture-sink',cid,{'name':'coupled fixture','accesskey':fixture.KEY})
        db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)','fixture-send',cid,{'name':'coupled fixture','lists':[],'supplists':[]})
        db.execute('insert into native_unsubscribe_keys(sink_id,signing_key) values(%s,%s)','fixture-sink','11'*32)
    headers={'X-Auth-UID':cookie['uid'],'X-Auth-Cookie':cookie['id']}
    created=client.simulate_post('/api/lists',headers=headers,json={'name':'coupled native fixture'})
    assert created.status_code==201,created.text
    lid=created.json['id']
    for address in ('owned@recipient.fixture.invalid','control@recipient.fixture.invalid'):
        response=client.simulate_post('/api/lists/'+lid+'/feed',headers=headers,json={'email':address})
        assert response.status_code==200,response.text

    fixture.callback_ledger = CallbackLedger()
    fixture.successful_outcomes = 0
    fixture.rejected_outcomes = 0
    fixture.unknown_outcomes = 0

    def observe_database():
        with open_db() as db:
            with fixture.lock:
                fixture.blocked.clear()
                for address in ('owned@recipient.fixture.invalid','control@recipient.fixture.invalid'):
                    retained=db.single('select unsubscribed from unsublogs where cid=%s and email=%s',cid,address)
                    props=db.single(f'select props from contacts."contacts_{cid}" where email=%s',address) or {}
                    if retained:
                        assert props.get('Unsubscribed')==['true'],'Retained/profile suppression mismatch'
                        fixture.blocked.add(address)
                for event_id, in db.execute("select event_id from native_feedback_events where sink_id=%s and status='applied'",'fixture-sink'):
                    fixture.event_ids.add(event_id)

    def observed_app(environ,start_response):
        path=environ.get('PATH_INFO','')
        doc=None
        if environ.get('REQUEST_METHOD')=='POST' and environ.get('CONTENT_TYPE','').startswith('application/json'):
            raw=environ['wsgi.input'].read(int(environ.get('CONTENT_LENGTH') or 0))
            environ['wsgi.input']=io.BytesIO(raw);doc=json.loads(raw)
        response_status=[]
        def started(status,headers,exc_info=None):
            response_status.append(int(status.split()[0]));return start_response(status,headers,exc_info)
        result=application(environ,started)
        try:parts=list(result)
        finally:
            if hasattr(result,'close'):result.close()
        if doc is not None:
            assert response_status[0]<400,'Real EDCOM rejected fixture API request'
            with fixture.lock:
                if path.startswith('/api/delivery-admissions/'):
                    if path.endswith('/finish'):
                        if fixture.callback_ledger.record('finish',doc):
                            fixture.outcomes.append(doc)
                            if doc['outcome']=='sent':fixture.successful_outcomes+=1
                            elif doc['outcome']=='rejected':fixture.rejected_outcomes+=1
                            else:fixture.unknown_outcomes+=1
                    elif fixture.callback_ledger.record('admission',doc):
                        fixture.admissions.append(doc)
                elif path.startswith('/api/events/'):
                    fixture.batches[doc['batch_id']]=True
            observe_database()
        return parts

    class QuietHandler(WSGIRequestHandler):
        def log_message(self,*args):pass
    class RealEDCOMServer(WSGIServer):
        # One WSGI worker, matching production's synchronous worker semantics.
        def __init__(self,address,ignored_handler):
            super().__init__(address,QuietHandler);self.set_app(observed_app)
    fixture.ThreadingHTTPServer=RealEDCOMServer
    fixture.main()
    with open_db() as db:
        assert db.single('select unsubscribed from unsublogs where cid=%s and email=%s',cid,'owned@recipient.fixture.invalid') is True
        assert db.single('select true from unsublogs where cid=%s and email=%s and unsubscribed',cid,'control@recipient.fixture.invalid') is None
        assert db.single("select count(*) from delivery_admissions where sink_id=%s and status='sent'",'fixture-sink')==3
        assert db.single("select count(*) from delivery_admissions where sink_id=%s and status='blocked'",'fixture-sink')==1
        assert db.single("select count(*) from native_feedback_batches where sink_id=%s and status!='applied'",'fixture-sink')==0
        assert db.lists.get(lid)['unsubscribed']==1
        print(json.dumps({'real_edcom_storage_assertions':'passed','sent_admissions':3,'blocked_admissions':1,
            'unexplained_batches':0,'control_unsubscribed':False,'suppressed_list_count':1}))

if __name__=='__main__':main()
