import test_base
from copy import deepcopy
from datetime import datetime,timezone,timedelta
import hashlib,hmac,json,tempfile
from pathlib import Path
from unittest.mock import patch
import falcon
from falcon import testing
import pytest
from api import host_health as h
from api.deliverability_checks import observation

NOW=datetime(2026,11,7,20,tzinfo=timezone.utc)
GIB=1024**3

def config():
    return {'format':1,'owner_cid':'owner-fixture','hosts':[{'id':'edcom','label':'EDCOM host',
        'machine_id':'a'*64,'key':'b'*64,'roles':['api','cron'],'minimum_free_bytes':150*GIB}]}

def report():
    return {'format':1,'host_id':'edcom','machine_id':'a'*64,'boot_id':'12345678-1234-1234-1234-123456789abc',
        'observed_at':NOW.isoformat(),'uptime_seconds':3600,
        'memory':{'total_bytes':8*GIB,'available_bytes':4*GIB},
        'load':{'one':1,'five':1,'fifteen':1,'cpus':4},
        'filesystem':{'total_bytes':240*GIB,'available_bytes':160*GIB,'total_inodes':1000000,'available_inodes':900000,'read_only':False},
        'containers':{r:{'running':True,'paused':False,'restarting':False,'restarts':0,'health':'healthy'} for r in ['api','cron']},
        'ntp_synchronized':True}

class DB:
    def __init__(self,state=None):self.state=state or {};self.writes=0
    def __enter__(self):return self
    def __exit__(self,*a):return False
    def transaction(self):return self
    def single(self,sql,*args):
        if 'to_regclass' in sql:return True
        return deepcopy(self.state)
    def execute(self,sql,*args):
        if sql.startswith('update'):
            self.state.update(deepcopy(args[0]));self.writes+=1

def observe(doc=None,at=NOW):
    db=DB({'host_health':{'edcom':{'report':doc or report(),'received_at':NOW.isoformat(),'sha256':'unused'}}})
    with patch.object(h,'configuration',return_value=config()):
        return h.observations(db,'owner-fixture',observation,at)[0]

def test_configuration_private_file_and_schema():
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/'health.json';p.write_text(json.dumps(config()));p.chmod(0o600)
        assert h.configuration(p)==config()
        p.chmod(0o644)
        with pytest.raises(h.InvalidHealth):h.configuration(p)
        p.chmod(0o600)
        link=Path(tmp)/'link';link.symlink_to(p)
        with pytest.raises(h.InvalidHealth):h.configuration(link)
        for value in [True,0,'1']:
            doc=config();doc['format']=value;p.write_text(json.dumps(doc))
            with pytest.raises(h.InvalidHealth):h.configuration(p)

@pytest.mark.parametrize('path,value',[
    (('format',),True),(('machine_id',),'c'*64),(('host_id',),'velocity'),
    (('observed_at',),(NOW-timedelta(minutes=6)).isoformat()),
    (('observed_at',),(NOW+timedelta(minutes=3)).isoformat()),
    (('observed_at',),'2026-11-07T20:00:00'),(('uptime_seconds',),2**2000),
    (('uptime_seconds',),float('nan')),(('uptime_seconds',),float('inf')),
    (('memory','available_bytes'),9*GIB),(('filesystem','available_inodes'),2000000),
    (('filesystem','read_only'),1),(('load','cpus'),False),(('load','cpus'),0),
    (('load','five'),-1),(('ntp_synchronized',),'yes'),
    (('containers','api','running'),1),(('containers','api','health'),'invented'),
    (('containers','api','restarts'),-1)])
def test_invalid_payloads(path,value):
    doc=report();row=doc
    for key in path[:-1]:row=row[key]
    row[path[-1]]=value
    with pytest.raises(h.InvalidHealth):h.validate(doc,config()['hosts'][0],NOW)

def test_schema_and_body_bounds():
    assert h.validate(report(),config()['hosts'][0],NOW)==report()
    for doc in [None,[],dict(report(),extra='x'),dict(report(),containers={})]:
        with pytest.raises(h.InvalidHealth):h.validate(doc,config()['hosts'][0],NOW)
    with pytest.raises(h.InvalidHealth):h.canonical({'body':'x'*8192})
    with pytest.raises(h.InvalidHealth):h.canonical({'number':float('nan')})

@pytest.mark.parametrize('path,value,status,needle',[
    (('filesystem','available_bytes'),500*1024**2,'failure','Critically low free disk'),
    (('filesystem','available_bytes'),149*GIB,'warning','configured reserve'),
    (('filesystem','read_only'),True,'failure','read-only'),
    (('filesystem','available_inodes'),500,'failure','inodes'),
    (('filesystem','total_inodes'),0,'warning','inode availability'),
    (('memory','available_bytes'),100*1024**2,'failure','memory'),
    (('load','five'),13,'failure','load'),
    (('containers','api','running'),False,'failure','api'),
    (('containers','api','paused'),True,'failure','api'),
    (('containers','api','health'),'unhealthy','failure','api'),
    (('containers','api','health'),'starting','warning','starting'),
    (('containers','api','restarts'),1,'warning','restarts'),
    (('ntp_synchronized',),None,'warning','synchronisation')])
def test_measurements_have_actionable_status(path,value,status,needle):
    doc=report();row=doc
    for key in path[:-1]:row=row[key]
    row[path[-1]]=value
    if path==('filesystem','total_inodes'):doc['filesystem']['available_inodes']=0
    result=observe(doc)
    assert result['status']==status
    assert needle in json.dumps(result)
    assert 'b'*64 not in json.dumps(result)

def test_normal_stale_and_missing_monitoring():
    assert observe()['status']=='pass'
    assert observe(at=NOW+timedelta(minutes=6))['status']=='stale'
    with patch.object(h,'configuration',return_value=config()):
        assert h.observations(DB(),'owner-fixture',observation,NOW)[0]['status']=='unavailable'
        assert h.observations(DB(),'other-owner',observation,NOW)[0]['status']=='not configured'
    with patch.object(h,'configuration',side_effect=h.InvalidHealth()):
        assert h.observations(DB(),'owner-fixture',observation,NOW)[0]['status']=='unknown'

class Input:
    def process_request(self,req,resp):
        if req.method=='POST':req.context['doc']=req.media
    def process_response(self,req,resp,resource,req_succeeded):
        if 'result' in req.context:resp.media=req.context['result']

def test_http_authentication_replay_and_state_preservation():
    db=DB({'existing_monitor_data':{'preserved':True}})
    app=falcon.App(middleware=[Input()]);app.add_route('/api/host-health/{host_id}',h.Report())
    client=testing.TestClient(app)
    doc=report();doc['observed_at']=datetime.now(timezone.utc).isoformat()
    def send(value,signature=None,url='/api/host-health/edcom'):
        sig=signature if signature is not None else hmac.new(bytes.fromhex('b'*64),h.canonical(value),hashlib.sha256).hexdigest()
        return client.simulate_post(url,json=value,headers={'X-EDCOM-Host-Signature':sig})
    with patch.object(h,'configuration',return_value=config()),patch.object(h,'open_db',return_value=db):
        assert send(doc,'0'*64).status_code==401
        assert send(doc,'é'*64).status_code==401
        assert send(doc,url='/api/host-health/unknown').status_code==401
        assert send(doc,url='/api/host-health/edcom?x=1').status_code==400
        assert client.simulate_get('/api/host-health/edcom').status_code==405
        assert send(doc).json=={'recorded':True,'duplicate':False}
        before=deepcopy(db.state);assert db.writes==1
        assert send(doc).json=={'recorded':True,'duplicate':True}
        assert db.state==before and db.writes==1
        older=deepcopy(doc);older['observed_at']=(datetime.now(timezone.utc)-timedelta(seconds=30)).isoformat()
        assert send(older).status_code==409
        wrong=deepcopy(doc);wrong['machine_id']='c'*64
        assert send(wrong).status_code==400
        assert db.state['existing_monitor_data']=={'preserved':True}

class TestHostHealthHTTP(test_base.TestBase):
    def test_real_middleware_and_postgres_persistence(self):
        owner=self.admin_cookie['cid'];cfg=config();cfg['owner_cid']=owner
        self.db.execute('delete from deliverability_monitor_state where owner_cid=%s',owner)
        self.addCleanup(lambda:self.db.execute('delete from deliverability_monitor_state where owner_cid=%s',owner))
        doc=report();doc['observed_at']=datetime.now(timezone.utc).isoformat()
        signature=hmac.new(bytes.fromhex('b'*64),h.canonical(doc),hashlib.sha256).hexdigest()
        headers={'X-EDCOM-Host-Signature':signature,'Content-Type':'application/json'}
        with patch.object(h,'configuration',return_value=cfg),patch('api.app.log.debug') as log:
            result=self.simulate_post('/api/host-health/edcom',headers=headers,json=doc)
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json,{'recorded':True,'duplicate':False})
            stored=self.db.single('select data from deliverability_monitor_state where owner_cid=%s',owner)
            self.assertEqual(stored['host_health']['edcom']['report'],doc)
            self.assertNotIn('key',stored['host_health']['edcom'])
            self.assertNotIn(doc['machine_id'],repr(log.call_args_list))
            oversized=self.simulate_post('/api/host-health/edcom',headers=headers,body='{"padding":"'+('x'*8200)+'"}')
            self.assertEqual(oversized.status_code,413)
            bad=self.simulate_post('/api/host-health/edcom',headers=dict(headers,**{'X-EDCOM-Host-Signature':'0'*64}),json=doc)
            self.assertEqual(bad.status_code,401)
            self.assertEqual(self.simulate_get('/api/host-health/edcom').status_code,405)
            duplicate=self.simulate_post('/api/host-health/edcom',headers=headers,json=doc)
            self.assertEqual(duplicate.json,{'recorded':True,'duplicate':True})
            unchanged=self.db.single('select data from deliverability_monitor_state where owner_cid=%s',owner)
            self.assertEqual(stored,unchanged)
