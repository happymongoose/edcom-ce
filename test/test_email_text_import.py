import copy,json
import pytest
from unittest.mock import patch
from api import email_text_transfer as t
from test_email_text_transfer import fixtures,change

@pytest.fixture
def case():
    from test_automation_emails import TestAutomationEmails
    f=TestAutomationEmails(methodName='runTest');f.setUp()
    try:yield f
    finally:f.tearDown();f.doCleanups()

def endpoint(aid):return '/api/automations/'+aid+'/email-text'

def exported(f,aid):return f.user_get(endpoint(aid))['markdown']

def load(f,aid):return f.user_get('/api/studio/automations/'+aid+'/emails')

def imported(f,aid,document):return f.simulate_post(endpoint(aid),json={'markdown':document,'confirm_overwrite':True},headers=f.headers())

def emails(f,aid):
    for email in fixtures():f.create_email(aid,**email)

def test_export_new_automation_import_exact_fields_and_repeat_without_duplicates(case):
    f=case;a=f.create_automation();b=f.create_automation();emails(f,a['id'])
    workflow=copy.deepcopy(f.db.automations.get(b['id']).get('draft'));source_before=load(f,a['id']);document=exported(f,a['id'])
    with patch('api.email_text_import.setup_for',wraps=__import__('api.email_text_import',fromlist=['setup_for']).setup_for),patch('api.shared.send.validate_sender_domains'):
        response=imported(f,b['id'],document);assert response.status_code==200,response.text
        assert response.json['copied']==4
        again=imported(f,b['id'],document);assert again.status_code==200,again.text;assert again.json['copied']==0;assert again.json['unchanged']==4
    target=load(f,b['id']);assert len(target)==4
    assert [t.definition(e) for e in target]==[t.definition(e) for e in source_before]
    from api.shared.utils import generate_html
    for original,cloned in zip(source_before,target):
        assert generate_html(f.db,original,'same-transfer-fixture','images',noopens=True,nolinks=True)==generate_html(f.db,cloned,'same-transfer-fixture','images',noopens=True,nolinks=True)
    assert load(f,a['id'])==source_before;assert f.db.automations.get(b['id']).get('draft')==workflow
    assert not f.db.single('select count(*) from automation_enrolments where automation_id=%s',b['id'])
    assert not f.db.single('select count(*) from automation_subject_tests where automation_id=%s',b['id'])
    payload=t.parse_document(exported(f,b['id']))[0]
    assert [e['email'] for e in payload['emails']]==[t.definition(e) for e in source_before]

def test_same_automation_text_updates_only_drafts_and_retry_is_idempotent(case):
    f=case;a=f.create_automation();e=f.create_email(a['id'],type='raw',rawText='<p>Hello</p>')
    document=exported(f,a['id']);edited=change(document,'body0','Changed {{Name}} & gift')
    before=f.user_get('/api/automations/'+a['id']+'/emails/'+e['id'])
    response=imported(f,a['id'],edited);assert response.status_code==200,response.text;assert response.json['updated']==1
    draft=load(f,a['id'])[0];assert draft['rawText']=='<p>Changed {{Name}} &amp; gift</p>'
    assert f.user_get('/api/automations/'+a['id']+'/emails/'+e['id'])==before
    revision=f.db.automations.get(a['id'])['email_draft_revision']
    again=imported(f,a['id'],edited);assert again.status_code==200,again.text
    assert f.db.automations.get(a['id'])['email_draft_revision']==revision
    further=imported(f,a['id'],change(document,'body0','Second edit'));assert further.status_code==200,further.text
    assert load(f,a['id'])[0]['rawText']=='<p>Second edit</p>'

def test_stale_file_and_atomic_validation_leave_every_email_intact(case):
    f=case;a=f.create_automation();f.create_email(a['id'],type='raw');f.create_email(a['id'],type='raw')
    document=exported(f,a['id']);first=load(f,a['id'])[0]
    f.db.execute('update automation_emails set data=data||%s where id=%s',{'subject':'Changed in editor'},first['id'])
    before=load(f,a['id']);response=imported(f,a['id'],change(document,'body0','Overwrite'))
    assert response.status_code==409,response.text;assert load(f,a['id'])==before
    invalid=change(exported(f,a['id']),'subject','')
    assert imported(f,a['id'],invalid).status_code==400;assert load(f,a['id'])==before
    assert not f.db.single('select count(*) from automation_email_drafts where automation_id=%s',a['id'])

def test_archived_confirmation_cross_account_and_deleted_ids_are_rejected(case):
    f=case;a=f.create_automation();e=f.create_email(a['id'],type='raw');document=exported(f,a['id'])
    no=f.simulate_post(endpoint(a['id']),json={'markdown':document,'confirm_overwrite':False},headers=f.headers());assert no.status_code==400
    f.db.automations.patch(a['id'],{'archived':True});assert imported(f,a['id'],document).status_code==409
    f.db.automations.patch(a['id'],{'archived':False})
    f.db.execute('update automations set cid=%s where id=%s','foreign-account',a['id'])
    try:assert imported(f,a['id'],document).status_code==403
    finally:f.db.execute('update automations set cid=%s where id=%s',f.user_cookie['cid'],a['id'])
    f.db.execute('delete from automation_emails where id=%s',e['id']);assert imported(f,a['id'],document).status_code==409

def test_repeated_import_into_copy_allows_further_file_edits_but_not_editor_overwrites(case):
    f=case;a=f.create_automation();b=f.create_automation();f.create_email(a['id'],type='raw',rawText='<p>Hello</p>')
    document=exported(f,a['id']);assert imported(f,b['id'],document).status_code==200
    assert imported(f,b['id'],change(document,'body0','Edited copy')).status_code==200
    copied=load(f,b['id'])[0];assert copied['rawText']=='<p>Edited copy</p>'
    f.db.execute('update automation_email_drafts set data=data||%s where email_id=%s',{'subject':'Manual newer edit'},copied['id'])
    before=load(f,b['id']);assert imported(f,b['id'],change(document,'body0','Stale edit')).status_code==409
    assert load(f,b['id'])==before

def test_new_copy_preserves_inactive_subject_setup_without_experiments_and_active_variants_are_immutable(case):
    f=case;a=f.create_automation();b=f.create_automation();e=f.create_email(a['id'],type='raw')
    setup={'variants':[{'subject':'First','weight':30},{'subject':'Second','weight':70}],'maximum_sends':2000,'hours':2000,'metric':'ctr'}
    f.db.execute('update automation_emails set data=data||%s where id=%s',{'imported_subject_test':setup},e['id'])
    document=exported(f,a['id']);response=imported(f,b['id'],document);assert response.status_code==200,response.text
    assert load(f,b['id'])[0]['imported_subject_test']==setup
    assert not f.db.single('select count(*) from automation_subject_tests where automation_id=%s',b['id'])
    test_id='owned-subject-'+e['id']
    f.db.execute('insert into automation_subject_tests(id,cid,automation_id,email_id,data) values(%s,%s,%s,%s,%s)',test_id,f.user_cookie['cid'],a['id'],e['id'],dict(setup,status='collecting'))
    try:
        current=exported(f,a['id']);before=load(f,a['id'])
        response=imported(f,a['id'],change(current,'variant0','Forbidden variant change'))
        assert response.status_code==409,response.text;assert load(f,a['id'])==before
        body=imported(f,a['id'],change(current,'body0','Allowed body change'));assert body.status_code==200,body.text
    finally:f.db.execute('delete from automation_subject_tests where id=%s',test_id)

def test_batch_failure_after_first_planned_copy_rolls_back_everything(case):
    f=case;a=f.create_automation();b=f.create_automation();f.create_email(a['id'],name='First',type='raw');f.create_email(a['id'],name='Second',type='raw')
    document=exported(f,a['id']);before=f.db.automations.get(b['id'])
    # A later invalid email must not leave the earlier planned copy behind.
    invalid=document.replace('<!-- edcom-text:e1.subject -->\n``````text\nSubject\n``````','<!-- edcom-text:e1.subject -->\n``````text\n\n``````')
    response=imported(f,b['id'],invalid);assert response.status_code==400,response.text
    assert load(f,b['id'])==[];assert f.db.automations.get(b['id'])==before

def test_simultaneous_copy_requests_create_one_email(case):
    from concurrent.futures import ThreadPoolExecutor
    f=case;a=f.create_automation();b=f.create_automation();f.create_email(a['id'],type='raw')
    document=exported(f,a['id'])
    with ThreadPoolExecutor(max_workers=2) as executor:
        results=list(executor.map(lambda unused:imported(f,b['id'],document),range(2)))
    assert [result.status_code for result in results]==[200,200],[(r.status_code,r.text) for r in results]
    assert sum(result.json['copied'] for result in results)==1;assert len(load(f,b['id']))==1

def test_database_failure_mid_batch_rolls_back_copies_and_draft_revision(case):
    from api.shared.db import DB
    f=case;a=f.create_automation();b=f.create_automation();f.create_email(a['id'],type='raw');f.create_email(a['id'],type='raw')
    document=exported(f,a['id']);before=f.db.automations.get(b['id']);execute=DB.execute;inserts=[]
    def fail_second(db,query,*args,**kwargs):
        if isinstance(query,str) and query.startswith('insert into automation_emails'):
            inserts.append(1)
            if len(inserts)==2:raise RuntimeError('Owned isolated batch failure')
        return execute(db,query,*args,**kwargs)
    with patch.object(DB,'execute',fail_second):response=imported(f,b['id'],document)
    assert response.status_code==500,response.text;assert len(inserts)==2
    assert load(f,b['id'])==[];assert f.db.automations.get(b['id'])==before

def test_empty_export_and_upload_budget_return_clear_errors_without_writes(case):
    f=case;a=f.create_automation();response=f.simulate_get(endpoint(a['id']),headers=f.headers())
    assert response.status_code==400,response.text;assert 'no emails' in response.text
    oversized=f.simulate_post(endpoint(a['id']),headers={**f.headers(),'Content-Type':'application/json'},body='x'*(16*1024*1024+1))
    assert oversized.status_code==413,oversized.text;assert load(f,a['id'])==[]

def test_uploaded_email_content_is_not_copied_to_request_body_logs(case):
    f=case;a=f.create_automation();f.create_email(a['id'],type='raw');document=exported(f,a['id'])
    with patch('api.app.log.debug') as debug:
        result=imported(f,a['id'],document)
    assert result.status_code==200,result.text
    assert not any('request body' in str(call) for call in debug.call_args_list)
