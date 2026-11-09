"""Read-only persisted safety preflight for the owned local browser mail fixture."""
import json,os
from pathlib import Path
from urllib.parse import urlsplit
from api.shared import config  # noqa: F401
from api.shared.db import DB
if urlsplit(os.environ.get('webroot','')).hostname not in ('localhost','127.0.0.1','::1'):raise SystemExit('Local config required')
fixture=json.loads(Path('/results/edcom-ui-local-fixture.json').read_text());db=DB()
company=db.companies.get(fixture['customer_id']);route=db.routes.get(fixture['route_id'])
assert company.get('ui_fixture') and company['routes']==[fixture['route_id']]
assert route['cid']==fixture['provider_id']
assert route['published']['usedefault'] is False
rules=route['published']['rules']
assert len(rules)==1 and rules[0]['domaingroup']==''
assert rules[0]['splits']==[{'pct':100,'policy':fixture['debug_backend_id']}]
assert db.debug_email_backends.get(fixture['debug_backend_id'])['cid']==fixture['provider_id']
for table in ('policies','sinks','mailgun','ses','sparkpost','easylink','smtprelays'):
    assert not db.single('select 1 from '+table+' where id=%s',fixture['debug_backend_id'])
print('Persisted local route verified: one owned debug-log backend; no external transport or fallback')
