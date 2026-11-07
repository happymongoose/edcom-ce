"""Bounded, authenticated host observations. Host agents never grant command access."""
from datetime import datetime,timezone,timedelta
import hashlib,hmac,json,math,os,re
from pathlib import Path
import falcon
from .shared.db import open_db
CONFIG=Path('/config/host-health.json')
MAX_BYTES=8192
class InvalidHealth(ValueError):pass

def canonical(doc):
    try:
        value=json.dumps(doc,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
        if len(value)>MAX_BYTES:raise InvalidHealth('report_size')
        return value
    except (ValueError,TypeError,RecursionError):raise InvalidHealth('invalid_report') from None

def _configuration(path=None):
    path=Path(path or CONFIG)
    if not path.exists():return None
    if path.is_symlink() or not path.is_file() or path.stat().st_size>16384 or path.stat().st_mode&0o077:
        raise InvalidHealth('configuration')
    doc=json.loads(path.read_text())
    if not isinstance(doc,dict) or set(doc)!={'format','owner_cid','hosts'} or type(doc['format']) is not int or doc['format']!=1 or not re.fullmatch('[A-Za-z0-9_-]{5,64}',doc['owner_cid']):
        raise InvalidHealth('configuration')
    if not isinstance(doc['hosts'],list) or not 1<=len(doc['hosts'])<=4:raise InvalidHealth('configuration')
    seen=set()
    for host in doc['hosts']:
        if (set(host)!={'id','label','machine_id','key','roles','minimum_free_bytes'}
            or not re.fullmatch('[a-z][a-z0-9-]{0,31}',host['id']) or host['id'] in seen
            or not isinstance(host['label'],str) or not 1<=len(host['label'])<=80
            or not re.fullmatch('[0-9a-f]{64}',host['machine_id']) or not re.fullmatch('[0-9a-f]{64}',host['key'])
            or not isinstance(host['roles'],list) or not 1<=len(host['roles'])<=20
            or len(set(host['roles']))!=len(host['roles'])
            or any(not re.fullmatch('[a-z][a-z0-9_]{0,31}',r) for r in host['roles'])
            or type(host['minimum_free_bytes']) is not int or not 0<=host['minimum_free_bytes']<2**53):
            raise InvalidHealth('configuration')
        seen.add(host['id'])
    return doc

def configuration(path=None):
    try:return _configuration(path)
    except (ValueError,OSError,KeyError,TypeError,AttributeError,RecursionError):
        raise InvalidHealth('configuration') from None

def moment(value):
    try:
        at=datetime.fromisoformat(value.replace('Z','+00:00'))
        if at.tzinfo is None:raise ValueError()
        return at
    except (ValueError,TypeError,AttributeError):raise InvalidHealth('timestamp') from None

def number(value,maximum=2**53-1,integer=True):
    if ((type(value) is not int if integer else type(value) not in (int,float))
        or not 0<=value<=maximum or not math.isfinite(value)):raise InvalidHealth('number')
    return value

def validate(doc,host,at=None):
    at=at or datetime.now(timezone.utc)
    if (not isinstance(doc,dict) or set(doc)!={'format','host_id','machine_id','boot_id','observed_at','uptime_seconds',
        'memory','load','filesystem','containers','ntp_synchronized'} or type(doc['format']) is not int or doc['format']!=1
        or doc['host_id']!=host['id'] or doc['machine_id']!=host['machine_id']
        or not isinstance(doc['boot_id'],str) or not re.fullmatch('[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',doc['boot_id'])):
        raise InvalidHealth('identity')
    observed=moment(doc['observed_at'])
    if observed>at+timedelta(seconds=120) or observed<at-timedelta(minutes=5):raise InvalidHealth('timestamp')
    number(doc['uptime_seconds'],10**10,False)
    if doc['ntp_synchronized'] is not None and type(doc['ntp_synchronized']) is not bool:raise InvalidHealth('clock_state')
    mem=doc['memory'];fs=doc['filesystem'];load=doc['load'];containers=doc['containers']
    if (not isinstance(mem,dict) or set(mem)!={'total_bytes','available_bytes'}
        or not isinstance(fs,dict) or set(fs)!={'total_bytes','available_bytes','total_inodes','available_inodes','read_only'}
        or not isinstance(load,dict) or set(load)!={'one','five','fifteen','cpus'}
        or not isinstance(containers,dict) or set(containers)!=set(host['roles'])):raise InvalidHealth('schema')
    for values,keys in [(mem,['total_bytes','available_bytes']),(fs,['total_bytes','available_bytes','total_inodes','available_inodes'])]:
        for key in keys:number(values[key])
    if (not mem['total_bytes'] or mem['available_bytes']>mem['total_bytes'] or not fs['total_bytes']
        or fs['available_bytes']>fs['total_bytes'] or fs['available_inodes']>fs['total_inodes']
        or type(fs['read_only']) is not bool):raise InvalidHealth('counter')
    number(load['cpus'],4096)
    if not load['cpus']:raise InvalidHealth('cpu_count')
    for key in ['one','five','fifteen']:number(load[key],10**6,False)
    for row in containers.values():
        if not isinstance(row,dict) or set(row)!={'running','paused','restarting','restarts','health'}:raise InvalidHealth('container_schema')
        if any(type(row[key]) is not bool for key in ['running','paused','restarting']):raise InvalidHealth('container_state')
        number(row['restarts'],10**9)
        if row['health'] not in ('healthy','unhealthy','starting','not_configured'):raise InvalidHealth('container_health')
    canonical(doc)
    return doc

class Report:
    def on_post(self,req,resp,host_id):
        if req.query_string:raise falcon.HTTPBadRequest(title='Query parameters are not supported')
        try:cfg=configuration()
        except (ValueError,OSError,KeyError,TypeError):raise falcon.HTTPServiceUnavailable(title='Host reporting is unavailable') from None
        host=next((x for x in (cfg or {}).get('hosts',[]) if x['id']==host_id),None)
        if not host:raise falcon.HTTPUnauthorized()
        doc=req.context.get('doc')
        try:raw=canonical(doc)
        except InvalidHealth:raise falcon.HTTPBadRequest(title='Invalid host report') from None
        signature=req.get_header('X-EDCOM-Host-Signature') or ''
        expected=hmac.new(bytes.fromhex(host['key']),raw,hashlib.sha256).hexdigest()
        if not re.fullmatch('[0-9a-f]{64}',signature) or not hmac.compare_digest(signature,expected):raise falcon.HTTPUnauthorized()
        at=datetime.now(timezone.utc)
        try:validate(doc,host,at)
        except (InvalidHealth,KeyError,TypeError,ValueError):raise falcon.HTTPBadRequest(title='Invalid host report') from None
        digest=hashlib.sha256(raw).hexdigest();owner=cfg['owner_cid']
        with open_db() as db:
            if not db.single("select to_regclass('deliverability_monitor_state')"):
                raise falcon.HTTPServiceUnavailable(title='Monitoring storage is unavailable')
            with db.transaction():
                db.execute('insert into deliverability_monitor_state(owner_cid) values(%s) on conflict do nothing',owner)
                state=db.single('select data from deliverability_monitor_state where owner_cid=%s for update',owner)
                reports=dict(state.get('host_health',{}));prior=reports.get(host_id)
                if prior and moment(doc['observed_at'])<=moment(prior['report']['observed_at']):
                    if prior['sha256']==digest:
                        req.context['result']={'recorded':True,'duplicate':True};return
                    raise falcon.HTTPConflict(title='A newer observation is already recorded')
                reports[host_id]={'report':doc,'received_at':at.isoformat(),'sha256':digest}
                db.execute('update deliverability_monitor_state set data=data || %s where owner_cid=%s',{'host_health':reports},owner)
        req.context['result']={'recorded':True,'duplicate':False}

def observations(db,owner,make,at=None):
    at=at or datetime.now(timezone.utc)
    try:cfg=configuration()
    except (ValueError,OSError,KeyError,TypeError):
        return [make('host-health','Server hosts','operations','unknown','Host-health configuration could not be verified',{},
            'Ask the operator to review the private host monitoring configuration.')]
    if not cfg or cfg['owner_cid']!=owner:
        return [make('host-health','Server hosts','operations','not configured','Scheduled host resource monitoring is not configured',{},
            'Configure the authenticated read-only agents for the EDCOM and Velocity hosts.')]
    state=db.single('select data from deliverability_monitor_state where owner_cid=%s',owner) or {}
    reports=state.get('host_health',{});result=[]
    for host in cfg['hosts']:
        entry=reports.get(host['id']);key='host:'+host['id']
        if not entry:
            result.append(make(key,host['label'],'operations','unavailable','No authenticated host observation received',{},
                'Check the host agent, its timer, clock and reporting credentials.'));continue
        try:
            report=entry['report'];age=(at-moment(report['observed_at'])).total_seconds()
            received_age=(at-moment(entry['received_at'])).total_seconds()
        except (InvalidHealth,KeyError,TypeError,ValueError):
            result.append(make(key,host['label'],'operations','unknown','Stored host observation could not be verified',{},
                'Review the host reporting contract.'));continue
        if age< -120 or age>300 or received_age< -120 or received_age>300:
            result.append(make(key,host['label'],'operations','stale','Host observations are overdue',{'age_seconds':round(age)},
                'Check the host agent and clock; stale observations do not establish current health.'));continue
        try:validate(report,host,at)
        except (InvalidHealth,KeyError,TypeError,ValueError):
            result.append(make(key,host['label'],'operations','unknown','Stored host observation could not be verified',{},
                'Review the host reporting contract.'));continue
        fs=report['filesystem'];mem=report['memory'];load=report['load'];problems=[];warnings=[]
        disk_ratio=fs['available_bytes']/fs['total_bytes'];mem_ratio=mem['available_bytes']/mem['total_bytes']
        inode_ratio=fs['available_inodes']/fs['total_inodes'] if fs['total_inodes'] else None
        if fs['read_only']:problems.append('The data filesystem is read-only.')
        if fs['available_bytes']<1024**3 or disk_ratio<.05:problems.append('Critically low free disk space.')
        elif fs['available_bytes']<max(host['minimum_free_bytes'],5*1024**3) or disk_ratio<.15:warnings.append('Free disk space is below the configured reserve.')
        if inode_ratio is None:warnings.append('Filesystem inode availability could not be measured.')
        elif inode_ratio<.05 or fs['available_inodes']<1000:problems.append('Critically low free filesystem inodes.')
        elif inode_ratio<.15 or fs['available_inodes']<10000:warnings.append('Free filesystem inodes are low.')
        if mem_ratio<.05:problems.append('Critically low available host memory.')
        elif mem_ratio<.1:warnings.append('Available host memory is low.')
        if load['five']/load['cpus']>3:problems.append('Sustained host load is high.')
        elif load['five']/load['cpus']>1.5:warnings.append('Sustained host load is elevated.')
        bad=[role for role,row in report['containers'].items() if not row['running'] or row['paused'] or row['restarting'] or row['health']=='unhealthy']
        starting=[role for role,row in report['containers'].items() if row['health']=='starting']
        if starting:warnings.append('Container health checks are starting: '+', '.join(sorted(starting))+'.')
        if bad:problems.append('Container state needs attention: '+', '.join(sorted(bad))+'.')
        restarted=[role for role,row in report['containers'].items() if row['restarts']]
        if restarted:warnings.append('Recorded container restarts: '+', '.join(sorted(restarted))+'. Review their history.')
        if report['ntp_synchronized'] is not True:warnings.append('Host clock synchronisation is unverified.')
        status='failure' if problems else 'warning' if warnings else 'pass'
        evidence={'observed_at':report['observed_at'],'age_seconds':round(age),'disk_available_gib':round(fs['available_bytes']/1024**3,2),
            'disk_total_gib':round(fs['total_bytes']/1024**3,2),'minimum_free_gib':round(host['minimum_free_bytes']/1024**3,2),
            'available_inodes':fs['available_inodes'],'memory_available_gib':round(mem['available_bytes']/1024**3,2),
            'load_per_cpu':round(load['five']/load['cpus'],2),'containers':report['containers'],'ntp_synchronized':report['ntp_synchronized'],
            'issues':problems+warnings,'scope':'Host resources and container state; SMTP delivery and Inbox placement are checked separately.'}
        result.append(make(key,host['label'],'operations',status,'Scheduled host health',evidence,
            ' '.join(problems+warnings)+' Review measurements and growth; do not automatically delete data or replay queued work.' if problems or warnings else ''))
    return result
