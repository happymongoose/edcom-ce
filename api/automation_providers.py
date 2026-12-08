"""Customer-owned automation delivery with durable, fail-closed handoff receipts."""
import hashlib
import html as html_module
import json
import re
from datetime import datetime
from email import policy
from email.message import EmailMessage
from email.utils import formatdate,parseaddr
from html.parser import HTMLParser
from urllib.parse import urlsplit,urlencode,quote
import falcon
import shortuuid
from . import customer_connections as connections
from . import provider_transport as transport
from .delivery_admission import recipient_lock
from .shared import contacts
from .shared.utils import get_webroot,remove_newlines
from .shared.send import encrypt

PROVIDERS=('postmark','ntfy')
TOKEN=re.compile(r'{{\s*([A-Za-z][A-Za-z0-9 _.-]{0,63})(?:,\s*default=([^{}]{0,256}))?\s*}}')


def fingerprint(provider,config):
    return hashlib.sha256(json.dumps(connections.context(provider,config),sort_keys=True,separators=(',',':')).encode()).hexdigest()


def connection(db,cid,provider,ident,expected=None):
    row=connections.current(db,cid,provider)
    if not row or row[0]!=ident or not row[3]:
        raise falcon.HTTPBadRequest(title='Automation connection unavailable',description='Save the selected customer connection in Settings, then review and publish this draft.')
    connections.validate(provider,dict(row[2],revision=row[1]))
    if expected and fingerprint(provider,row[2])!=expected:
        raise falcon.HTTPBadRequest(title='Automation connection destination changed',description='The server, username, stream or authentication method changed. Review and republish the draft before sending.')
    try:secret=connections.unseal(cid,row[0],provider,row[2],row[3])
    except connections.SecretUnavailable:
        raise falcon.HTTPBadRequest(title='Automation connection unavailable',description='Encrypted credentials could not be loaded. Ask the operator to check the saved connection.') from None
    return row,secret


def prepare_node(db,cid,node):
    provider='ntfy' if node.get('type')=='send_ntfy' else ('postmark' if node.get('type')=='send_postmark' else node.get('delivery_service','edcom'))
    if provider not in PROVIDERS:return
    row,_=connection(db,cid,provider,node.get('provider_connection_id'))
    if provider=='ntfy':node['topic']=validate_notification(node,row[2])
    node['provider_connection_context']=fingerprint(provider,row[2])


def validate_notification(node,config=None):
    topic=node.get('topic') or (config or {}).get('default_topic','')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',topic):
        raise falcon.HTTPBadRequest(title='Notification topic is required',description='Select a topic or save a default topic in the customer ntfy connection.')
    for field,limit in (('title',256),('message',4096)):
        value=node.get(field)
        if not isinstance(value,str) or not value.strip() or len(value)>limit or any(ord(ch)<32 and (field=='title' or ch not in '\n\t') for ch in value) or '\x7f' in value:
            raise falcon.HTTPBadRequest(title='Invalid notification content',description='Enter a title and message within the displayed limits.')
    if type(node.get('priority',3)) is not int or not 1<=node.get('priority',3)<=5:
        raise falcon.HTTPBadRequest(title='Invalid notification priority')
    click=node.get('click_url','')
    if click:
        try:
            u=urlsplit(click)
            if len(click)>2048 or u.scheme!='https' or not u.hostname or u.username is not None or u.password is not None or any(ord(c)<33 for c in click) or '{{' in click:raise ValueError()
        except (ValueError,TypeError):raise falcon.HTTPBadRequest(title='Invalid notification link',description='Use a fixed HTTPS URL without credentials.') from None
    return topic


def values(db,cid,enrolment):
    row=db.row(f'select email,props from contacts."contacts_{cid}" where contact_id=%s',enrolment['contact_id'])
    if not row or row[0].lower()!=enrolment['contact_email'].lower():
        raise falcon.HTTPBadRequest(title='Automation contact identity changed')
    props=row[1] or {}
    if not isinstance(props,dict) or len(props)>1000:raise falcon.HTTPBadRequest(title='Contact variables exceed their limit')
    result={};size=0
    for key,items in props.items():
        if isinstance(key,str) and isinstance(items,list) and items and type(items[0]) in (str,int,float,bool):
            value=str(items[0]);size+=len(key.encode())+len(value.encode())
            if len(value)>65536 or size>256*1024:raise falcon.HTTPBadRequest(title='Contact variables exceed their limit')
            result[key]=value
    result['Email']=row[0]
    return result


def personalize(source,variables,escaped=False,limit=1048576):
    if not isinstance(source,str) or len(source.encode())>limit:raise falcon.HTTPBadRequest(title='Automation message exceeds its size limit')
    def replace(match):
        value=variables.get(match.group(1).strip(),match.group(2) or '')
        return html_module.escape(str(value),quote=True) if escaped else str(value)
    chunks=[];size=0;position=0
    for match in TOKEN.finditer(source):
        for chunk in (source[position:match.start()],replace(match)):
            size+=len(chunk.encode())
            if size>limit:raise falcon.HTTPBadRequest(title='Rendered automation message exceeds its size limit')
            chunks.append(chunk)
        position=match.end()
    tail=source[position:];size+=len(tail.encode())
    if size>limit:raise falcon.HTTPBadRequest(title='Rendered automation message exceeds its size limit')
    chunks.append(tail)
    return ''.join(chunks)



class PlainText(HTMLParser):
    def __init__(self):super().__init__();self.text=[];self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','head'):self.hidden+=1
        if tag in ('br','p','div','li'):self.text.append('\n')
    def handle_endtag(self,tag):
        if tag in ('script','style','head'):self.hidden=max(0,self.hidden-1)
    def handle_data(self,data):
        if not self.hidden:self.text.append(data)


def postmark_message(cid,run_id,enrolment,config,compiled,subject,fromaddr,replyto,variables,tracking_id):
    root=get_webroot()
    if not root.startswith('https://'):raise falcon.HTTPBadRequest(title='Encrypted tracking URL is required')
    compiled=re.sub(r'(?P<prefix>(?:&|&amp;)p=)(?P<token>{{[^{}]+}})',lambda m:m.group('prefix')+quote(personalize(m.group('token'),variables,limit=4096),safe=''),compiled)
    body=personalize(compiled,variables,escaped=True)
    replacements={'!!trackingid':tracking_id,'!!uid':encrypt(enrolment['contact_email']),'!!webroot':root,'!!campid':run_id,'!!to':enrolment['contact_email'],'!!domain':parseaddr(fromaddr)[1].rsplit('@',1)[-1]}
    for key,value in replacements.items():body=body.replace('{{'+key+'}}',html_module.escape(value,quote=True))
    if re.search(r'{{!![^{}]+}}',body):raise falcon.HTTPBadRequest(title='Unsupported email tracking token')
    subject=remove_newlines(personalize(subject,variables,limit=8192))
    subject=''.join(c if ord(c)>=32 and ord(c)!=127 else ' ' for c in subject)
    msg=EmailMessage(policy=policy.SMTP)
    clean=lambda value:re.sub(r'[\x00-\x1f\x7f]',' ',value)
    msg['From']=clean(fromaddr);msg['To']=enrolment['contact_email'];msg['Reply-To']=clean(replyto)
    msg['Subject']=subject;msg['Date']=formatdate();msg['Message-ID']='<'+tracking_id+'@'+urlsplit(root).hostname+'>'
    msg['X-PM-KeepID']='true';msg['X-PM-Metadata-edcom_run_id']=run_id;msg['X-PM-Metadata-edcom_tracking_id']=tracking_id
    msg['X-PM-Message-Stream']=config['stream_id'];msg['X-PM-TrackOpens']='false';msg['X-PM-TrackLinks']='None'
    unsub=root+'/l?'+urlencode({'t':'unsub','r':tracking_id,'c':run_id,'u':replacements['!!uid']})
    msg['List-Unsubscribe']='<'+unsub+'>';msg['List-Unsubscribe-Post']='List-Unsubscribe=One-Click'
    parser=PlainText();parser.feed(body)
    msg.set_content(''.join(parser.text).strip());msg.add_alternative(body,subtype='html')
    return msg.as_bytes(),parseaddr(clean(fromaddr))[1],subject


def execute(db,cid,automation_id,enrolment,claim_token,node,run_id,email=None):
    from . import automations as a,automation_exit_rules as exits
    provider=node['delivery_service'] if node['type']=='notify_email' else ('postmark' if node['type'] in ('send_email','send_postmark') else 'ntfy')
    sequence=max(0,a._safe_int(enrolment.get('provider_action_sequence'),0))
    with a._locked_automation(db,cid,automation_id):
        previous=db.row("select id,data from automation_step_runs where cid=%s and automation_id=%s and enrolment_id=%s and node_id=%s and id<>%s and data->>'provider_attempt_sequence'=%s and data->>'provider_attempt_state' in ('reserved','accepted','uncertain') order by data->>'created' desc limit 1",cid,automation_id,enrolment['id'],node['id'],run_id,str(sequence))
        if previous:
            if previous[1].get('provider_attempt_state')=='accepted':
                return {'delivery_provider':provider,'provider_attempt_state':'accepted','provider_duplicate_avoided':True,'provider_action_sequence':sequence+1,'accepted':True,'sent':provider in ('postmark','edcom')}
            raise falcon.HTTPBadRequest(title='Automation provider delivery uncertain',description='An earlier attempt may have been accepted. This step is held to avoid a duplicate; reconcile it before retrying.')
        a._patch_step_run(db,cid,run_id,{'provider_attempt_state':'reserved','delivery_provider':provider,'provider_connection_id':node.get('provider_connection_id'),'provider_attempt_sequence':sequence,**({'recipient_email':node['recipient_email']} if node['type']=='notify_email' else {}),**({'provider_tracking_id':'pm-'+shortuuid.uuid()} if provider=='postmark' else {})})
    outcome=None;failure=None
    # The committed reservation survives a crash or a later transaction failure.
    # Consent/exit/automation/connection locks serialize the bounded handoff with
    # unsubscribe, pause, publication and credential changes.
    with db.transaction():
        recipient_lock(db,cid,enrolment['contact_email']);contacts.lock_exit_rule_changes(db,cid)
        with a._locked_automation(db,cid,automation_id) as automation:
            current=db.single('select data from automation_enrolments where cid=%s and automation_id=%s and id=%s for update',cid,automation_id,enrolment['id'])
            if not current or current.get('claim_token')!=claim_token:raise falcon.HTTPConflict(title='Automation execution claim was lost')
            run_data=db.single('select data from automation_step_runs where cid=%s and id=%s for update',cid,run_id)
            try:
                # Enrolment revision records when the contact joined. Publication
                # already reconciles occupied nodes; execution uses the current
                # snapshot. Only a change since THIS step was prepared is stale.
                if automation.get('archived') or automation.get('status')=='paused' or automation.get('published_revision')!=run_data.get('published_revision'):
                    raise falcon.HTTPBadRequest(title='Automation changed before provider submission',description='Review this held step before resuming.')
                if node['type'] in ('send_email','send_postmark'):
                    from .delivery_policy_blocks import require_clear
                    require_clear(db,cid,enrolment['contact_email'])
                if exits.apply(db,cid,automation,enrolment['id'],'before_provider_submission'):
                    outcome={'accepted':False,'sent':False,'suppressed':True,'suppression_reason':'exit_rule_observed_before_submission'}
                else:
                    reason=a._automation_send_suppression_reason(db,cid,enrolment['contact_id'],enrolment['contact_email'])
                    if reason:outcome={'accepted':False,'sent':False,'suppressed':True,'suppression_reason':reason}
                if outcome is None:
                    row=secret=None;metadata={}
                    if provider!='edcom':
                        db.execute('select pg_advisory_xact_lock(hashtextextended(%s,0))','customer-connection:'+cid+':'+provider)
                        row,secret=connection(db,cid,provider,node.get('provider_connection_id'),node.get('provider_connection_context'))
                        metadata={'provider_connection_revision':row[1],'provider_connection_id':row[0]}
                    variables=values(db,cid,enrolment)
                    if node['type']=='notify_email':
                        from .automation_notifications import submit
                        outcome=submit(db,cid,node,run_id,variables,row[2] if row else None,secret,run_data.get('provider_tracking_id'))
                    elif provider=='postmark':
                        tracking_id=run_data['provider_tracking_id']
                        wire,sender,subject=postmark_message(cid,run_id,enrolment,row[2],email['html'],email['subject'],email['fromaddr'],email['replyto'],variables,tracking_id)
                        outcome=transport.postmark_submit(row[2],secret,wire,sender,enrolment['contact_email'])
                        outcome.update(sent=True,subject=subject,provider_stream_id=row[2]['stream_id'],provider_metrics_recorded=True,provider_tracking_id=tracking_id,email_delivery_status='accepted',email_sent_at=a._utc_now())
                        record_acceptance(db,cid,run_id,row[0],enrolment['contact_email'])
                    else:
                        topic=validate_notification(node,row[2])
                        payload={'topic':topic,'title':re.sub(r'[\x00-\x1f\x7f]',' ',personalize(node['title'],variables,limit=1024)),'message':re.sub(r'[\x00-\x08\x0b-\x1f\x7f]',' ',personalize(node['message'],variables,limit=8192)),'priority':node.get('priority',3)}
                        if node.get('click_url'):payload['click']=node['click_url']
                        outcome=transport.ntfy_publish(row[2],secret,payload)
                    outcome.update(metadata,delivery_provider=provider,provider_attempt_state='accepted',provider_action_sequence=sequence+1)
            except transport.TransportError as exc:
                failure=exc
                outcome={'delivery_provider':provider,'provider_attempt_state':'uncertain' if exc.uncertain else 'not_sent','provider_error_code':exc.code}
                if provider=='postmark' or node['type']=='notify_email':outcome['email_delivery_status']='uncertain' if exc.uncertain else 'not_sent'
            except falcon.HTTPError as exc:
                failure=exc;outcome={'delivery_provider':provider,'provider_attempt_state':'not_sent'}
                if provider=='postmark' or node['type']=='notify_email':outcome['email_delivery_status']='not_sent'
            if outcome.get('suppressed'):
                outcome.update(delivery_provider=provider,provider_attempt_state='skipped',provider_action_sequence=sequence+1)
                if provider=='postmark' or node['type']=='notify_email':outcome['email_delivery_status']='not_sent'
            a._patch_step_run(db,cid,run_id,outcome)
    if failure:
        if isinstance(failure,falcon.HTTPError):raise failure
        if failure.uncertain:raise falcon.HTTPBadRequest(title='Automation provider delivery uncertain',description='The provider may have accepted this message. The step is held to avoid a duplicate; reconcile delivery before retrying.')
        if failure.retryable:
            error=falcon.HTTPBadRequest(title='Automation provider temporarily unavailable',description='Submission was definitely not accepted. Processing will retry with bounded backoff.')
            error.provider_retry_after=failure.retry_after
            raise error
        raise falcon.HTTPBadRequest(title='Automation provider rejected submission',description='Check the saved connection, sender approval and topic permissions. No provider response or credentials are shown here.')
    return outcome


def record_acceptance(db,cid,run_id,connection_id,recipient):
    # Automation identity is explicit: never look up or update campaigns/messages
    # by the same opaque ID. SMTP acceptance is a send, not a delivery receipt.
    db.execute("""insert into hourstats
        (id,cid,campcid,ts,sinkid,domaingroupid,ip,settingsid,campid,complaint,unsub,open,click,send,soft,hard,err,defercnt)
        values (%s,%s,%s,date_trunc('hour',now()),'postmark',%s,'pool',%s,%s,0,0,0,0,1,0,0,0,0)
        on conflict on constraint hourstats_uniq do update set send=hourstats.send+1""",
        shortuuid.uuid(),cid,cid,recipient.rsplit('@',1)[-1],connection_id,run_id)


def tracking_identity(db,run_id,tracking_id,encrypted_email,link_id=None):
    from .shared.send import unencrypt
    row=db.row("""select r.cid,e.contact_email,r.data from automation_step_runs r
        join automation_enrolments e on e.id=r.enrolment_id and e.cid=r.cid and e.automation_id=r.automation_id and e.contact_id=r.contact_id
        where r.id=%s and r.node_type='send_email' and r.data->>'delivery_provider'='postmark' for update of r""",run_id)
    if not row or row[2].get('provider_tracking_id')!=tracking_id or row[1].lower()!=(unencrypt(encrypted_email) or '').lower():
        raise falcon.HTTPBadRequest(title='Invalid Postmark tracking scope')
    if row[2].get('provider_attempt_state') not in ('accepted','uncertain'):
        raise falcon.HTTPBadRequest(title='Postmark submission is not confirmed')
    if link_id and not db.single("select exists(select 1 from links l where l.id=%s and (l.campaign=%s or exists(select 1 from link_tag_actions a where a.link_id=l.id and a.message_id=%s and a.cid=%s)))",link_id,run_id,run_id,row[0]):
        raise falcon.HTTPBadRequest(title='Invalid Postmark link scope')
    return row[0],row[2]['provider_connection_id']
