import pytest
import shortuuid
from unittest.mock import patch
from api import automations
from api.automation_email_publications import live_row


@pytest.fixture
def scenario():
    # Reuse the established real API/enrolment fixture without inheriting its tests.
    from test_automation_subject_tests import TestAutomationSubjectTests
    case=TestAutomationSubjectTests(methodName='runTest')
    case.setUp()
    try:yield case
    finally:
        case.tearDown();case.doCleanups()


def edit(case,body,**extra):
    path='/api/studio/automations/'+case.a+'/emails/'+case.e
    current=case.simulate_get(path,headers=case.headers())
    return case.simulate_patch(path,json={'rawText':body,**extra},headers={**case.headers(),'If-Match':current.headers['etag'],'X-EDCOM-Draft':'true'})


def test_first_studio_edit_freezes_existing_live_email_until_deliberate_publication(scenario):
    case=scenario
    original=live_row(case.db,case.cid,case.a,case.e)[3]['rawText']
    result=edit(case,'<p>Unpublished new content</p>',subject='Unpublished subject')
    assert result.status_code==200,result.text
    assert case.user_get('/api/studio/automations/'+case.a+'/emails/'+case.e)['rawText']=='<p>Unpublished new content</p>'
    assert case.user_get('/api/automations/'+case.a+'/emails/'+case.e)['rawText']==original
    assert case.db.single('select data from automation_emails where cid=%s and id=%s',case.cid,case.e)['rawText']==original
    assert live_row(case.db,case.cid,case.a,case.e)[3]['rawText']==original
    with patch('api.automations.generate_html',side_effect=lambda db,email,*args,**kwargs:(email['rawText'],[])):
        case.execute_step(case.enrol())
    assert case.mail.call_args[0][3]==original
    assert case.mail.call_args[0][10]=='Baseline'
    case.user_post('/api/automations/'+case.a+'/publish')
    assert live_row(case.db,case.cid,case.a,case.e)[3]['rawText']=='<p>Unpublished new content</p>'


def test_later_email_edit_invalidates_an_already_open_publication_review(scenario):
    case=scenario
    assert edit(case,'<p>First draft</p>').status_code==200
    review=case.user_get('/api/automations/'+case.a+'/publish-impact')['review']
    assert edit(case,'<p>Second draft</p>').status_code==200
    result=case.simulate_post('/api/automations/'+case.a+'/publish',json={'request_id':shortuuid.uuid(),'review':review,'resolutions':{}},headers=case.headers())
    assert result.status_code==409,result.text
    assert live_row(case.db,case.cid,case.a,case.e)[3]['rawText']=='<p>Same body</p>'


def test_legacy_edit_contract_is_preserved_until_new_studio_mode_is_selected(scenario):
    case=scenario;path='/api/automations/'+case.a+'/emails/'+case.e
    case.user_patch(path,json={'rawText':'<p>Legacy explicit save</p>'})
    assert live_row(case.db,case.cid,case.a,case.e)[3]['rawText']=='<p>Legacy explicit save</p>'
    assert edit(case,'<p>New draft</p>').status_code==200
    # The legacy explicit-save contract remains live; studio drafts stay separate.
    case.user_patch(path,json={'rawText':'<p>Later legacy client draft edit</p>'})
    assert live_row(case.db,case.cid,case.a,case.e)[3]['rawText']=='<p>Later legacy client draft edit</p>'
    assert case.user_get('/api/studio/automations/'+case.a+'/emails/'+case.e)['rawText']=='<p>New draft</p>'


def test_missing_or_foreign_publication_never_falls_back_to_the_editable_draft(scenario):
    case=scenario
    assert edit(case,'<p>Private draft</p>').status_code==200
    case.db.execute('delete from automation_email_publications where cid=%s and automation_id=%s',case.cid,case.a)
    assert live_row(case.db,case.cid,case.a,case.e)[3]['rawText']=='<p>Same body</p>'
    assert live_row(case.db,case.admin_cookie['cid'],case.a,case.e) is None


def test_studio_draft_mode_requires_conditional_revision_and_cannot_mutate_live_on_failure(scenario):
    case=scenario;path='/api/automations/'+case.a+'/emails/'+case.e
    result=case.simulate_patch(path,json={'rawText':'<p>Should not persist</p>'},headers={**case.headers(),'X-EDCOM-Draft':'true'})
    assert result.status_code==400,result.text
    assert case.user_get(path)['rawText']=='<p>Same body</p>'


def test_studio_copy_and_links_use_draft_without_changing_legacy_sources(scenario):
    case=scenario
    body='<p>Private draft <a href="https://draft.fixture.invalid/new">New link</a></p>'
    assert edit(case,body).status_code==200
    base='/api/studio/automations/'+case.a+'/emails/'+case.e
    duplicate=case.user_post(base+'/duplicate')
    assert duplicate['rawText']==body
    assert case.user_get('/api/automations/'+case.a+'/emails/'+case.e)['rawText']=='<p>Same body</p>'
    copied=case.user_post('/api/studio/automations/'+case.a+'/emails/from-source',json={'source_type':'automation_email','source_id':case.e})
    assert copied['rawText']==body
    links=case.user_get(base+'/links')['links']
    assert 'https://draft.fixture.invalid/new' in str(links)
    assert live_row(case.db,case.cid,case.a,case.e)[3]['rawText']=='<p>Same body</p>'


def test_failed_publication_rolls_back_promotion_and_retains_the_editable_draft(scenario):
    case=scenario
    assert edit(case,'<p>Still private after failed publish</p>').status_code==200
    case.db.execute('update automations set data=data||%s where cid=%s and id=%s',{'name':''},case.cid,case.a)
    result=case.simulate_post('/api/automations/'+case.a+'/publish',headers=case.headers())
    assert result.status_code==400,result.text
    assert live_row(case.db,case.cid,case.a,case.e)[3]['rawText']=='<p>Same body</p>'
    assert case.user_get('/api/studio/automations/'+case.a+'/emails/'+case.e)['rawText']=='<p>Still private after failed publish</p>'
