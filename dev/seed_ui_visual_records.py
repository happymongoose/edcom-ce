"""Add inactive local content fixtures for visual detail-route inspection."""
import json,os
from pathlib import Path
from urllib.parse import urlsplit
from api.shared import config
from api.shared.db import DB
from api.app import application
from falcon import testing

source=Path('/results/edcom-ui-local-fixture.json');target=Path('/results/edcom-ui-visual-fixture.json')
if target.exists():raise SystemExit('Visual fixtures already exist; use the saved private configuration')
assert urlsplit(os.environ['webroot']).hostname in ('localhost','127.0.0.1')
f=json.loads(source.read_text());assert f['username'].endswith('@fixture.invalid')
db=DB();assert db.single("select count(*) from companies where id=%s and data->'ui_fixture'='true'::jsonb",f['customer_id'])==1
c=testing.TestClient(application);login=c.simulate_post('/api/login',json={'username':f['username'],'password':f['password']});assert login.status_code==200
h={'X-Auth-UID':login.json['uid'],'X-Auth-Cookie':login.json['cookie']}
def request(method,path,data):
 r=c.simulate_request(path=path,method=method,json=data,headers=h)
 assert 200<=r.status_code<300,(path,r.status_code)
 return r.json
sender={'fromname':'UI visual fixture','fromemail':'sender@fixture.invalid','replyto':'replies@fixture.invalid','returnpath':'sender@fixture.invalid'}
funnel=request('POST','/api/funnels',{'name':'UI visual inactive legacy sequence','type':'relative','active':False,'multiple':False,'tags':[],'exittags':[],'messages':[],'route':f['route_id'],**sender})
message=request('POST','/api/messages',{'funnel':funnel['id'],'initialize':False,'type':'raw','rawText':'<h1>Visual fixture email</h1><p>Readable owned content.</p>','subject':'UI visual legacy email','parts':[],'bodyStyle':{},'days':[True]*7,'dayoffset':0,'who':'all',**{k:[] for k in ('supplists','supptags','suppsegs','openaddtags','openremtags','clickaddtags','clickremtags','sendaddtags','sendremtags')}})
request('PATCH','/api/funnels/'+funnel['id'],{'messages':[{'id':message['id'],'whennum':0,'whentype':'mins','whentime':'',**sender}]})
form=request('POST','/api/forms',{'name':'UI visual unpublished form','display':'inline','modallocation':'','inlinelocation':'','slidelocation':'bottom-right','hellolocation':'top','mobile':{'display':'inline','modallocation':'','inlinelocation':'','slidelocation':'bottom-right','hellolocation':'top'},'list':f['list_id'],'funnel':'','tags':[],'submitaction':'msg','submitmsg':'Thank you for subscribing!','submiturl':'','showdelaysecs':0,'showwhen':'','hideaftersubmit':True,'returnaftersubmit':False,'returnaftersubmitdays':3,'hideaftershow':False,'returnaftershow':False,'returnaftershowdays':1})
f.update(funnel_id=funnel['id'],message_id=message['id'],form_id=form['id'])
fd=os.open(str(target),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as out:json.dump(f,out)
print('Inactive owned visual content fixtures saved; no sends, enrolments, publication or consent changes')
