"""Operator-only DKIM staging; no DNS edits, key activation or delivery actions."""
import base64,hashlib,json,re,copy
from datetime import datetime,timezone
from pathlib import Path
from Crypto.PublicKey import RSA
from .deliverability_checks import domain
PLAN=Path('/config/dkim-rotation.json')
def fingerprint(settings):
    return hashlib.sha256(json.dumps(settings,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def selector(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,63}',value):raise ValueError('invalid_selector')
    return value
def stage(settings,domains,new_selector,at=None):
    selector(new_selector)
    if not isinstance(domains,list) or not 1<=len(domains)<=4 or len(set(domains))!=len(domains):raise ValueError('invalid_domains')
    entries=settings.get('entries',{})
    plan={'format':1,'created_at':(at or datetime.now(timezone.utc)).isoformat(),'source_fingerprint':fingerprint(settings),'entries':{}}
    for name in domains:
        domain(name)
        old=entries.get(name)
        if not isinstance(old,dict) or not old.get('private'):raise ValueError('missing_active_key')
        RSA.import_key(old['private'])
        previous=old.get('selector') or settings.get('selector') or 'dkim'
        if new_selector==previous:raise ValueError('new_selector_required')
        key=RSA.generate(2048)
        public=base64.b64encode(key.publickey().export_key(format='DER')).decode()
        plan['entries'][name]={'selector':new_selector,'previous_selector':previous,
          'private':key.export_key().decode(),'txtvalue':'v=DKIM1; k=rsa; p='+public}
    return plan
def public(plan):
    if not isinstance(plan,dict) or plan.get('format')!=1 or not re.fullmatch('[0-9a-f]{64}',plan.get('source_fingerprint','')):raise ValueError('invalid_plan')
    entries=plan.get('entries')
    if not isinstance(entries,dict) or not 1<=len(entries)<=4:raise ValueError('invalid_plan')
    records=[]
    for name,entry in sorted(entries.items()):
        domain(name);chosen=selector(entry['selector']);selector(entry['previous_selector'])
        if chosen==entry['previous_selector']:raise ValueError('selector_collision')
        key=RSA.import_key(entry['private'])
        if key.size_in_bits()!=2048 or not key.has_private():raise ValueError('invalid_staged_key')
        expected='v=DKIM1; k=rsa; p='+base64.b64encode(key.publickey().export_key(format='DER')).decode()
        if entry['txtvalue']!=expected:raise ValueError('public_private_mismatch')
        records.append({'domain':name,'name':chosen+'._domainkey.'+name,'type':'TXT','value':expected,'previous_selector':entry['previous_selector'],'key_bits':2048})
    return {'created_at':plan['created_at'],'records':records,'activation_performed':False,
      'instructions':'Add these new TXT records alongside the existing signing records. Keep the old records. EDCOM will check publication; switching active signing still needs a verified operator rollout and a received-email check.'}
def candidate_settings(plan,active_settings,lookup):
    records=public(plan)['records']
    if fingerprint(active_settings)!=plan['source_fingerprint']:raise ValueError('active_settings_changed')
    for row in records:
        if lookup.records(row['name'],'TXT')!=[row['value']]:raise ValueError('dns_not_published')
    candidate=copy.deepcopy(active_settings)
    for name,entry in plan['entries'].items():
        candidate['entries'][name].update({k:entry[k] for k in ('private','selector','txtvalue')})
    return candidate
def activated(plan,settings):
    return bool(plan.get('activated_at') and plan.get('active_fingerprint')==fingerprint(settings)
        and all(settings.get('entries',{}).get(name,{}).get(k)==entry[k]
                for name,entry in plan['entries'].items() for k in ('private','selector','txtvalue')))
def observation(config,lookup,make,active_settings=None):
    if not PLAN.exists():return None
    if PLAN.is_symlink() or not PLAN.is_file() or PLAN.stat().st_size>32768:raise ValueError('invalid_plan_file')
    plan=json.loads(PLAN.read_text())
    if plan.get('owner_cid')!=config['owner_cid']:raise ValueError('wrong_plan_owner')
    result=public(plan)
    allowed={s['from_domain'] for s in config['senders']}|{s['domain'] for s in config.get('dkim_selectors',[])}
    if any(row['domain'] not in allowed for row in result['records']):raise ValueError('plan_scope')
    if active_settings is None:
        from .shared.db import open_db
        with open_db() as db:
            with db.transaction():
                db.execute('SET TRANSACTION READ ONLY')
                db.execute("SET LOCAL statement_timeout='5s'")
                active_settings=db.single('select data from dkimentries where cid=%s',config['owner_cid']) or {}
    result['activation_performed']=activated(plan,active_settings)
    result['source_current']=result['activation_performed'] or fingerprint(active_settings)==plan['source_fingerprint']
    if not result['source_current']:
        result['all_published']=False
        return make('dkim-rotation','Email signing upgrade','dns','warning',
            'Active signing settings changed after key preparation',result,
            'Review or prepare the staged keys again before editing DNS. No signing change was made.')
    for row in result['records']:
        records=lookup.records(row['name'],'TXT')
        # Exact generated record is intentional: this is staged publication proof.
        row['published']=records==[row['value']]
    result['all_published']=all(row['published'] for row in result['records'])
    if result['activation_performed']:
        return make('dkim-rotation','Email signing upgrade','dns','pass' if result['all_published'] else 'failure',
            'Stronger signing keys are active and published' if result['all_published'] else 'Active signing records are missing from DNS',
            result,'Keep the old public records while historical emails may still be verified.' if result['all_published']
            else 'Restore the active public signing records and verify received email signatures.')
    return make('dkim-rotation','Email signing upgrade','dns','warning',
        'New signing records are published; activation is pending' if result['all_published'] else 'New signing records need publishing',result,
        'The server administrator can verify and activate the prepared keys.' if result['all_published'] else 'Ask the DNS owner to add the prepared TXT records. Keep all existing signing records.')
