"""Read-only, account-owned marketing message logs. No send/retry side effects."""
import csv
import json
import os
import zipfile
from datetime import datetime
from email.utils import parseaddr
import dateutil.parser
import falcon
import shortuuid
from .shared.crud import check_noadmin
from .shared.db import open_db
from .shared.s3 import s3_write_stream
from .shared.tasks import tasks, HIGH_PRIORITY
from .shared.utils import get_webroot, run_task

KINDS = {'broadcast':'Broadcast', 'automation':'Automation', 'funnel':'Funnel'}


def snapshot(db, cid, send_id, delivery_id, subject, sender):
    name, address = parseaddr(sender)
    db.execute('''insert into message_log_snapshots(cid,send_id,delivery_id,data)
        values(%s,%s,%s,%s) on conflict do nothing''', cid, send_id, delivery_id,
        {'subject':subject, 'fromname':name, 'fromemail':address})


def stamp(value):
    if value is None:return None
    if isinstance(value,str):return value
    return value.isoformat()+('Z' if value.tzinfo is None else '')


def parameters(req):
    page=req.get_param_as_int('page') or 1
    if not 1<=page<=1000000:raise falcon.HTTPBadRequest(title='Invalid page')
    search=(req.get_param('search') or '').strip()
    source=(req.get_param('source') or '').strip()
    if len(search)>250 or len(source)>100:raise falcon.HTTPBadRequest(title='Search is too long')
    dates=[]
    for field in ('start','end'):
        value=req.get_param(field)
        try:
            parsed=dateutil.parser.isoparse(value) if value else None
            if parsed:
                from datetime import timezone
                parsed=parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
                parsed=parsed.replace(tzinfo=None)
        except (ValueError,TypeError,OverflowError):raise falcon.HTTPBadRequest(title='Invalid date/time')
        dates.append(parsed)
    if all(dates) and dates[0]>dates[1]:raise falcon.HTTPBadRequest(title='Start must precede end')
    return page,search,source,*dates


def query(db,cid,kind,search='',source='',start=None,end=None,page=1,page_size=10):
    if kind not in KINDS:raise falcon.HTTPNotFound()
    if kind=='automation':
        common='''with base as (
            select r.id as send_id,lower(coalesce(r.data->>'recipient_email',e.contact_email)) as email,
                (r.data->>'created')::timestamp as ts,r.automation_id as source_id,
                coalesce(a.data->>'name','Deleted automation') as source_name,
                coalesce(r.data->'subject_assignment'->>'subject',r.data->>'subject','') as subject,r.data || jsonb_build_object('_contact_id',r.contact_id) as details
            from automation_step_runs r
            join automation_enrolments e on e.cid=r.cid and e.automation_id=r.automation_id and e.id=r.enrolment_id
            left join automations a on a.cid=r.cid and a.id=r.automation_id
            where r.cid=%s and r.node_type='send_email'
        )'''
        params=[cid]
    else:
        table='campaigns' if kind=='broadcast' else 'messages'
        source_id='s.id' if kind=='broadcast' else "s.data->>'funnel'"
        source_name="s.data->>'name'" if kind=='broadcast' else "concat_ws(' / ',f.data->>'name',s.data->>'name')"
        parent='' if kind=='broadcast' else "left join funnels f on f.cid=s.cid and f.id=s.data->>'funnel'"
        ownership='' if kind=='broadcast' else 'and not exists(select 1 from campaigns owner where owner.id=s.id)'
        common=f'''with sources as (
            select s.id,s.data-'parts'-'rawText'-'bodyStyle' as data,{source_id} as source_id,{source_name} as source_name
            from {table} s {parent} where s.cid=%s
                and not exists(select 1 from automation_step_runs r where r.id=s.id)
                {ownership}
        ), activity as (
            select d.send_id,d.email,d.created_at::timestamp as ts from delivery_admissions d
                join sources s on s.id=d.send_id where d.cid=%s
            union all select c.campid,lower(c.email),c.ts from camplogs c join sources s on s.id=c.campid
            union all select l.campid,lower(c.email),null::timestamp
                from contacts."contact_send_logs_{cid}" l join sources s on s.id=l.campid
                join contacts."contacts_{cid}" c on c.contact_id=l.contact_id
        ), base as (
            select x.send_id,x.email,min(x.ts) as ts,s.source_id,s.source_name,
                coalesce(s.data->>'subject','') as subject,s.data as details
            from activity x join sources s on s.id=x.send_id
            group by x.send_id,x.email,s.source_id,s.source_name,s.data
        )'''
        params=[cid,cid]
    conditions=[]
    if search:
        conditions.append("(email ilike %s or subject ilike %s or source_name ilike %s or details->>'fromemail' ilike %s or details->>'fromname' ilike %s or exists(select 1 from message_log_snapshots ms where ms.cid=%s and ms.send_id=base.send_id and ms.data->>'subject' ilike %s))")
        params.extend(['%'+search+'%']*5+[cid,'%'+search+'%'])
    if source:conditions.append('source_id=%s');params.append(source)
    if start:conditions.append('ts>=%s');params.append(start)
    if end:conditions.append('ts<=%s');params.append(end)
    where=' where '+' and '.join(conditions) if conditions else ''
    common+=', matching as (select * from base'+where+') '
    total=db.single(common+'select count(*) from matching',*params)
    rows=list(db.execute(common+'''select send_id,email,ts,source_id,source_name,subject,details from matching
        order by ts desc nulls last,send_id,email limit %s offset %s''',*params,page_size,(page-1)*page_size))
    records=[message(db,cid,kind,*row) for row in rows]
    sources=list(db.execute('select id,data->>\'name\' from '+('automations' if kind=='automation' else 'campaigns' if kind=='broadcast' else 'funnels')+' where cid=%s order by lower(data->>\'name\')',cid))
    return {'records':records,'total':total,'page_size':page_size,'sources':[{'id':i,'name':n or i} for i,n in sources]}


def message(db,cid,kind,send_id,email,ts,source_id,source_name,subject,data):
    attempts=list(db.execute('''select sink_id,delivery_id,status,reason,created_at,updated_at
        from delivery_admissions where cid=%s and send_id=%s and email=%s order by created_at limit 101''',cid,send_id,email))
    latest_snapshot=db.single('''select s.data from message_log_snapshots s where s.cid=%s and s.send_id=%s
        and exists(select 1 from delivery_admissions d where d.cid=s.cid and d.send_id=s.send_id
            and d.delivery_id=s.delivery_id and d.email=%s) order by s.created_at desc limit 1''',cid,send_id,email)
    provider=data.get('delivery_provider','edcom')
    record={'id':kind+':'+send_id+':'+email,'message_id':send_id,'to':email,'subject':subject,
        'fromname':data.get('fromname',''),'fromemail':data.get('fromemail') or data.get('returnpath',''),
        'ts':stamp(ts),'source_id':source_id,'source_name':source_name,'provider':'Velocity' if provider=='edcom' else provider.title(),
        'open':False,'click':False,'unsub':False,'complaint':False,'history':[], 'event_count':0}
    if latest_snapshot:record.update(latest_snapshot)
    elif kind!='automation':record['history_note']='Historical metadata is incomplete. The subject and sender shown are from the retained message definition. Funnel engagement can combine repeated sends of the same message to this person.'
    history=[]
    for i,a in enumerate(attempts[:100]):
        status={'sent':'Accepted by recipient server','admitted':'Sending','rejected':'Rejected','unknown':'Submission unconfirmed','blocked':'Suppressed'}[a[2]]
        history.append({'id':'admission:'+str(i),'ts':stamp(a[5]),'event':status,'status':a[3] or ''})
    if kind=='automation':
        events=list(db.execute('''select id,event_type,ts,data from automation_email_events
            where cid=%s and send_step_run_id=%s and lower(contact_email)=%s
                and contact_id=%s and automation_id=%s and automation_email_id=%s
            order by ts limit 101''',cid,send_id,email,data.get('_contact_id'),source_id,data.get('automation_email_id')))
        for ident,event,when,event_data in events:
            record['open']|=event=='open';record['click']|=event=='click'
            item={'id':ident,'ts':stamp(when),'event':event.title()}
            if provider=='edcom':
                # Native engagement reports retain the activity hour. Its receipt
                # timestamp is exact and must not appear to precede this send.
                created=(event_data or {}).get('created')
                try:received=dateutil.parser.isoparse(created) if created else None
                except (ValueError,TypeError,OverflowError):received=None
                if received is not None:
                    item.update(ts=stamp(received),event=event.title()+' recorded',
                        status='Time recorded by EDCOM. Provider activity is grouped by hour.')
                else:
                    item['status']='Provider activity hour; the exact event time was not recorded.'
            history.append(item)
        if data.get('status')=='failed' or data.get('status')=='deferred' or data.get('suppressed'):
            history.append({'id':'step:'+send_id,'ts':data.get('failed_at') or stamp(ts),
                'event':'Held' if data.get('failure_status')=='held' else data.get('status','Suppressed').title(),
                'error':data.get('error') or data.get('suppression_reason') or data.get('throttle_reason','')})
        record['automation_email_name']=data.get('automation_email_name','')
    else:
        events=list(db.execute('select cmd,ts,code from camplogs where campid=%s and lower(email)=%s order by ts limit 101',send_id,email))
        for i,(event,when,detail) in enumerate(events):
            record['open']|=event=='open';record['click']|=event=='click';record['unsub']|=event=='unsub';record['complaint']|=event=='complaint'
            history.append({'id':'event:'+str(i),'ts':stamp(when),'event':event.title(),'status':detail or ''})
        # Native sends historically record unique per-contact sends separately.
        record['open']|=bool(db.single(f'''select true from contacts."contact_open_logs_{cid}" l
            join contacts."contacts_{cid}" c on c.contact_id=l.contact_id
            where l.campid=%s and lower(c.email)=%s limit 1''',send_id,email))
        record['click']|=bool(db.single(f'''select true from contacts."contact_click_logs_{cid}" l
            join contacts."contacts_{cid}" c on c.contact_id=l.contact_id
            where l.campid=%s and lower(c.email)=%s limit 1''',send_id,email))
    transport_types=('soft','hard','defer','err','unsub','complaint')
    shapes=[json.dumps({bucket:[{'c':send_id,'t':event}]})
        for bucket in ('events','statevents') for event in transport_types]
    feedback=list(db.execute('''select payload,updated_at,sink_id from native_feedback_batches where status='applied'
        and sink_id in (select sink_id from delivery_admissions where cid=%s and send_id=%s and email=%s)
        and payload @> any(%s::jsonb[]) order by created_at desc limit 30''',cid,send_id,email,shapes))
    transport=[]
    from .shared.send import unencrypt
    from .shared.native_tokens import verified_uid
    for payload,received_at,batch_sink in feedback:
        for bucket in ('events','statevents'):
            for ev in payload.get(bucket) or []:
                if ev.get('c')!=send_id or ev.get('t') not in transport_types:continue
                recipient=(ev.get('e') or '').lower()
                token=ev.get('u')
                if token and token.startswith('v1.') and token.split('.')[1]!=batch_sink:continue
                verified=verified_uid(db,send_id,token) if token else None
                decoded=unencrypt(verified) if verified else None
                if ev.get('u') and (not decoded or decoded.lower()!=email):continue
                if recipient and recipient!=email:continue
                if not recipient and not decoded:continue
                transport.append(dict(ev,_received_at=received_at))
    for i,ev in enumerate(transport[:100]):
        history.append({'id':'transport:'+str(i),'ts':stamp(ev['_received_at']),'event':{'soft':'Rejected','hard':'Bounced','defer':'Deferred','err':'Error','unsub':'Unsubscribed','complaint':'Complained'}[ev['t']], 'error':ev.get('m',''),'status':'Time recorded by EDCOM.'})
        record['unsub']|=ev['t']=='unsub';record['complaint']|=ev['t']=='complaint'
    statuses={a[2] for a in attempts}
    accepted='sent' in statuses or bool(data.get('delivery_confirmed'))
    if accepted:status='Accepted by recipient server'
    elif data.get('failure_status')=='held':status='Held'
    elif data.get('status')=='failed':status='Failed'
    elif data.get('suppressed') or 'blocked' in statuses:status='Suppressed'
    elif 'unknown' in statuses or data.get('email_delivery_status')=='uncertain':status='Submission unconfirmed'
    elif 'admitted' in statuses:status='Sending'
    elif 'rejected' in statuses:status='Rejected'
    elif data.get('throttled') or data.get('status')=='deferred':status='Deferred'
    elif data.get('sent'):status='Submitted'
    else:status='Historical send recorded' if kind!='automation' else 'Not sent'
    if kind!='automation' and not accepted:
        if any(e[0]=='soft' for e in events):status='Soft bounced'
        if any(e[0]=='hard' for e in events):status='Bounced'
    if not accepted and transport and status in ('Rejected','Sending','Not sent'):
        if any(ev['t']=='defer' for ev in transport):status='Deferred'
    if record['click']:status='Clicked'
    elif record['open']:status='Opened'
    if any(ev['t']=='hard' for ev in transport) or data.get('provider_delivery_status')=='hard_bounce':status='Bounced'
    if record['unsub']:status='Unsubscribed'
    if record['complaint'] or data.get('provider_delivery_status')=='complaint':status='Complained';record['complaint']=True
    if data.get('provider_delivery_status')=='soft_bounce' and status not in ('Complained','Unsubscribed','Bounced'):status='Soft bounced'
    record['summary_status']=status
    record['event']=status
    record['display_open']=record['open'] or record['click']
    record['history']=sorted(history,key=lambda h:h.get('ts') or '')[-100:]
    record['event_count']=len(history)
    record['history_truncated']=len(attempts)>100 or len(history)>100
    record['history_count_unknown']=record['history_truncated']
    if kind=='funnel':
        record['history_note']=(record.get('history_note','')+' This row groups the recorded history of this funnel message for this recipient. The date is the first recorded activity; any retained sender/subject snapshot is from the latest handoff. Engagement cannot always be separated between repeated sends.').strip()
    if '{{' in record['subject']:
        record['history_note']=(record.get('history_note','')+' The stored subject contains personalization fields; the recipient-specific rendered subject may differ.').strip()
    record['last_event_at']=record['history'][-1]['ts'] if history else stamp(ts)
    record['status']=next((h.get('error') or h.get('status') for h in reversed(record['history']) if h.get('error') or h.get('status')),'No additional delivery detail recorded.')
    return record


class Log:
    def on_get(self,req,resp,kind):
        check_noadmin(req)
        page,search,source,start,end=parameters(req)
        db=req.context['db']
        resp.set_header('Cache-Control','no-store')
        req.context['result']=query(db,db.get_cid(),kind,search,source,start,end,page)


class Export:
    def on_post(self,req,resp,kind):
        check_noadmin(req)
        if kind not in KINDS:raise falcon.HTTPNotFound()
        _,search,source,start,end=parameters(req)
        db=req.context['db'];ident=shortuuid.uuid()
        path='exports/'+ident+'/'+kind+'-log.zip'
        export=db.exports.add({'name':KINDS[kind]+' Log','started_at':datetime.utcnow().isoformat()+'Z','url':get_webroot()+'/transfer/'+path})
        run_task(export_log,db.get_cid(),export,path,kind,search,source,stamp(start),stamp(end))
        req.context['result']={'id':export}


@tasks.task(priority=HIGH_PRIORITY)
def export_log(cid,exportid,path,kind,search,source,start,end):
    with open_db() as db:
        filename='/tmp/message-log-'+exportid+'.csv';zipname=filename+'.zip'
        try:
            count=0;page=1
            start=dateutil.parser.isoparse(start).replace(tzinfo=None) if start else None
            end=dateutil.parser.isoparse(end).replace(tzinfo=None) if end else datetime.utcnow()
            with open(filename,'w',newline='') as fp:
                fields=['Status','From','To','Subject','Date','Source','Provider','Opened','Clicked','Detail']
                writer=csv.writer(fp);writer.writerow(fields)
                while True:
                    result=query(db,cid,kind,search,source,start,end,page,200)
                    for r in result['records']:
                        cells=[r['summary_status'],r['fromemail'],r['to'],r['subject'],r['ts'],r['source_name'],r['provider'],r['display_open'],r['click'],r['status']]
                        writer.writerow([("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v) for v in cells])
                        count+=1
                    if page*200>=result['total']:break
                    page+=1
            with zipfile.ZipFile(zipname,'w',zipfile.ZIP_DEFLATED) as archive:archive.write(filename,kind+'-log.csv')
            with open(zipname,'rb') as fp:s3_write_stream(os.environ['s3_transferbucket'],path,fp)
            db.exports.patch(exportid,{'complete':True,'count':count,'size':os.path.getsize(zipname)})
        except Exception:
            db.exports.patch(exportid,{'error':'Message log export failed'})
            raise
        finally:
            for file in (filename,zipname):
                if os.path.exists(file):os.remove(file)
