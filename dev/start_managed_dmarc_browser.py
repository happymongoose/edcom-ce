#!/usr/bin/env python3
"""Start synthetic-only local browser acceptance services, isolated from egress."""
import json,secrets,subprocess,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PREFIX='edcom-managed-ui-'+secrets.token_hex(4)
OUT=ROOT/'.build'/PREFIX
API='edcom-remediation/api-dmarc-tests'
def run(args,timeout=120):
    return subprocess.check_output(args,text=True,stderr=subprocess.PIPE,timeout=timeout).strip()
def main():
    OUT.mkdir(parents=True,mode=0o700)
    for item in ['config','buckets','state','logs']:(OUT/item).mkdir()
    (OUT/'config/dmarc-managed.json').write_text(json.dumps({'format':1,'reporting_domain':'reports.example.test','ready':True}))
    (OUT/'config/dmarc-managed.json').chmod(0o600)
    nginx='events {}\nhttp { include /etc/nginx/mime.types; server { listen 80; root /web; location /api/ { proxy_pass http://api:8000; proxy_set_header Host $host; } location /static/ { try_files $uri =404; } location / { try_files $uri /index.html; } } }'
    (OUT/'nginx.conf').write_text(nginx)
    bootstrap="""import sys
sys.path.insert(0,'/')
from api import dmarc_reporting as m
from api.shared.db import open_db
def authoritative_fixture(name):
    if not name.startswith('_edcom-dmarc.'):return []
    with open_db() as db:
        value=db.single('select challenge from dmarc_domains where domain=%s and enabled',name[len('_edcom-dmarc.'):])
    return ['edcom-dmarc-verification='+value] if value else []
m.txt_values=authoritative_fixture
from api.app import application
"""
    (OUT/'fixture_app.py').write_text(bootstrap)
    run(['docker','network','create','--internal',PREFIX]);run(['docker','network','create',PREFIX+'-edge'])
    containers={}
    containers['database']=run(['docker','run','-d','--name',PREFIX+'-database','--network',PREFIX,'--network-alias','database',
        '-v',str(ROOT/'schema')+':/docker-entrypoint-initdb.d:ro','--entrypoint','docker-entrypoint.sh','edcom/database-dev','postgres'])
    containers['cache']=run(['docker','run','-d','--name',PREFIX+'-cache','--network',PREFIX,'--network-alias','cache','redis:7.2-alpine'])
    for _ in range(450):
        result=subprocess.run(['docker','exec',containers['database'],'pg_isready','-h','127.0.0.1','-U','edcom'],capture_output=True)
        if result.returncode==0:break
        time.sleep(.2)
    else:raise RuntimeError('Fixture PostgreSQL TCP startup deadline exceeded')
    args=['docker','create','--name',PREFIX+'-api','--network',PREFIX,'--network-alias','api','--memory','2g',
        '-e','postgres_conn=postgres://edcom:edcom@database:5432/edcom','-e','redis_host=cache','-e','queue_host=cache',
        '-e','PYTHONPATH=/fixture:/devtools','-e','SYNC_TASKS=1',
        '-v',str(ROOT/'api')+':/api:ro','-v',str(ROOT/'scripts')+':/scripts:ro','-v',str(ROOT/'test')+':/test:ro',
        '-v',str(ROOT/'dev')+':/devtools:ro','-v',str(ROOT/'data/setup')+':/setup:ro',
        '-v',str(OUT/'config')+':/config','-v',str(OUT/'buckets')+':/buckets',
        '-v',str(OUT/'state')+':/managed-dmarc','-v',str(OUT)+':/fixture','--tmpfs','/logs',
        '--entrypoint','sh',API,'-c',
        'set -e; mkdir -p /buckets/data /buckets/images /buckets/blocks /buckets/transfer; python /scripts/run_db_migrations.py; cd /test; python setup.py; exec gunicorn --bind 0.0.0.0:8000 --workers 1 --timeout 60 fixture_app:application']
    containers['api']=run(args);run(['docker','start',containers['api']])
    for _ in range(300):
        ready=subprocess.run(['docker','exec',containers['api'],'python','-c',
            "import urllib.request;assert urllib.request.urlopen('http://127.0.0.1:8000/api/healthy',timeout=1).status==200"],capture_output=True)
        if ready.returncode==0:break
        time.sleep(.2)
    else:raise RuntimeError('Fixture API startup deadline exceeded')
    containers['frontend']=run(['docker','create','--name',PREFIX+'-frontend','--network',PREFIX,
        '-p','127.0.0.1::80','-v',str(ROOT/'.build/managed-dmarc-browser-build')+':/web:ro',
        '-v',str(OUT/'nginx.conf')+':/etc/nginx/fixture.conf:ro','--entrypoint','nginx','nginx:stable-alpine',
        '-g','daemon off;','-c','/etc/nginx/fixture.conf'])
    run(['docker','network','connect',PREFIX+'-edge',containers['frontend']]);run(['docker','start',containers['frontend']])
    port=json.loads(run(['docker','inspect',containers['frontend']]))[0]['NetworkSettings']['Ports']['80/tcp'][0]['HostPort']
    doc={'network':PREFIX,'edge_network':PREFIX+'-edge','directory':str(OUT),'containers':containers,
        'url':'http://127.0.0.1:'+port,'synthetic_data_only':True,'api_egress_blocked':True,'frontend_loopback_only':True}
    (ROOT/'.build/managed-dmarc-browser-fixture.json').write_text(json.dumps(doc,indent=2))
    print(json.dumps(doc,indent=2))
if __name__=='__main__':main()
