"""Draft/live email separation, under the existing automation transition lock."""
import falcon
from .shared.edit_revision import revision as edit_revision


def snapshot(db,cid,automation_id):
    # Copy inside PostgreSQL; do not materialise every full email in Python.
    db.execute('''insert into automation_email_publications(cid,automation_id,email_id,data)
        select cid,automation_id,id,data from automation_emails where cid=%s and automation_id=%s
        on conflict(cid,automation_id,email_id) do update set data=excluded.data''',cid,automation_id)


def mark_draft_edit(req,automation,draft=False):
    enabled=automation.get('email_drafts_enabled') is True
    requested=draft or req.get_header('X-EDCOM-Draft')=='true'
    if requested and not req.get_header('If-Match'):
        raise falcon.HTTPBadRequest(title='A current draft revision is required')
    if not enabled and not requested:return
    begin_draft_edit(req.context['db'],automation)

def begin_draft_edit(db,automation):
    enabled=automation.get('email_drafts_enabled') is True;cid=db.get_cid()
    if not enabled and automation.get('published'):
        # Freeze the original live content before the first new-studio edit.
        snapshot(db,cid,automation['id'])
    revision=automation.get('email_draft_revision',0)
    if type(revision) is not int or revision<0:
        raise falcon.HTTPConflict(title='The email draft revision needs review')
    db.automations.patch(automation['id'],{'email_drafts_enabled':True,'email_draft_revision':revision+1})


def live_row(db,cid,automation_id,email_id):
    # This remains the legacy live source, so rolling back application code can
    # never expose an unpublished new-studio draft to the old execution engine.
    return db.row('select id,cid,automation_id,data from automation_emails where cid=%s and automation_id=%s and id=%s',cid,automation_id,email_id)


def draft_row(db,cid,automation_id,email_id):
    return db.row('''select e.id,e.cid,e.automation_id,coalesce(d.data,e.data)
        from automation_emails e left join automation_email_drafts d
        on d.cid=e.cid and d.automation_id=e.automation_id and d.email_id=e.id
        where e.cid=%s and e.automation_id=%s and e.id=%s''',cid,automation_id,email_id)


def check_revision(req,row):
    if row is None:raise falcon.HTTPNotFound(title='Draft not found')
    if not req.get_header('If-Match'):raise falcon.HTTPBadRequest(title='A current draft revision is required')
    if req.get_header('If-Match')!=edit_revision(row[3]):
        raise falcon.HTTPPreconditionFailed(title='This draft changed in another window',description='Your changes have not been saved. Keep this copy before opening the latest draft.')


def save_draft(db,cid,automation_id,email_id,document):
    db.execute('''insert into automation_email_drafts(cid,automation_id,email_id,data) values(%s,%s,%s,%s)
        on conflict(cid,automation_id,email_id) do update set data=excluded.data''',cid,automation_id,email_id,document)


def promote(db,cid,automation_id):
    db.execute('''update automation_emails e set data=d.data from automation_email_drafts d
        where e.cid=%s and e.automation_id=%s and d.cid=e.cid and d.automation_id=e.automation_id and d.email_id=e.id''',cid,automation_id)
    db.execute('delete from automation_email_drafts where cid=%s and automation_id=%s',cid,automation_id)
