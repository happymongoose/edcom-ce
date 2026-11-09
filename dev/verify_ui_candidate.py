"""Exact local HTTPS readback with a fixture trust root, never TLS bypass."""
import json,ssl,sys
from pathlib import Path
from urllib.request import build_opener,HTTPSHandler,ProxyHandler
from urllib.error import HTTPError
sys.path.insert(0,'/workspace/dev/release_tools')
from frontend_assets import verify_public
opener=build_opener(ProxyHandler({}),HTTPSHandler(context=ssl.create_default_context(cafile='/results/edcom-ui-local-ca.pem')))
reports={}
for name,root in [('candidate','/candidate'),('previous','/previous')]:
    origin='https://edcom-ui-'+name+'.fixture.invalid:8443'
    reports[name]=verify_public(origin,root,opener.open)
    for path in ('/static/missing-ui.js','/editor/missing-ui.css','/fonts/missing-ui.woff2','/img/missing-ui.png'):
        try:
            with opener.open(origin+path,timeout=10) as response:raise AssertionError('Missing static object returned '+str(response.status))
        except HTTPError as error:assert error.code==404
    try:opener.open(origin+'/api/workspace/overview',timeout=10)
    except HTTPError as error:assert error.code==401
    else:raise AssertionError('Unauthenticated API unexpectedly accepted')
    with opener.open(origin+'/workspace/emails',timeout=10) as response:
        assert response.headers.get_content_type()=='text/html'
        assert response.read()==(Path(root)/'index.html').read_bytes()
Path('/results/edcom-ui-https-'+sys.argv[1]+'.json').write_text(json.dumps(reports,indent=2))
print(json.dumps(reports))
