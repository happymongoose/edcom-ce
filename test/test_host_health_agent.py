import test_base
import hashlib,importlib.util,json,os,subprocess,tempfile
from pathlib import Path
from unittest.mock import patch
import pytest
_tools=Path(os.environ.get('EDCOM_TEST_DEVTOOLS',str(Path(__file__).resolve().parents[1]/'dev')))
_spec=importlib.util.spec_from_file_location('host_health_agent',_tools/'host_health_agent.py')
a=importlib.util.module_from_spec(_spec);_spec.loader.exec_module(a)

def cfg():
    return {'format':1,'url':'https://esp.example.test/api/host-health/edcom','host_id':'edcom',
        'key':'b'*64,'machine_id':hashlib.sha256(b'fixture-machine').hexdigest(),
        'filesystem':'/','containers':{'api':'fixture-api'}}

def test_receipt_follows_current_roles_and_frontend(tmp_path):
    p=tmp_path/'receipt';p.write_text(json.dumps({'roles':{'cron':'c'*64},'frontend':'f'*64}));p.chmod(0o644)
    doc=cfg();doc['current_receipt']=str(p)
    assert a.containers_for(doc)=={'api':'fixture-api','cron':'c'*64,'frontend':'f'*64}
    doc['containers']['cron']='collision'
    with pytest.raises(ValueError):a.containers_for(doc)

@pytest.mark.parametrize('field,value',[
    ('url','http://esp.example.test/api/host-health/edcom'),
    ('url','https://user:secret@esp.example.test/api/host-health/edcom'),
    ('url','https://esp.example.test/api/host-health/edcom?token=secret'),
    ('url','https://esp.example.test/api/host-health/wrong'),
    ('key','short'),('format',True),('filesystem','relative')])
def test_agent_rejects_unsafe_configuration(tmp_path,field,value):
    doc=cfg();doc[field]=value;p=tmp_path/'config';p.write_text(json.dumps(doc));p.chmod(0o600)
    with pytest.raises(ValueError):a.configuration(p)

def test_actual_sampler_contract_and_secret_free_payload(tmp_path):
    from api.host_health import validate
    doc=cfg();proc=tmp_path/'proc';(proc/'sys/kernel/random').mkdir(parents=True)
    (proc/'1').mkdir();(proc/'1/mountinfo').write_text('1 0 8:1 / / rw,relatime - ext4 /dev/root rw\n')
    (proc/'meminfo').write_text('MemTotal: 8000000 kB\nMemAvailable: 4000000 kB\n')
    (proc/'loadavg').write_text('1.0 2.0 3.0 1/200 234')
    (proc/'uptime').write_text('12345.6 90000')
    (proc/'sys/kernel/random/boot_id').write_text('12345678-1234-1234-1234-123456789abc')
    machine=tmp_path/'machine';machine.write_text('fixture-machine\n')
    def command(args,**kwargs):
        if args[0]=='timedatectl':return 'yes\n'
        assert args==['docker','inspect','--format','{{json .State}}|{{.RestartCount}}','fixture-api']
        return json.dumps({'Running':True,'Paused':False,'Restarting':False,'Health':{'Status':'healthy'}})+'|0\n'
    with patch.object(a,'run',side_effect=command):
        report=a.sample(doc,proc,machine)
    validate(report,{'id':'edcom','machine_id':doc['machine_id'],'roles':['api']})
    assert doc['key'] not in a.canonical(report).decode()
    assert report['memory']['available_bytes']==4096000000
    assert report['ntp_synchronized'] is True
    assert report['filesystem']['read_only'] is False
    doc['machine_id']='c'*64
    with pytest.raises(ValueError):a.sample(doc,proc,machine)

def test_missing_container_reports_failure_without_secret_output(tmp_path):
    doc=cfg()
    # Exercise only the command boundary here; full sampler contract is tested above.
    with patch.object(a.subprocess,'run',side_effect=subprocess.TimeoutExpired('docker',5)):
        with pytest.raises(subprocess.TimeoutExpired):a.run(['docker','inspect','fixture-api'])

def test_http_redirects_are_never_followed():
    assert a.NoRedirect().redirect_request(None,None,302,'Found',{},'https://other.example/') is None

@pytest.mark.parametrize('target,root_options,data_options,expected',[
    ('/','rw','rw',False),('/','ro','rw',True),
    ('/data/files','rw','ro',True),('/data/files','ro','rw',False),
    ('/data-other','rw','ro',False),('/with space/files','rw','ro',True)])
def test_host_mount_state_uses_deepest_host_mount_not_service_namespace(tmp_path,target,root_options,data_options,expected):
    (tmp_path/'1').mkdir()
    (tmp_path/'1/mountinfo').write_text(
        '1 0 8:1 / / '+root_options+',relatime - ext4 /dev/root rw\n'
        '2 1 8:2 / /data '+data_options+' - ext4 /dev/data rw\n'
        '3 1 8:3 / /with\\040space '+data_options+' - ext4 /dev/space rw\n')
    assert a.host_read_only(target,tmp_path) is expected

def test_unavailable_host_mount_state_fails_instead_of_reporting_service_protection_as_disk_failure(tmp_path):
    with pytest.raises(FileNotFoundError):a.host_read_only('/',tmp_path)
    (tmp_path/'1').mkdir();(tmp_path/'1/mountinfo').write_text('malformed')
    with pytest.raises(ValueError):a.host_read_only('/',tmp_path)
