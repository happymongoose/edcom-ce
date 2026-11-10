"""Real Native /send-lists, MIME and click callbacks against disposable EDCOM."""
import base64,io,json,os,re,time,urllib.request,urllib.error
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
import run_coupled_service as coupled
import run_velocity_service as fixture

original=fixture.request
checked=False
sequence=0
kind=os.environ.get('UI_LINK_ACTION_KIND','bulk')
assert kind in ('bulk','funnel','automation','transactional')
first_id='fixture-send'
automation=None

def send_count(db):
    return db.single('select coalesce(sum(send),0) from hourstats where campcid=%s',fixture.FIXTURE_OWNER)

def request(url,body=None,method=None):
    global checked,sequence,first_id,automation
    from api.shared.db import open_db
    from api.shared.utils import raw_to_html,MPDictWriter,create_txnid
    import shortuuid
    from api.shared.segments import get_segment_rows
    if url.endswith('/send-addr'):
        sequence+=1
        cid=fixture.FIXTURE_OWNER
        with open_db() as db:
            if sequence==1:
                from api.shared.contacts import update_tags
                update_tags(db,cid,[body['email']],['old'],[])
                db.execute('update campaigns set data=data||%s where id=%s',{'send':0,'delivered':0,'hard':0,'soft':0},'fixture-send')
                if kind=='funnel':
                    data=db.single('delete from campaigns where id=%s returning data','fixture-send')
                    db.execute('insert into messages(id,cid,data) values(%s,%s,%s)','fixture-send',cid,data)
                elif kind=='automation':
                    aid,eid,first_id=[shortuuid.uuid() for _ in range(3)]
                    contact=db.single(f'select contact_id from contacts."contacts_{cid}" where email=%s',body['email'])
                    db.execute('insert into automations(id,cid,data) values(%s,%s,%s)',aid,cid,{'name':'Owned Native automation click fixture'})
                    db.execute('insert into automation_enrolments(id,cid,automation_id,contact_id,contact_email,data) values(%s,%s,%s,%s,%s,%s)',eid,cid,aid,contact,body['email'],{'status':'ready'})
                    db.execute("insert into automation_step_runs(id,cid,automation_id,enrolment_id,contact_id,node_id,node_type,data) values(%s,%s,%s,%s,%s,'send','send_email',%s)",first_id,cid,aid,eid,contact,{'sent':True,'automation_email_id':'owned-email'})
                    automation=(aid,eid,contact)
                elif kind=='transactional':
                    tag=shortuuid.uuid();db.execute('insert into txntags(id,cid,tag) values(%s,%s,%s)',tag,cid,'owned transaction')
                    first_id=create_txnid(tag)
            # Use the real selector and encoder used by the management caller.
            lists=[row[0] for row in db.execute('select id from lists where cid=%s',cid)]
            selected=get_segment_rows(db,cid,0,lists,1,rowset={body['email']})
            assert {row['Email'][0] for row in selected}=={body['email']}
            encoded=io.BytesIO();writer=MPDictWriter(encoded,['Email']);writer.writeheader()
            for row in selected:writer.writerow({'Email':row['Email'][0]})
            template=body['template']+'<a href="http://127.0.0.2/owned-destination" data-edcom-add-tags=\'["native link clicked"]\' data-edcom-remove-tags=\'["old"]\'>Owned action</a>'
            identity=first_id if sequence==1 else 'fixture-send'
            template,_=raw_to_html(db,cid,template,'',identity,True,False)
        command={**body,'id':identity,'template':template,'sendid':'owned-link-'+str(sequence),'deliveryclass':'bulk',
            'domaincounts':{'recipient.fixture.invalid':1},'listdata':base64.b64encode(encoded.getvalue()).decode()}
        command.pop('email',None);command.pop('to',None)
        result=original('http://127.0.0.1:81/send-lists',command)
        if sequence==4:
            deadline=time.monotonic()+20
            while time.monotonic()<deadline:
                with open_db() as db:
                    count=send_count(db)
                if count==3:break
                time.sleep(.1)
            else:raise AssertionError('Native send feedback did not reconcile before stopping the fixture')
        return result
    if not checked and url.startswith('http://127.0.0.2/l?') and parse_qs(urlsplit(url).query).get('t')==['unsub']:
        checked=True
        recipient,raw=fixture.messages[0]
        parsed=BytesParser(policy=policy.default).parsebytes(raw)
        html=parsed.get_payload(decode=True).decode()
        assert 'data-edcom-' not in html
        click=re.search(r'href="([^"]+)"[^>]*>Owned action',html).group(1).replace('&amp;','&')
        assert parse_qs(urlsplit(click).query)['l'][0].startswith('la-')
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args):return None
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        for _ in range(2):
            try:opener.open(click,timeout=10)
            except urllib.error.HTTPError as error:
                assert error.code==301 and error.headers['Location']=='http://127.0.0.2/owned-destination'
            else:raise AssertionError('Expected tracked redirect')
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            with open_db() as db:
                cid=fixture.FIXTURE_OWNER
                tags=[row[0] for row in db.execute(f'select value from contacts."contact_values_{cid}" where type=\'tag\' and contact_id=(select contact_id from contacts."contacts_{cid}" where email=%s)',recipient)]
            if 'native link clicked' in tags:break
            time.sleep(.1)
        else:raise AssertionError('Native click feedback did not apply saved action')
        assert tags.count('native link clicked')==1 and 'old' not in tags
        print('Real audience encoder, /send-lists, received MIME and Native click tag readback passed',flush=True)
    result=original(url,body,method)
    if result[1].get('X-EDCOM-Unsubscribe-Applied')=='1':
        # The original fixture observer refreshes on JSON feedback callbacks.
        # Read the synchronous form receipt directly, rather than racing the
        # next asynchronous callback before checking its in-memory mirror.
        with open_db() as db:
            cid=fixture.FIXTURE_OWNER;recipient='owned@recipient.fixture.invalid'
            assert db.single('select unsubscribed from unsublogs where cid=%s and email=%s',cid,recipient) is True
            props=db.single(f'select props from contacts."contacts_{cid}" where email=%s',recipient)
            assert props.get('Unsubscribed')==['true']
        with fixture.lock:fixture.blocked.add(recipient)
    return result

fixture.request=request
coupled.main()
assert checked,'Received link was not exercised'
from api.shared.db import open_db
with open_db() as db:
    table='messages' if kind=='funnel' else 'campaigns'
    counters=db.single('select data from '+table+' where id=%s','fixture-send')
    wanted=2 if kind in ('automation','transactional') else 3
    assert counters['send']==wanted and counters['delivered']==wanted and counters['hard']==0 and counters['soft']==0,counters
    if kind in ('bulk','funnel'):assert counters['clicked']==1 and counters['clicked_all']==2,counters
    elif kind=='automation':
        aid,eid,contact=automation
        assert db.single("select count(*) from automation_email_events where cid=%s and automation_id=%s and enrolment_id=%s and contact_id=%s and event_type='click'",fixture.FIXTURE_OWNER,aid,eid,contact)==1
        from api.automations import _evaluate_automation_condition_item
        for condition,expected in (('clicked_any_automation_email',True),('not_clicked_any_automation_email',False)):
            assert _evaluate_automation_condition_item(db,fixture.FIXTURE_OWNER,aid,eid,contact,{'type':condition},0)['result'] is expected
    else:
        assert db.row('select sum(send),sum(click),sum(click_all) from txnstats where cid=%s and tag=%s',fixture.FIXTURE_OWNER,'owned transaction')==(1,1,2)
    stats=db.row('select coalesce(sum(send),0),coalesce(sum(click),0),bool_and(campcid=%s) from hourstats where campcid=%s',fixture.FIXTURE_OWNER,fixture.FIXTURE_OWNER)
    # Automation engagement belongs to automation_email_events, not campaign
    # click counters. Transport send counters remain account-attributed.
    assert stats==(3,0 if kind=='automation' else 1,True),stats
    print('Native campaign counters and account-attributed hourstats reconciled:',stats,flush=True)
Path('/results/edcom-link-actions-native-'+kind+'.json').write_text(json.dumps({'status':'passed','kind':kind,'transport':'real Native /send-lists','received_mime':True,'click_feedback_tag_readback':True,'duplicate_click_idempotent':True,'public_egress':False}))
