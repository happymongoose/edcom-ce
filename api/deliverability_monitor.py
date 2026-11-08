"""System-admin reporting and isolated cron monitoring. No delivery mutations."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import secrets
import signal
import threading

import falcon

from . import deliverability_checks as checks
from .shared.db import open_db

LOCK = 720880581
MAX_SECONDS = 150

def now():
    return datetime.now(timezone.utc)

def stamp(value=None):
    return (value or now()).isoformat()

def parse(value):
    return datetime.fromisoformat(value) if value else None

def installed(db):
    return bool(db.single("select to_regclass('deliverability_monitor_runs')"))

def owner_config(owner):
    try:config=checks.configuration()
    except (ValueError,OSError,TypeError):return None,'Monitoring configuration is invalid; ask the server operator to review it.'
    if not config or config['owner_cid']!=owner:return None,'Monitoring is not configured for this administrator account.'
    return config,None

def authorise(req):
    if req.context.get('admin') is not True or req.context.get('impersonating') or req.context.get('api'):
        raise falcon.HTTPForbidden()
    return req.context['db'].get_cid()

def summary_state(row,at):
    row=dict(row or {})
    heartbeat=parse(row.get('last_tick_at'))
    row['scheduler_stale']=not heartbeat or at-heartbeat>timedelta(minutes=12)
    return row

def overview(db,owner,at=None):
    at=at or now();config,error=owner_config(owner)
    if not installed(db):return {'configured':False,'message':'Monitoring migration is not installed.'}
    if not config:return {'configured':False,'message':error}
    state=summary_state(db.single('select data from deliverability_monitor_state where owner_cid=%s',owner),at)
    latest=list(db.execute("""select distinct on(check_key) data,observed_at from deliverability_monitor_observations
        where owner_cid=%s order by check_key,observed_at desc limit 250""",owner))
    # The old singleton queue-age check was replaced by authenticated
    # per-sender observations. Keep its history, but do not display it beside
    # newer replacement results. A newer root inventory gap remains visible.
    replacements=[observed for data,observed in latest
                  if str(data.get('key','')).startswith('sender-queue:')]
    replaced_at=max(replacements) if replacements else None
    observations=[]
    for data,observed in latest:
        if data.get('key')=='sender-queue' and replaced_at is not None and observed<=replaced_at:
            continue
        data=dict(data);data['observed_at']=stamp(observed)
        cadence=checks.CADENCE.get(data['category'],900)
        data['stale']=at-observed>timedelta(seconds=cadence+900)
        data['last_observed_status']=data['status']
        if data['stale']:data['status']='stale'
        observations.append(data)
    observations.sort(key=lambda x:({'failure':0,'unknown':1,'unavailable':1,'stale':1,'warning':2,
        'not configured':3,'not applicable':4,'pass':5}.get(x['status'],3),x['asset'],x['key']))
    incidents=[dict(data,key=key) for key,data in db.execute(
        'select check_key,data from deliverability_monitor_incidents where owner_cid=%s order by check_key limit 250',owner)]
    history=[{'id':rid,'requested_at':stamp(requested),'started_at':stamp(started) if started else None,
        'finished_at':stamp(finished) if finished else None,'status':status,**data}
        for rid,requested,started,finished,status,data in db.execute("""select id,requested_at,started_at,finished_at,status,data
        from deliverability_monitor_runs where owner_cid=%s order by requested_at desc limit 30""",owner)]
    attention=state['scheduler_stale'] or any(x['status'] not in ('pass','not applicable') for x in observations) or not observations
    pending=next((x for x in history if x['status'] in ('queued','running')),None)
    due=parse(state.get('next_due_at'))
    return {'configured':True,'enabled':config['enabled'],'assets':checks.public_configuration(config),
        'state':state,'observations':observations,'incidents':incidents,'history':history,
        'attention_required':attention,'pending_run':pending,'next_expected_at':stamp(due) if due else None,
        'display_timezone':'Europe/London','limits':{'run_request_seconds':300,'scheduler_seconds':300,
        'run_timeout_seconds':MAX_SECONDS,'history_days':90},
        'message':'Monitoring observes and recommends. It never sends, delists, edits DNS or changes contact consent.'}

def run_detail(db,owner,run_id):
    if not isinstance(run_id,str) or len(run_id)!=32 or any(c not in '0123456789abcdef' for c in run_id):
        raise falcon.HTTPNotFound()
    row=db.row('select status,data,requested_at,finished_at from deliverability_monitor_runs where owner_cid=%s and id=%s',owner,run_id)
    if not row:raise falcon.HTTPNotFound()
    return {'id':run_id,'status':row[0],**row[1],'requested_at':stamp(row[2]),
        'finished_at':stamp(row[3]) if row[3] else None,
        'observations':[dict(data,observed_at=stamp(observed)) for data,observed in db.execute(
            'select data,observed_at from deliverability_monitor_observations where owner_cid=%s and run_id=%s order by check_key',owner,run_id)]}

def request_run(db,owner,actor,at=None):
    at=at or now();config,error=owner_config(owner)
    if not installed(db):raise falcon.HTTPServiceUnavailable(title='Monitoring migration required')
    if not config or not config['enabled']:raise falcon.HTTPConflict(title=error or 'Monitoring is disabled')
    with db.transaction():
        db.execute("insert into deliverability_monitor_state(owner_cid) values(%s) on conflict do nothing",owner)
        state=db.single('select data from deliverability_monitor_state where owner_cid=%s for update',owner)
        active=db.row("select id,status from deliverability_monitor_runs where owner_cid=%s and status in ('queued','running')",owner)
        if active:return {'id':active[0],'status':active[1],'deduplicated':True}
        last=parse(state.get('last_requested_at'))
        if last and at-last<timedelta(seconds=300):
            raise falcon.HTTPTooManyRequests(title='Please wait five minutes before requesting another run')
        rid=secrets.token_hex(16)
        db.execute("insert into deliverability_monitor_runs(id,owner_cid,status,data) values(%s,%s,'queued',%s)",
                   rid,owner,{'groups':list(checks.CADENCE),'source':'admin','actor':actor})
        db.execute('update deliverability_monitor_state set data=data || %s where owner_cid=%s',
                   {'last_requested_at':stamp(at)},owner)
        db.execute('insert into deliverability_monitor_audit(owner_cid,action,actor,data) values(%s,%s,%s,%s)',
                   owner,'run_requested',actor,{'run_id':rid})
    return {'id':rid,'status':'queued','deduplicated':False}

def acknowledge(db,owner,key,actor,reason):
    if not isinstance(key,str) or len(key)>512 or not isinstance(reason,str) or not 1<=len(reason.strip())<=500:
        raise falcon.HTTPBadRequest(title='An incident and a short acknowledgement reason are required')
    with db.transaction():
        data=db.single('select data from deliverability_monitor_incidents where owner_cid=%s and check_key=%s for update',owner,key)
        if not data:raise falcon.HTTPNotFound()
        if data.get('resolved_at'):raise falcon.HTTPConflict(title='This incident is already resolved')
        data=dict(data,acknowledgement={'actor':actor,'reason':reason.strip(),'at':stamp()})
        db.execute('update deliverability_monitor_incidents set data=%s where owner_cid=%s and check_key=%s',data,owner,key)
        db.execute('insert into deliverability_monitor_audit(owner_cid,action,actor,data) values(%s,%s,%s,%s)',
                   owner,'incident_acknowledged',actor,{'key':key,'reason':reason.strip()})
    return {'acknowledged':True,'continuing_failure_remains_visible':True}

def retire_legacy_queue_finding(db,owner,rid,replacement,at):
    legacy_at=db.single('select max(observed_at) from deliverability_monitor_observations where owner_cid=%s and check_key=%s',
                        owner,'sender-queue')
    if legacy_at is None or legacy_at>at:return
    old=db.single('select data from deliverability_monitor_incidents where owner_cid=%s and check_key=%s for update',
                  owner,'sender-queue')
    if not old or old.get('resolved_at'):return
    # Retirement is not a health pass. Preserve the old status and observations,
    # and audit exactly which replacement made this key obsolete.
    old=dict(old,resolved_at=stamp(at),resolution_reason='superseded_by_per_sender_telemetry',
             superseded_by=replacement)
    db.execute('update deliverability_monitor_incidents set data=%s where owner_cid=%s and check_key=%s',
               old,owner,'sender-queue')
    db.execute('insert into deliverability_monitor_audit(owner_cid,action,data) values(%s,%s,%s)',
               owner,'incident_superseded',{'key':'sender-queue','replacement_key':replacement,'run_id':rid})

def record_observation(db,owner,rid,row,at):
    key=row['key']
    db.execute("""insert into deliverability_monitor_observations(run_id,owner_cid,check_key,observed_at,data)
        values(%s,%s,%s,%s,%s)""",rid,owner,key,at,row)
    if key.startswith('sender-queue:') and row['category']=='operations':
        retire_legacy_queue_finding(db,owner,rid,key,at)
    prior=db.single('select data from deliverability_monitor_incidents where owner_cid=%s and check_key=%s for update',owner,key)
    if row['status']=='pass':
        if prior and not prior.get('resolved_at'):
            prior=dict(prior,resolved_at=stamp(at),last_observed=stamp(at),last_run_id=rid,last_status='pass')
            db.execute('update deliverability_monitor_incidents set data=%s where owner_cid=%s and check_key=%s',prior,owner,key)
            db.execute('insert into deliverability_monitor_audit(owner_cid,action,data) values(%s,%s,%s)',
                       owner,'incident_resolved',{'key':key,'run_id':rid})
        return
    if row['status']=='not applicable':return
    reopened=bool(prior and prior.get('resolved_at'))
    data={**(prior or {}),'first_observed':(prior or {}).get('first_observed',stamp(at)),
        'last_observed':stamp(at),'last_run_id':rid,'last_status':row['status'],'resolved_at':None,
        'title':row['title'],'asset':row['asset'],'severity':row['severity'],
        'episode_count':(prior or {}).get('episode_count',0)+(1 if not prior or reopened else 0)}
    if reopened:data.pop('acknowledgement',None)
    db.execute("""insert into deliverability_monitor_incidents(owner_cid,check_key,data) values(%s,%s,%s)
        on conflict(owner_cid,check_key) do update set data=excluded.data""",owner,key,data)
    if not prior or reopened:
        db.execute('insert into deliverability_monitor_audit(owner_cid,action,data) values(%s,%s,%s)',
                   owner,'incident_reopened' if reopened else 'incident_opened',{'key':key,'run_id':rid})

class MonitorTimeout(BaseException): pass

@contextmanager
def bounded():
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError('Monitoring must run in a separate scheduler process')
    def expired(signum,frame):raise MonitorTimeout()
    previous=signal.signal(signal.SIGALRM,expired)
    signal.alarm(MAX_SECONDS)
    try:yield
    finally:signal.alarm(0);signal.signal(signal.SIGALRM,previous)

def tick(config=None,runner=None,at=None):
    at=at or now()
    try:config=config or checks.configuration()
    except (ValueError,OSError,TypeError):return {'status':'invalid_configuration'}
    if not config or not config['enabled']:return {'status':'not_configured'}
    owner=config['owner_cid'];runner=runner or checks.collect
    with open_db() as db:
        if not installed(db):return {'status':'migration_required'}
        if not db.single('select pg_try_advisory_lock(%s)',LOCK):return {'status':'already_running'}
        try:
            with db.transaction():
                db.execute('insert into deliverability_monitor_state(owner_cid) values(%s) on conflict do nothing',owner)
                state=db.single('select data from deliverability_monitor_state where owner_cid=%s for update',owner)
                abandoned=list(db.execute("""update deliverability_monitor_runs set status='abandoned',finished_at=%s,
                    data=data || %s where owner_cid=%s and status='running' and started_at<%s returning id""",
                    at,{'error_code':'worker_interrupted'},owner,at-timedelta(seconds=MAX_SECONDS+60)))
                if abandoned:
                    state['last_error']='A previous monitoring process was interrupted; a new read-only run will retry.'
                active=db.row("select id,status,data from deliverability_monitor_runs where owner_cid=%s and status in ('queued','running') for update",owner)
                revision=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
                changed=state.get('configuration_revision')!=revision
                retry=state.get('retry_groups',{})
                due=[group for group,cadence in checks.CADENCE.items()
                     if changed or (group in retry and at>=parse(retry[group]))
                     or (group not in retry and (not state.get('completed_groups',{}).get(group)
                     or at-parse(state['completed_groups'][group])>=timedelta(seconds=cadence)))]
                state['configuration_revision']=revision
                state['last_tick_at']=stamp(at)
                if active and active[1]=='running':
                    db.execute('update deliverability_monitor_state set data=%s where owner_cid=%s',state,owner)
                    return {'status':'already_running'}
                if not active and not due:
                    db.execute('update deliverability_monitor_state set data=%s where owner_cid=%s',state,owner)
                    return {'status':'not_due'}
                rid=active[0] if active else secrets.token_hex(16)
                groups=active[2]['groups'] if active else due
                if not active:
                    db.execute("insert into deliverability_monitor_runs(id,owner_cid,status,data) values(%s,%s,'queued',%s)",
                               rid,owner,{'groups':groups,'source':'schedule'})
                from .shared.version import VERSION
                db.execute("update deliverability_monitor_runs set status='running',started_at=%s,data=data || %s where id=%s and owner_cid=%s",
                    at,{'configuration_revision':revision,'application_version':VERSION,'adapter_version':1},rid,owner)
                state['last_attempt_at']=stamp(at);state['active_run_id']=rid
                db.execute('update deliverability_monitor_state set data=%s where owner_cid=%s',state,owner)
            try:
                with bounded():observations=list(runner(config,groups))
                if (len(observations)>100 or len({x['key'] for x in observations})!=len(observations)
                        or any(x['key']=='monitor-execution' for x in observations)):
                    raise ValueError('Invalid monitoring observations')
                status='partial' if any(x['status'] in ('unknown','unavailable') for x in observations) else 'completed'
                observations.append(checks.observation('monitor-execution','EDCOM monitor','operations','pass','Monitoring process completed within its limits',{'scope':'Execution health only'}))
                error=None
            except (Exception,MonitorTimeout):
                observations=[checks.observation('monitor-execution','EDCOM monitor','operations','unknown',
                    'Monitoring execution failed or exceeded its time limit',{},
                    'Review scheduler health and bounded checks; missing evidence is not a pass.')]
                status='failed';error='bounded_execution_failed'
            finished=now()
            with db.transaction():
                for row in observations:record_observation(db,owner,rid,row,finished)
                db.execute("update deliverability_monitor_runs set status=%s,finished_at=%s,data=data || %s where owner_cid=%s and id=%s",
                    status,finished,{'observation_count':len(observations),'error_code':error},owner,rid)
                state=db.single('select data from deliverability_monitor_state where owner_cid=%s for update',owner)
                state['active_run_id']=None;state['last_finished_at']=stamp(finished);state['last_run_status']=status
                state['last_error']=error
                if status=='completed':state['last_successful_run_at']=stamp(finished)
                if status!='failed':
                    completed=dict(state.get('completed_groups',{}))
                    for group in groups:completed[group]=stamp(finished)
                    state['completed_groups']=completed
                    retry=dict(state.get('retry_groups',{}))
                    for group in groups:
                        if any(x['category']==group and x['status'] in ('unknown','unavailable') for x in observations):
                            retry[group]=stamp(finished+timedelta(minutes=15))
                        else:retry.pop(group,None)
                    state['retry_groups']=retry
                completed=state.get('completed_groups',{})
                due_times=[parse(state.get('retry_groups',{})[g]) if g in state.get('retry_groups',{}) else parse(completed[g])+timedelta(seconds=c) if g in completed else finished for g,c in checks.CADENCE.items()]
                state['next_due_at']=stamp(min(due_times))
                db.execute('update deliverability_monitor_state set data=%s where owner_cid=%s',state,owner)
                db.execute("""delete from deliverability_monitor_runs where id in
                    (select id from deliverability_monitor_runs where owner_cid=%s and status not in ('queued','running')
                     and requested_at<now()-interval '90 days' order by requested_at limit 100)""",owner)
                db.execute("""delete from deliverability_monitor_audit where id in
                    (select id from deliverability_monitor_audit where owner_cid=%s
                     and occurred_at<now()-interval '365 days' order by occurred_at limit 500)""",owner)
            return {'id':rid,'status':status,'observations':len(observations)}
        finally:db.execute('select pg_advisory_unlock(%s)',LOCK)

class Overview:
    def on_get(self,req,resp):
        owner=authorise(req);resp.set_header('Cache-Control','no-store')
        req.context['result']=overview(req.context['db'],owner)

class RunDetail:
    def on_get(self,req,resp,run_id):
        owner=authorise(req);resp.set_header('Cache-Control','no-store')
        if not installed(req.context['db']):raise falcon.HTTPServiceUnavailable(title='Monitoring migration required')
        req.context['result']=run_detail(req.context['db'],owner,run_id)

class Action:
    def on_post(self,req,resp,action):
        owner=authorise(req);resp.set_header('Cache-Control','no-store')
        if req.get_header('X-Deliverability-Action')!='1':raise falcon.HTTPForbidden()
        doc=req.context.get('doc')
        if action=='run':
            if doc not in ({},None):raise falcon.HTTPBadRequest(title='Run checks accepts no asset overrides')
            req.context['result']=request_run(req.context['db'],owner,req.context['uid'])
        elif action=='acknowledge':
            if not isinstance(doc,dict) or set(doc)!={'key','reason'}:raise falcon.HTTPBadRequest()
            if not installed(req.context['db']):raise falcon.HTTPServiceUnavailable()
            req.context['result']=acknowledge(req.context['db'],owner,doc['key'],req.context['uid'],doc['reason'])
        else:raise falcon.HTTPNotFound()
