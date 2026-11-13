"""Account-scoped, atomic copy-only Markdown import into email drafts."""
import copy
import falcon, shortuuid
from . import email_text_transfer as text
from .shared.crud import check_noadmin
from .shared.utils import user_log


def setup_for(db,cid,aid,eid,data):
    from . import automation_subject_tests as tests
    current=tests.active(db,cid,aid,eid)
    if current:
        return {'variants':[{k:v[k] for k in ('subject','weight')} for v in current['variants']],
                **{k:current[k] for k in ('maximum_sends','hours','metric')}}
    return copy.deepcopy(data.get('imported_subject_test'))


def rows(db,cid,aid):
    return list(db.execute("""select e.id,coalesce(d.data,e.data) from automation_emails e
        left join automation_email_drafts d on d.cid=e.cid and d.automation_id=e.automation_id and d.email_id=e.id
        where e.cid=%s and e.automation_id=%s order by lower(coalesce(d.data,e.data)->>'name'),e.id""",cid,aid))


class Transfer:
    def on_get(self,req,resp,id):
        from . import automations as a
        check_noadmin(req);db=req.context['db'];cid=db.get_cid()
        with a._locked_automation(db,cid,id) as auto:
            emails=[]
            for eid,data in rows(db,cid,id):
                setup=setup_for(db,cid,id,eid,data);definition=text.definition(data)
                emails.append({'id':eid,'email':definition,'setup':setup,'fingerprint':text.fingerprint(definition,setup)})
            try:document=text.export_document(cid,id,auto['name'],emails)
            except (text.TransferError,TypeError,KeyError,RecursionError) as exc:
                raise falcon.HTTPBadRequest(title='Unable to export editable emails',description=str(exc) if isinstance(exc,text.TransferError) else 'A saved design needs review in its original editor.') from None
        req.context['result']={'markdown':document,'filename':'automation-'+id+'-editable.md'}
        resp.set_header('Cache-Control','no-store')

    def on_post(self,req,resp,id):
        from . import automations as a, automation_email_publications as drafts, automation_subject_tests as tests
        from .shared.send import validate_sender_domains
        check_noadmin(req);db=req.context['db'];cid=db.get_cid();doc=req.context.get('doc') or {}
        if not isinstance(doc,dict) or set(doc)!={'markdown','confirm_overwrite'} or doc['confirm_overwrite'] is not True:
            raise falcon.HTTPBadRequest(title='Confirm that importing overwrites email drafts')
        a._require_unarchived(a._automation_for_email_route(db,id))
        try:payload,selected=text.parse_document(doc['markdown'])
        except (text.TransferError,ValueError,KeyError,TypeError,RecursionError,OverflowError) as exc:
            raise falcon.HTTPBadRequest(title='Unable to import editable emails',description=str(exc) if isinstance(exc,text.TransferError) else 'The file contains an invalid design. Export it again from EDCOM.') from None
        with a._locked_automation(db,cid,id) as auto:
            a._require_unarchived(auto)
            existing=rows(db,cid,id);by_id=dict(existing);origins={}
            for eid,data in existing:
                for origin in (data.get('text_imports') or {}):
                    if origin in origins:raise falcon.HTTPConflict(title='Duplicate import origins need review')
                    origins[origin]=eid
            planned=[];copied=updated=unchanged=0
            for item in selected:
                source=item['source'];origin=text.digest([payload['source_scope'],payload['automation_id'],source['id']])
                same=payload['source_scope']==cid and payload['automation_id']==id
                target=source['id'] if same else origins.get(origin)
                if same and target not in by_id:raise falcon.HTTPConflict(title='An exported email no longer exists',description='Export the current email drafts again.')
                previous=by_id.get(target);previous_setup=setup_for(db,cid,id,target,previous) if previous is not None else None
                current=text.fingerprint(previous,previous_setup) if previous is not None else None
                receipt=(previous or {}).get('text_imports',{}).get(origin,{})
                if previous is not None and current!=source['fingerprint'] and not (receipt.get('source_fingerprint')==source['fingerprint'] and receipt.get('last_applied_fingerprint')==current):
                    raise falcon.HTTPConflict(title='Email drafts changed since export',description='Export the latest drafts before importing. No emails were overwritten.')
                email=item['email'];setup=item['setup'];a._validate_doc(email,a.AUTOMATION_EMAIL_CREATE_SCHEMA)
                # Existing exact settings/design survive byte for byte; validation never supplies defaults.
                a._prepare_automation_email_patch(email)
                if previous is not None and email.get('type')!=previous.get('type'):
                    raise falcon.HTTPBadRequest(title='An existing email editor type cannot change')
                active=tests.active(db,cid,id,target) if target else None
                if active and setup!=previous_setup:
                    raise falcon.HTTPConflict(title='Subject variants in an existing experiment cannot be overwritten',description='Use the experiment controls to add a challenger or start another test.')
                shared=('type','fromname','fromemail','replyto','returnpath','track_replies','reply_tags')
                if active and active['status'] in ('collecting','observing') and any(email.get(k)!=previous.get(k) for k in shared):
                    raise falcon.HTTPConflict(title='Choose a subject winner before changing sender or reply settings')
                if previous is None or any(email.get(k)!=previous.get(k) for k in ('fromemail','returnpath')):
                    validate_sender_domains(db,cid,email.get('fromemail') or email.get('returnpath'),email.get('returnpath'))
                after=text.fingerprint(email,setup)
                if current==after:
                    unchanged+=1
                    # Remember this baseline too, without changing identity or publication state.
                data=copy.deepcopy(previous or {});data.update(copy.deepcopy(email))
                # Remove fields deliberately absent in the exported definition when making a copy; existing imports cannot erase unrelated metadata.
                if not active:
                    if setup is not None:data['imported_subject_test']=copy.deepcopy(setup)
                    else:data.pop('imported_subject_test',None)
                mappings=dict(data.get('text_imports') or {})
                mappings[origin]={'source_fingerprint':source['fingerprint'],'last_applied_fingerprint':after}
                if len(mappings)>200:raise falcon.HTTPBadRequest(title='Too many import origins for one email; export the current automation instead')
                data['text_imports']=mappings
                if previous is None:
                    target=shortuuid.uuid();data.update(created=a._utc_now(),modified=a._utc_now());copied+=1
                elif current!=after:data['modified']=a._utc_now();updated+=1
                planned.append((target,data,previous is None,previous!=data))
            changes=[row for row in planned if row[3]]
            if changes:drafts.begin_draft_edit(db,auto)
            for eid,data,new,changed in changes:
                if new:db.execute('insert into automation_emails(id,cid,automation_id,data) values(%s,%s,%s,%s)',eid,cid,id,data)
                else:drafts.save_draft(db,cid,id,eid,data)
            user_log(req,'import','imported email text into automation ','automations',id,'.')
            req.context['result']={'copied':copied,'updated':updated,'unchanged':unchanged,'email_ids':[row[0] for row in planned],
                'message':'Email drafts saved. Publish from the automation editor when ready; no workflow or enrolment was changed.'}
