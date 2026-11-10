"""Customer-bound Postmark feedback; no mail submission and no unsigned callbacks."""
import base64,hashlib,hmac,re
from datetime import datetime
import falcon
from . import customer_connections as connections
from .delivery_admission import recipient_lock
from .shared.db import open_db
from .shared import contacts
from .shared.utils import get_webroot


def password(owner,ident):
    # Domain separation keeps this one-way credential independent of encrypted
    # SMTP envelopes; it cannot decrypt those envelopes or another tenant's data.
    return hmac.new(connections.cipher()._signing_key,('postmark-feedback:v1:'+owner+':'+ident).encode(),hashlib.sha256).hexdigest()


class Setup:
    def on_post(self,req,resp):
        owner=connections.authorize(req,True);doc=req.context.get('doc');row=connections.current(req.context['db'],owner,'postmark')
        if not isinstance(doc,dict) or set(doc)!={'revision'} or type(doc['revision']) is not int or not row or row[1]!=doc['revision'] or not row[3]:
            raise falcon.HTTPConflict(title='Reload and save the Postmark connection before viewing webhook setup.')
        root=get_webroot()
        if not root.startswith('https://'):raise falcon.HTTPBadRequest(title='HTTPS is required for Postmark webhooks')
        try:credential=password(owner,row[0])
        except connections.SecretUnavailable:raise falcon.HTTPServiceUnavailable(title='Encrypted connection storage is unavailable') from None
        req.context['result']={'url':root+'/api/customer-postmark-feedback/'+row[0],'username':row[0],'password':credential,'events':['Delivery','Bounce','SpamComplaint'],'include_content':False}
        resp.set_header('Cache-Control','no-store')


class Feedback:
    def on_post(self,req,resp,connection_id):
        from . import automations as a,automation_providers as providers,events
        with open_db() as db:
            owner=db.single("select owner_cid from customer_connections where id=%s and provider='postmark'",connection_id)
            try:
                auth=req.get_header('Authorization') or ''
                if not owner or not auth.startswith('Basic ') or len(auth)>1024:raise ValueError()
                user,secret=base64.b64decode(auth[6:],validate=True).decode('ascii').split(':',1)
                valid=hmac.compare_digest(user,connection_id) and hmac.compare_digest(secret,password(owner,connection_id))
            except connections.SecretUnavailable:raise falcon.HTTPServiceUnavailable(title='Encrypted connection storage is unavailable') from None
            except (ValueError,UnicodeError):valid=False
            if not valid:raise falcon.HTTPForbidden(title='Invalid Postmark feedback authentication')
            doc=req.context.get('doc')
            if not isinstance(doc,dict):raise falcon.HTTPBadRequest(title='Invalid Postmark feedback')
            record=doc.get('RecordType')
            if record not in ('Delivery','Bounce','SpamComplaint'):
                req.context['result']={'status':'ignored','reason':'unsupported_record_type'};return
            metadata=doc.get('Metadata')
            if not isinstance(metadata,dict) or not all(isinstance(metadata.get(key),str) and len(metadata[key])<=64 for key in ('edcom_run_id','edcom_tracking_id')):
                # Postmark's Verify button sends an example without EDCOM's
                # message metadata. Acknowledge it without any state mutation.
                req.context['result']={'status':'ignored','reason':'no_edcom_message_identity'};return
            run_id=metadata['edcom_run_id'];tracking_id=metadata['edcom_tracking_id']
            message_id=doc.get('MessageID');recipient=doc.get('Recipient') if record=='Delivery' else doc.get('Email')
            if not isinstance(message_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',message_id) or not isinstance(recipient,str) or len(recipient)>320:
                raise falcon.HTTPBadRequest(title='Invalid Postmark message identity')
            row=db.row("""select r.automation_id,e.contact_email,r.data from automation_step_runs r
                join automation_enrolments e on e.id=r.enrolment_id and e.cid=r.cid and e.automation_id=r.automation_id and e.contact_id=r.contact_id
                where r.id=%s and r.cid=%s and r.node_type='send_email'""",run_id,owner)
            if not row or row[1].lower()!=recipient.lower():raise falcon.HTTPForbidden(title='Invalid Postmark feedback scope')
            with db.transaction():
                recipient_lock(db,owner,row[1]);contacts.lock_exit_rule_changes(db,owner)
                with a._locked_automation(db,owner,row[0]):
                    data=db.single('select data from automation_step_runs where id=%s and cid=%s for update',run_id,owner)
                    if (data.get('delivery_provider')!='postmark' or data.get('provider_connection_id')!=connection_id
                        or data.get('provider_tracking_id')!=tracking_id or data.get('provider_attempt_state') not in ('accepted','uncertain','reserved')
                        or (data.get('provider_message_id') and data['provider_message_id']!=message_id)):
                        raise falcon.HTTPForbidden(title='Invalid Postmark feedback scope')
                    if data.get('provider_stream_id') and doc.get('MessageStream')!=data['provider_stream_id']:
                        raise falcon.HTTPForbidden(title='Invalid Postmark message stream')
                    kind='delivery' if record=='Delivery' else 'complaint' if record=='SpamComplaint' or doc.get('Type')=='SpamComplaint' else 'hard_bounce' if doc.get('Type')=='HardBounce' else 'provider_error' if doc.get('Type') in ('SMTPApiError','SMTPAPIError') else 'soft_bounce'
                    received=dict(data.get('provider_feedback') or {})
                    if kind in received:
                        req.context['result']={'status':'duplicate'};return
                    received[kind]={'message_id':message_id,'received_at':a._utc_now()}
                    update={'provider_feedback':received,'provider_message_id':message_id,'provider_attempt_state':'accepted','email_delivery_status':'accepted','sent':True}
                    if not data.get('provider_metrics_recorded'):
                        providers.record_acceptance(db,owner,run_id,connection_id,row[1]);update['provider_metrics_recorded']=True
                    update['provider_delivery_status']='complaint' if 'complaint' in received else 'hard_bounce' if 'hard_bounce' in received else 'delivered' if 'delivery' in received else kind
                    if kind=='delivery':update['delivery_confirmed']=True
                    else:
                        events.hourstats_insert(db,owner,owner,datetime.utcnow(),'postmark',row[1].rsplit('@',1)[-1],'pool',connection_id,run_id,int(kind=='complaint'),0,0,0,soft=int(kind=='soft_bounce'),hard=int(kind=='hard_bounce'),err=int(kind=='provider_error'))
                        if kind in ('hard_bounce','complaint'):
                            if not events.apply_automation_unsubscribe(db,run_id,'',sender_cid=owner,contact_email=row[1],event_type='hard' if kind=='hard_bounce' else 'complaint',tracking_id=tracking_id):
                                raise falcon.HTTPForbidden(title='Invalid Postmark suppression scope')
                    a._patch_step_run(db,owner,run_id,update)
                    # A callback can settle an uncertain SMTP admission, but
                    # never automatically resumes a held automation or resends.
                    if data.get('provider_attempt_state')!='accepted':
                        from . import automation_subject_tests
                        automation_subject_tests.outcome(db,owner,run_id,'accepted')
            req.context['result']={'status':'applied','event':kind}
        resp.set_header('Cache-Control','no-store')
