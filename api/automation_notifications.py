"""Fixed-address operational notifications, distinct from contact marketing mail."""
import html,re
from email import policy
from email.message import EmailMessage
from email.utils import formataddr,formatdate,parseaddr
import falcon
from . import automation_providers as providers,provider_transport as transport
from .shared.send import send_backend_mail,validate_sender_domains,MailNotSentError


def address(value,field,optional=False):
    if optional and not value:return ''
    if (not isinstance(value,str) or len(value)>254 or value!=value.strip() or not value.isascii()
        or parseaddr(value)[1]!=value or not re.fullmatch(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?",value)
        or '{{' in value or '..' in value or value.startswith('.') or '.@' in value):
        raise falcon.HTTPBadRequest(title='Invalid notification '+field,description='Use one fixed email address without a display name or contact variables.')
    domain=value.rsplit('@',1)[-1]
    if '.' not in domain or any(not part or part.startswith('-') or part.endswith('-') or len(part)>63 for part in domain.split('.')):
        raise falcon.HTTPBadRequest(title='Invalid notification '+field)
    return value


def validate(db,cid,node):
    for field in ('recipient_email','fromemail'):address(node.get(field),field)
    address(node.get('replyto',''),'replyto',True)
    for field,limit in (('fromname',256),('subject',256),('message',16384)):
        value=node.get(field,'')
        if (not isinstance(value,str) or len(value)>limit or (field!='fromname' and not value.strip())
            or any(ord(c)<32 and (field!='message' or c not in '\n\t') for c in value) or '\x7f' in value):
            raise falcon.HTTPBadRequest(title='Invalid notification '+field)
    if '{{' in node.get('fromname',''):raise falcon.HTTPBadRequest(title='Notification sender must be fixed')
    if node.get('delivery_service') not in ('edcom','postmark'):raise falcon.HTTPBadRequest(title='Select Velocity or Postmark')
    if node['delivery_service']=='edcom':validate_sender_domains(db,cid,node['fromemail'],node['fromemail'])


def content(node,variables):
    subject=re.sub(r'[\x00-\x1f\x7f]',' ',providers.personalize(node['subject'],variables,limit=8192))
    # Native subjects are templated by the sender too. Refuse unresolved or
    # variable-supplied template syntax rather than substituting the team recipient.
    if not subject.strip() or '{{' in subject:raise falcon.HTTPBadRequest(title='Notification subject contains unresolved contact fields')
    message=providers.personalize(node['message'],variables,limit=65536)
    message=re.sub(r'[\x00-\x08\x0b-\x1f\x7f]','',message)
    body='<html><body><div style="white-space:pre-wrap">'+html.escape(message).replace('{','&#123;').replace('}','&#125;')+'</div></body></html>'
    return subject,message,body


def submit(db,cid,node,run_id,variables,config=None,secret=None,tracking_id=None):
    from . import automations as a
    validate(db,cid,node);subject,message,body=content(node,variables)
    recipient=node['recipient_email'];sender=node['fromemail'];replyto=node.get('replyto') or sender
    fromaddr=formataddr((node.get('fromname',''),sender))
    if node['delivery_service']=='postmark':
        mail=EmailMessage(policy=policy.SMTP);mail['From']=fromaddr;mail['To']=recipient;mail['Reply-To']=replyto
        mail['Subject']=subject;mail['Date']=formatdate();mail['Message-ID']='<'+tracking_id+'@'+sender.rsplit('@',1)[-1]+'>'
        mail['X-PM-KeepID']='true';mail['X-PM-Message-Stream']=config['stream_id']
        mail['X-PM-TrackOpens']='false';mail['X-PM-TrackLinks']='None'
        mail.set_content(message);mail.add_alternative(body,subtype='html')
        outcome=transport.postmark_submit(config,secret,mail.as_bytes(),sender,recipient)
    else:
        route=a._automation_execution_route(db,cid)
        try:
            send_backend_mail(db,cid,route,body,fromaddr,sender,sender.rsplit('@',1)[-1],replyto,
                recipient,recipient,subject,campid=run_id,text=message,source_type='automation_notification',
                source_id=run_id,delivery_class='transactional',untracked_recipient=True)
        except MailNotSentError:raise transport.TransportError('notification_not_sent') from None
        except Exception:raise transport.TransportError('submission_uncertain',uncertain=True) from None
        outcome={'accepted':True,'delivery_confirmed':False}
    outcome.update(sent=True,recipient_email=recipient,subject=subject,email_delivery_status='accepted',email_sent_at=a._utc_now(),notification=True)
    return outcome
