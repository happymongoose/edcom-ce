"""Create a named, mail-log-only LOCAL browser fixture; never a production seeder."""
import argparse
import json
import os
import secrets
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--provider-user',required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    if os.environ.get('EDCOM_UI_DEV_FIXTURE')!='1':raise SystemExit('Explicit local development fixture authorisation required')
    from api.shared import config  # noqa: F401
    if urlsplit(os.environ.get('webroot','')).hostname not in ('localhost','127.0.0.1','::1'):
        raise SystemExit('Refusing a non-loopback EDCOM configuration')
    connection=urlsplit(os.environ.get('postgres_conn',''))
    if connection.hostname!='database' or connection.port!=5432 or connection.path!='/edcom':
        raise SystemExit('Refusing a database outside the verified local Docker fixture connection')
    if args.output.exists():raise SystemExit('Fixture credentials already exist; inspect the existing fixture instead of overwriting them')
    import bcrypt
    import shortuuid
    from falcon import testing
    from api.app import application
    from api.shared.db import DB
    from api.shared.contacts import initialize_cid
    from PIL import Image,ImageDraw
    db=DB()
    provider=db.row("select cid,data from users where lower(data->>'username')=lower(%s) and data->'admin'='true'::jsonb",args.provider_user)
    if provider is None:raise SystemExit('Expected local administrator not found')
    parent=provider[0]
    frontend=db.single('select id from frontends where cid=%s order by id limit 1',parent)
    if not frontend:raise SystemExit('An owned frontend is required')
    customer,uid,backend,route=[shortuuid.uuid() for _ in range(4)]
    password=secrets.token_urlsafe(24);username='ui-'+uid.lower()+'@fixture.invalid'
    now=datetime.utcnow().isoformat()+'Z';name='UI overhaul acceptance · synthetic fixture'
    rules=[{'default':True,'domaingroup':'','splits':[{'pct':100,'policy':backend}]}]
    with db.transaction():
        db.execute('insert into debug_email_backends(id,cid,data) values(%s,%s,%s)',backend,parent,{'name':'UI acceptance capture only','ui_fixture':True})
        db.execute('insert into routes(id,cid,data) values(%s,%s,%s)',route,parent,{'name':'UI fixture · log only','rules':rules,'published':{'rules':rules,'usedefault':False},'usedefault':False,'dirty':False,'modified':now})
        company={'name':name,'admin':False,'frontend':frontend,'routes':[route],'paid':True,'inreview':False,'price':None,'credits':None,'period':'monthly',
                 'minlimit':999999,'hourlimit':999999,'daylimit':999999,'monthlimit':999999,'skip_list_validation':True,'exampletemplate':False,
                 'automation_processing_enabled':False,'automation_diagnostics_visible':True,'broadcast_subject_tests_enabled':True,'created':now,'ui_fixture':True}
        db.execute('insert into companies(id,cid,data) values(%s,%s,%s)',customer,parent,company)
        initialize_cid(db,customer)
        user={'username':username,'fullname':'UI acceptance customer','companyname':name,'admin':False,'hash':bcrypt.hashpw(password.encode(),bcrypt.gensalt()).decode(),
              'apikey':secrets.token_urlsafe(32),'newuser':False,'changepass':False,'ui_fixture':True}
        db.execute('insert into users(id,cid,data) values(%s,%s,%s)',uid,customer,user)
        db.execute('insert into clientdkim(id,cid,data) values(%s,%s,%s)',shortuuid.uuid(),customer,{'name':'fixture.invalid','verified':True,'ui_fixture':True,'serverentry':None})
    client=testing.TestClient(application)
    login=client.simulate_post('/api/login',json={'username':username,'password':password})
    if login.status_code!=200:raise SystemExit('Local fixture Login failed; no credential details printed')
    headers={'X-Auth-UID':login.json['uid'],'X-Auth-Cookie':login.json['cookie']}
    def post(path,document):
        response=client.simulate_post(path,json=document,headers=headers)
        if not 200<=response.status_code<300:raise RuntimeError('Fixture API failed at '+path+' with '+str(response.status_code))
        return response.json
    lst=post('/api/lists',{'name':'UI acceptance audience'})
    emails=[]
    for number in range(5):
        email='person'+str(number)+'@fixture.invalid';emails.append(email)
        post('/api/lists/'+lst['id']+'/feed',{'email':email,'data':{'Name':'Owned person '+str(number)},'tags':['ui-fixture']})
    db.execute('insert into unsublogs(cid,email,rawhash,unsubscribed,complained,bounced) values(%s,%s,0,true,false,false)',customer,emails[-1])
    sender={'fromname':'UI fixture sender','returnpath':'sender@fixture.invalid','fromemail':'sender@fixture.invalid','replyto':'replies@fixture.invalid'}
    body='<h1>Local UI acceptance</h1><p>Hello {{Name,default=friend}} — Café £5 &amp; more.</p>'+''.join('<p>Long email paragraph '+str(n)+'. This fixture must remain editable and its footer reachable.</p>' for n in range(80))+'<p><a href="{{!!unsublink}}">Unsubscribe</a></p>'
    common={'name':'UI acceptance draft','subject':'UI acceptance — Café £5','when':'draft','rawText':body,'parts':[],'bodyStyle':{},'lists':[lst['id']],'route':route,**sender}
    raw=post('/api/broadcasts',{**common,'type':'raw'})
    visual=post('/api/broadcasts',{**common,'name':'UI visual acceptance draft','type':'wysiwyg'})
    transactional=post('/api/transactional/templates',{'name':'UI transactional fixture','subject':'UI transactional {{name}}','type':'raw','rawText':'<p>Hello {{name}}</p>','parts':[],**sender})
    automation=post('/api/automations',{'name':'UI acceptance journey'})
    automation_email=post('/api/automations/'+automation['id']+'/emails',{'name':'UI journey email','subject':'UI journey subject','type':'raw','rawText':'<p>UI journey draft only.</p>',**sender})
    response=client.simulate_patch('/api/automations/'+automation['id'],json={'entry':{'type':'manual'},'reentry':'once','draft':{'nodes':[
        {'id':'send','type':'send_email','label':'Send welcome','automation_email_id':automation_email['id']},
        {'id':'wait','type':'wait_duration','label':'Wait before continuing','duration':{'days':0,'hours':0,'minutes':5}},
        {'id':'exit','type':'exit','label':'Finish'}]}},headers=headers)
    if response.status_code!=200:raise SystemExit('Local workflow fixture could not be saved')
    image=Image.new('RGB',(320,100),'#e8efff');ImageDraw.Draw(image).text((20,40),'Local UI fixture signature',fill='#17212b')
    image_path=args.output.with_suffix('.png');image.save(image_path)
    result={'username':username,'password':password,'customer_id':customer,'provider_id':parent,'user_id':uid,'route_id':route,'debug_backend_id':backend,
            'list_id':lst['id'],'emails':emails,'raw_id':raw['id'],'visual_id':visual['id'],'transactional_id':transactional['id'],'automation_id':automation['id'],
            'automation_email_id':automation_email['id'],'image_path':str(image_path),'expected_contacts':5,'expected_unsubscribed':1}
    fd=os.open(str(args.output),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as stream:json.dump(result,stream)
    print('Local log-only fixture created. Private configuration:',str(args.output))
    print('Customer ID:',customer)


if __name__=='__main__':main()
