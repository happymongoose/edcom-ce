import copy,json,pytest
from api import native_telemetry as n
from test_native_telemetry import report
def current():
 d=report();d['campaigns'].update(spools=2,oldest_age_seconds=600,classes={
  'bulk':{'spools':1,'unknown_age':0,'oldest_age_seconds':600},
  'transactional':{'spools':1,'unknown_age':0,'oldest_age_seconds':300},
  'unclassified':{'spools':0,'unknown_age':0,'oldest_age_seconds':None}})
 return d
def test_class_contract_accepts_old_and_current_and_warns_only_for_retained_urgent_work():
 assert n.validate(json.dumps(report()).encode())
 d=n.validate(json.dumps(current()).encode());assert n.summary(d)[0]=='warning'
 d['campaigns']['classes']['transactional']['oldest_age_seconds']=299
 assert n.summary(n.validate(json.dumps(d).encode()))[0]=='pass'
@pytest.mark.parametrize('change',['missing','extra','bool_count','negative','overflow','sum','age_total','missing_age','invented_age','unclassified_complete','unknown_total'])
def test_class_contract_refuses_partial_inconsistent_or_untrusted_shape(change):
 d=current();c=d['campaigns']['classes']
 if change=='missing':del c['bulk']
 if change=='extra':c['private_recipient@example.test']={}
 if change=='bool_count':c['bulk']['spools']=True
 if change=='negative':c['bulk']['spools']=-1
 if change=='overflow':c['bulk']['spools']=10**30
 if change=='sum':c['bulk']['spools']=4
 if change=='age_total':c['bulk']['oldest_age_seconds']=601
 if change=='missing_age':c['bulk']['oldest_age_seconds']=None
 if change=='invented_age':c['unclassified']['oldest_age_seconds']=10
 if change=='unclassified_complete':c['bulk']['spools']=0;c['bulk']['oldest_age_seconds']=None;c['unclassified'].update(spools=1,oldest_age_seconds=600)
 if change=='unknown_total':c['bulk']['unknown_age']=1
 with pytest.raises(n.TelemetryError):n.validate(json.dumps(d).encode())

def waits():
 return {'bulk':{'waiting':3,'oldest_age_seconds':120,'unknown_age':0},
 'transactional':{'waiting':2,'oldest_age_seconds':360,'unknown_age':0},'complete':True,'issues':[]}
def test_connection_waits_warn_and_do_not_claim_total_message_age():
 d=report();d['connection_waits']=waits()
 assert n.summary(n.validate(json.dumps(d).encode()))[0]=='warning'
 d['connection_waits']['transactional'].update(waiting=0,oldest_age_seconds=None)
 assert n.summary(n.validate(json.dumps(d).encode()))[0]=='pass'
@pytest.mark.parametrize('change',['bool','negative','missing_age','invented_age','missing_count','wrong_complete','unknown','private_field'])
def test_connection_wait_contract_never_treats_invalid_or_missing_counters_as_empty(change):
 d=report();d['connection_waits']=waits();p=d['connection_waits']['transactional']
 if change=='bool':p['waiting']=True
 if change=='negative':p['waiting']=-1
 if change=='missing_age':p['oldest_age_seconds']=None
 if change=='invented_age':p['waiting']=0
 if change=='missing_count':p['waiting']=None
 if change=='wrong_complete':d['connection_waits']['complete']=False
 if change=='unknown':p['unknown_age']=1
 if change=='private_field':p['recipient']='private@example.test'
 with pytest.raises(n.TelemetryError):n.validate(json.dumps(d).encode())
def test_busy_connection_runtime_is_unknown_with_nullable_counts():
 d=report();d['connection_waits']={'bulk':{'waiting':None,'oldest_age_seconds':None,'unknown_age':0},
 'transactional':{'waiting':None,'oldest_age_seconds':None,'unknown_age':0},'complete':False,'issues':['runtime_busy']}
 d['complete']=False;assert n.summary(n.validate(json.dumps(d).encode()))[0]=='unknown'
