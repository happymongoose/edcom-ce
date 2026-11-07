#!/usr/bin/env python3
"""Root-owned, read-only host sampler; posts signed measurements, never commands."""
import argparse,hashlib,hmac,json,os,re,ssl,stat,subprocess,time
from datetime import datetime,timezone
from pathlib import Path
from urllib.request import Request,build_opener,HTTPSHandler,HTTPRedirectHandler
from urllib.parse import urlsplit

MAX_BYTES=8192

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()

def private_json(path):
    path=Path(path)
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode&0o077 or info.st_size>16384:
        raise ValueError('Private configuration permissions or size are invalid')
    return json.loads(path.read_text())

def configuration(path):
    doc=private_json(path)
    required={'format','url','host_id','key','machine_id','filesystem','containers'}
    if not isinstance(doc,dict) or set(doc)-required-{'current_receipt'} or required-set(doc):
        raise ValueError('Invalid agent configuration')
    target=urlsplit(doc['url'])
    if (type(doc['format']) is not int or doc['format']!=1 or target.scheme!='https'
        or not target.hostname or target.username or target.password or target.query or target.fragment
        or target.port not in (None,443)
        or not re.fullmatch('[a-z][a-z0-9-]{0,31}',doc['host_id'])
        or target.path!='/api/host-health/'+doc['host_id']
        or not re.fullmatch('[0-9a-f]{64}',doc['key'])
        or not re.fullmatch('[0-9a-f]{64}',doc['machine_id'])
        or not isinstance(doc['filesystem'],str) or not doc['filesystem'].startswith('/')
        or not isinstance(doc['containers'],dict)):
        raise ValueError('Invalid agent destination or identity')
    return doc

def run(args,timeout=5):
    return subprocess.run(args,check=True,capture_output=True,text=True,timeout=timeout).stdout

def containers_for(doc):
    values=dict(doc['containers'])
    if doc.get('current_receipt'):
        path=Path(doc['current_receipt']);info=path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size>65536 or info.st_mode&0o022:
            raise ValueError('Invalid routine receipt permissions')
        receipt=json.loads(path.read_text())
        roles=receipt.get('containers',receipt.get('roles',{}))
        if not isinstance(roles,dict):raise ValueError('Invalid routine receipt')
        for role,entry in roles.items():
            ident=entry.get('id') if isinstance(entry,dict) else entry
            if role in values:raise ValueError('Duplicate container role')
            values[role]=ident
        if receipt.get('frontend'):
            if 'frontend' in values:raise ValueError('Duplicate frontend role')
            values['frontend']=receipt['frontend']
    if not 1<=len(values)<=20:raise ValueError('Invalid role count')
    for role,ident in values.items():
        if (not re.fullmatch('[a-z][a-z0-9_]{0,31}',role)
            or not isinstance(ident,str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',ident)):
            raise ValueError('Invalid container selector')
    return values

def host_read_only(filesystem,proc=Path('/proc')):
    # ProtectSystem=strict changes the agent's mount namespace. PID 1's
    # mountinfo describes the host, without granting the agent write access.
    raw=(proc/'1/mountinfo').read_text()
    if len(raw)>1024*1024:raise ValueError('Host mount information exceeds the limit')
    target=Path(os.path.normpath(filesystem));matches=[]
    def unescape(value):
        return re.sub(r'\\(040|011|012|134)',lambda match:chr(int(match.group(1),8)),value)
    for line in raw.splitlines():
        left,separator,right=line.partition(' - ')
        fields=left.split();superfields=right.split()
        if not separator or len(fields)<6 or len(superfields)<3:
            raise ValueError('Invalid host mount information')
        mount=Path(unescape(fields[4]))
        if not mount.is_absolute():raise ValueError('Invalid host mountpoint')
        if target==mount or mount in target.parents:
            options=set(fields[5].split(','));superoptions=set(superfields[2].split(','))
            if not options&{'ro','rw'}:raise ValueError('Host mount state is unknown')
            matches.append((len(mount.parts),'ro' in options or 'ro' in superoptions))
    if not matches:raise ValueError('Host filesystem mount was not found')
    return max(matches,key=lambda item:item[0])[1]

def sample(doc,proc=Path('/proc'),machine=Path('/etc/machine-id')):
    machine_id=hashlib.sha256(machine.read_text().strip().encode()).hexdigest()
    if machine_id!=doc['machine_id']:raise ValueError('Machine identity changed')
    memory={}
    for line in (proc/'meminfo').read_text().splitlines():
        key,_,value=line.partition(':')
        if key in ('MemTotal','MemAvailable'):memory[key]=int(value.split()[0])*1024
    load=[float(x) for x in (proc/'loadavg').read_text().split()[:3]]
    fs=os.statvfs(doc['filesystem'])
    roles=containers_for(doc)
    states={}
    for role,ident in roles.items():
        try:
            # Only selected state is returned. Environment and container secrets never leave the Docker daemon.
            raw=run(['docker','inspect','--format','{{json .State}}|{{.RestartCount}}',ident])
            state,restarts=raw.strip().rsplit('|',1);state=json.loads(state)
            states[role]={'running':state['Running'],'paused':state['Paused'],'restarting':state['Restarting'],
                'restarts':int(restarts),'health':state.get('Health',{}).get('Status','not_configured')}
        except (subprocess.SubprocessError,ValueError,KeyError):
            states[role]={'running':False,'paused':False,'restarting':False,'restarts':0,'health':'not_configured'}
    try:
        ntp=run(['timedatectl','show','--property=NTPSynchronized','--value']).strip()
        ntp={'yes':True,'no':False}.get(ntp)
    except (OSError,subprocess.SubprocessError):ntp=None
    report={'format':1,'host_id':doc['host_id'],'machine_id':machine_id,
        'boot_id':(proc/'sys/kernel/random/boot_id').read_text().strip(),
        'observed_at':datetime.now(timezone.utc).isoformat(),
        'uptime_seconds':float((proc/'uptime').read_text().split()[0]),
        'memory':{'total_bytes':memory['MemTotal'],'available_bytes':memory['MemAvailable']},
        'load':dict(zip(['one','five','fifteen'],load),cpus=os.cpu_count() or 1),
        'filesystem':{'total_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize,
            'total_inodes':fs.f_files,'available_inodes':fs.f_favail,'read_only':host_read_only(doc['filesystem'],proc)},
        'containers':states,'ntp_synchronized':ntp}
    if len(canonical(report))>MAX_BYTES:raise ValueError('Report exceeds contract')
    return report

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def deliver(doc,report):
    raw=canonical(report)
    signature=hmac.new(bytes.fromhex(doc['key']),raw,hashlib.sha256).hexdigest()
    request=Request(doc['url'],raw,{'Content-Type':'application/json','X-EDCOM-Host-Signature':signature},method='POST')
    opener=build_opener(NoRedirect(),HTTPSHandler(context=ssl.create_default_context()))
    with opener.open(request,timeout=10) as response:
        receipt=json.loads(response.read(1025))
        if response.status!=200 or receipt.get('recorded') is not True:raise ValueError('Observation was not acknowledged')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',default='/etc/edcom-host-health.json')
    parser.add_argument('--sample-only',action='store_true')
    args=parser.parse_args()
    try:
        doc=configuration(args.config);report=sample(doc)
        if args.sample_only:print(canonical(report).decode())
        else:
            deliver(doc,report)
            print('Authenticated host observation acknowledged')
    except Exception:
        # No configuration, credentials, request bodies or server responses in journald.
        print('Host observation failed; inspect local configuration and service health')
        return 1
    return 0

if __name__=='__main__':raise SystemExit(main())
