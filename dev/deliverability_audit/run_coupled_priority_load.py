#!/usr/bin/env python3
"""Native priority load against real EDCOM HTTP, contact state and PostgreSQL."""
import io
import json
import os
from pathlib import Path
import socket
import sys
import time
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler
import run_native_priority_load as load
import run_velocity_service as fixture


def main():
    print("Starting isolated coupled priority fixture",flush=True)
    if os.environ.get('EDCOM_REAL_COUPLED_FIXTURE')!='1' or os.environ.get('EDCOM_DISPOSABLE_VOLUME_CHECK')!='1':
        raise SystemExit('Explicit disposable real-coupled fixture required')
    import psycopg2.extensions
    dsn=psycopg2.extensions.parse_dsn(os.environ['postgres_conn'])
    dsn['host']=socket.gethostbyname(dsn['host'])
    os.environ['postgres_conn']=psycopg2.extensions.make_dsn(**dsn)
    for key in ('redis_host','queue_host'):
        if os.environ.get(key):os.environ[key]=socket.gethostbyname(os.environ[key])
    os.environ['SYNC_TASKS']='1'
    sys.path.insert(0,'/')
    from api.app import application
    from api.shared.db import open_db
    from api.shared import contacts
    from falcon import testing
    client=testing.TestClient(application)
    with open_db() as db:
        cookie=db.cookies.find_one({'admin':False})
        cid=cookie['cid']
        db.execute('insert into sinks(id,cid,data) values(%s,%s,%s)','fixture-sink',cid,{'name':'coupled priority fixture','accesskey':fixture.KEY})
        db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)','fixture-send',cid,{'name':'coupled priority fixture','lists':[],'supplists':[]})
        db.execute('insert into native_unsubscribe_keys(sink_id,signing_key) values(%s,%s)','fixture-sink','11'*32)
    headers={'X-Auth-UID':cookie['uid'],'X-Auth-Cookie':cookie['id']}
    response=client.simulate_post('/api/lists',headers=headers,json={'name':'owned isolated priority load'})
    assert response.status_code==201,response.status
    lid=response.json['id']
    addresses=['bulk-%d-%d@recipient.fixture.invalid'%(batch,n) for batch in range(32) for n in range(20)]
    addresses+=['urgent-%d@recipient.fixture.invalid'%n for n in range(17)]
    blocked='blocked-urgent@recipient.fixture.invalid'
    for address in addresses+[blocked]:
        response=client.simulate_post('/api/lists/'+lid+'/feed',headers=headers,json={'email':address})
        assert response.status_code==200,response.status
    with open_db() as db:
        contacts.update(db,cid,{'email':blocked,'cmd':'unsub','campid':'fixture-send'})
        assert db.single('select unsubscribed from unsublogs where cid=%s and email=%s',cid,blocked) is True
    os.environ['EDCOM_PRIORITY_BLOCKED_RECIPIENT']=blocked

    def observed_app(environ,start_response):
        path=environ.get('PATH_INFO','')
        raw=environ['wsgi.input'].read(int(environ.get('CONTENT_LENGTH') or 0))
        environ['wsgi.input']=io.BytesIO(raw)
        doc=json.loads(raw) if raw else None
        statuses=[]
        def started(status,headers,exc_info=None):
            statuses.append(int(status.split()[0]))
            return start_response(status,headers,exc_info)
        result=application(environ,started)
        try:parts=list(result)
        finally:
            if hasattr(result,'close'):result.close()
        assert statuses[0]<400,'Real EDCOM rejected native fixture request'
        if doc:
            with fixture.lock:
                if path.endswith('/finish'):fixture.outcomes.append(doc)
                elif path.startswith('/api/delivery-admissions/'):fixture.admissions.append(doc)
        return parts
    class QuietHandler(WSGIRequestHandler):
        def log_message(self,*args):pass
    class RealEDCOMServer(WSGIServer):
        def __init__(self,address,unused):
            super().__init__(address,QuietHandler)
            self.set_app(observed_app)
    fixture.ThreadingHTTPServer=RealEDCOMServer

    def final_check():
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            with open_db() as db:
                sent=db.single("select count(*) from delivery_admissions where sink_id=%s and status='sent'",'fixture-sink')
                blocked_count=db.single("select count(*) from delivery_admissions where sink_id=%s and status='blocked'",'fixture-sink')
                batches=db.single('select count(*) from native_feedback_batches where sink_id=%s','fixture-sink')
                unexplained=db.single("select count(*) from native_feedback_batches where sink_id=%s and status!='applied'",'fixture-sink')
            if sent==657 and blocked_count==1 and batches and unexplained==0:
                assert blocked not in load.received
                print(json.dumps({'real_edcom_admission_assertions':'passed','sent_admissions':sent,
                    'blocked_transactional_class_deliveries':0,'blocked_admissions':blocked_count,
                    'feedback_batches_applied':batches,'unexplained_feedback_batches':0}),flush=True)
                return
            time.sleep(.1)
        raise AssertionError('Real database admissions/feedback did not reconcile')
    if os.environ.get('EDCOM_UI_REAL_NATIVE_CALLER')=='1':
        import base64
        from api.shared.utils import MPDictReader, MPDictWriter
        from api.shared.segments import get_segment_rows
        from api.shared.send import send_backend_mail
        with open_db() as db:
            company=db.companies.get(cid)
            db.execute('update frontends set data=data||%s where id=%s',{'bodydomain':'127.0.0.2','usedkim':False},company['frontend'])
            db.execute('update sinks set data=data||%s where id=%s',{'url':'http://127.0.0.1:81','failed_update':False},'fixture-sink')
            db.execute('insert into policies(id,cid,data) values(%s,%s,%s)','fixture',cid,{'published':{'domains':'*','sinks':[{'sink':'fixture-sink','pct':100}]}})
        route={'id':'ui-isolated-native-route','cid':cid,'published':{'rules':[{'domaingroup':'','splits':[{'policy':'fixture','pct':100}]}]}}
        def real_caller(command):
            recipients=[row['Email'] for row in MPDictReader(io.BytesIO(base64.b64decode(command['listdata'])))]
            with open_db() as db:
                assert db.get_cid() is None, "Mirror the worker/native caller database scope"
                selected=get_segment_rows(db,cid,0,[lid],1,rowset=set(recipients))
                assert {row['Email'][0] for row in selected}==set(recipients),'Real audience selector differs from independent fixture'
                if command['deliveryclass']=='bulk':
                    encoded=io.BytesIO();writer=MPDictWriter(encoded,['Email']);writer.writeheader()
                    for row in selected:writer.writerow({'Email':row['Email'][0]})
                    command={**command,'listdata':base64.b64encode(encoded.getvalue()).decode()}
                    return fixture.request('http://127.0.0.1:81/send-lists',command)
                for row in selected:
                    assert send_backend_mail(db,cid,route,command['template'],command['from'],command['returnpath'],
                        'sender.fixture.invalid','',row['Email'][0],row['Email'][0],command['subject'],campid='fixture-send',
                        delivery_class=command['deliveryclass'],raise_err=True) is False
            return 200,b''
        load.submit_command=real_caller
    load.final_check=final_check
    load.main()
    assert Path('/results/edcom-native-priority-load.json').is_file(),'Missing durable load receipt'


if __name__=='__main__':
    main()
