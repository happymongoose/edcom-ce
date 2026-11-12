"""Message-scoped inbound replies. Human correspondence stays in the mailbox."""
import base64
import hashlib
import hmac
import http.client
import json
import re
import secrets
from datetime import datetime
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import parseaddr
from urllib.parse import urlsplit, urlunsplit, quote

import falcon
from . import customer_connections as connections
from . import provider_transport as transport
from .shared.db import open_db
from .shared.utils import get_webroot, user_log

MAX_INBOUND = 20 * 1024 * 1024
REPLY_TYPES = ('replied_email', 'not_replied_email')


def stamp():
    return datetime.utcnow().isoformat() + 'Z'


def password(cid, connection_id):
    return hmac.new(connections.cipher()._signing_key,
        ('postmark-replies:v1:' + cid + ':' + connection_id).encode(), hashlib.sha256).hexdigest()


def postmark_api(token, method='GET', doc=None):
    # Fixed official destination, TLS validation, no redirects or secret logging.
    conn = http.client.HTTPSConnection('api.postmarkapp.com', timeout=10)
    try:
        body = json.dumps(doc).encode() if doc is not None else None
        conn.request(method, '/server', body=body, headers={'X-Postmark-Server-Token': token,
            'Accept': 'application/json', 'Content-Type': 'application/json'})
        response = conn.getresponse()
        raw = response.read(131073)
        if response.status != 200 or len(raw) > 131072:
            raise ValueError()
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except Exception:
        raise falcon.HTTPBadGateway(title='Postmark reply setup could not be confirmed',
            description='A Postmark Server API token is required as both SMTP username and password. Check the saved connection and try again.') from None
    finally:
        conn.close()


def setting(db, cid):
    row = db.row('select connection_id,data from automation_reply_settings where cid=%s', cid)
    return dict(row[1], connection_id=row[0]) if row else None


class Settings:
    def on_get(self, req, resp):
        cid = connections.authorize(req)
        db = req.context['db']
        current = setting(db, cid)
        counts = list(db.execute("select data->>'forward_status',count(*) from automation_replies where cid=%s group by data->>'forward_status'", cid))
        req.context['result'] = {'configured': bool(current), 'forwarding': dict(counts)}
        resp.set_header('Cache-Control', 'no-store')

    def on_post(self, req, resp):
        cid = connections.authorize(req, True)
        db = req.context['db']
        doc = req.context.get('doc') or {}
        row = connections.current(db, cid, 'postmark')
        if set(doc) != {'revision'} or not row or not row[3] or row[1] != doc['revision']:
            raise falcon.HTTPConflict(title='Reload and save the Postmark connection first')
        root = get_webroot().rstrip('/')
        parsed = urlsplit(root)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise falcon.HTTPBadRequest(title='Reply tracking requires a public HTTPS application URL')
        token = connections.unseal(cid, row[0], 'postmark', row[2], row[3])
        if row[2]['username'] != token:
            raise falcon.HTTPBadRequest(title='Use a Postmark Server API token for reply tracking',
                description='Stream-specific SMTP tokens cannot configure inbound processing.')
        server = postmark_api(token)
        address = server.get('InboundAddress') or ''
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,38}@inbound\.postmarkapp\.com', address):
            raise falcon.HTTPBadGateway(title='Postmark did not return a usable inbound address')
        path = parsed.path + '/api/customer-replies/' + row[0]
        endpoint = urlunsplit((parsed.scheme, parsed.netloc, path, '', ''))
        credential = password(cid, row[0])
        authenticated = urlunsplit((parsed.scheme, quote(row[0], safe='') + ':' + credential + '@' + parsed.netloc, path, '', ''))
        existing = server.get('InboundHookUrl') or ''
        if existing and existing != authenticated:
            raise falcon.HTTPConflict(title='Postmark already has another inbound integration',
                description='Existing inbound routing was preserved. Review it before enabling reply tracking here.')
        if not existing:
            postmark_api(token, 'PUT', {'InboundHookUrl': authenticated})
        verified = postmark_api(token)
        if verified.get('InboundHookUrl') != authenticated:
            raise falcon.HTTPBadGateway(title='Postmark inbound setup was not confirmed')
        data = {'inbound_address': address, 'server_id': server.get('ID'), 'configured_at': stamp(), 'endpoint': endpoint}
        db.execute('''insert into automation_reply_settings(cid,connection_id,data) values(%s,%s,%s)
            on conflict(cid) do update set connection_id=excluded.connection_id,data=excluded.data''', cid, row[0], data)
        user_log(req, 'reply', 'enabled reply tracking through the saved Postmark connection.')
        req.context['result'] = {'configured': True, 'forwarding': {}}
        resp.set_header('Cache-Control', 'no-store')


def tracking_required(automation, email):
    published = automation.get('published') or {}
    return bool(email.get('track_replies') or published.get('stop_on_reply') or any(
        item.get('type') in REPLY_TYPES and (not item.get('automation_email_id') or item['automation_email_id'] == email['id'])
        for node in published.get('nodes', []) for item in (node.get('condition') or {}).get('items', [])))


def route_reply(db, cid, automation, email, enrolment, node, run_id, replyto, fromaddr):
    if not tracking_required(automation, email):
        return replyto
    config = setting(db, cid)
    if not config:
        raise falcon.HTTPBadRequest(title='Reply tracking is not connected', description='Enable reply tracking in Settings → Connections before sending this email.')
    row = connections.current(db, cid, 'postmark')
    if not row or row[0] != config['connection_id'] or not row[3]:
        raise falcon.HTTPBadRequest(title='The reply forwarding connection is unavailable')
    destination = parseaddr(replyto or fromaddr)[1].lower()
    sender = parseaddr(fromaddr)[1].lower()
    if not destination or not sender or any(ch in destination + sender for ch in '\r\n') or destination.endswith('@inbound.postmarkapp.com'):
        raise falcon.HTTPBadRequest(title='Choose a normal mailbox for the original Reply-To address')
    data = {'contact_email': enrolment['contact_email'].lower(), 'forward_to': destination,
        'fromaddr': fromaddr, 'sender': sender, 'reply_tags': (email.get('reply_tags') or []) if email.get('track_replies') else [], 'created': stamp(),
        'node_id': node['id'], 'step_run_id': run_id, 'inbound_address': config['inbound_address'], 'email_name': email.get('name') or 'Automation email'}
    ident = secrets.token_hex(12)
    db.execute('''insert into automation_reply_routes(id,cid,connection_id,automation_id,email_id,enrolment_id,contact_id,step_run_id,data)
        values(%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict(cid,step_run_id) do nothing''',
        ident, cid, config['connection_id'], automation['id'], email['id'], enrolment['id'], enrolment['contact_id'], run_id, data)
    ident = db.single('select id from automation_reply_routes where cid=%s and step_run_id=%s', cid, run_id)
    local, domain = config['inbound_address'].split('@')
    return local + '+' + ident + '@' + domain


def has_reply(db, cid, automation_id, enrolment, email_id=None):
    return bool(db.single('''select 1 from automation_replies p join automation_reply_routes r on r.cid=p.cid and r.id=p.route_id
        where r.cid=%s and r.automation_id=%s and r.enrolment_id=%s and r.contact_id=%s
        and p.data->>'qualifying'='true' and (%s::text is null or r.email_id=%s) limit 1''',
        cid, automation_id, enrolment['id'], enrolment['contact_id'], email_id or None, email_id or None))


def stop_match(db, cid, automation_id, previous, published):
    if not previous or not (published or {}).get('stop_on_reply'):
        return None
    sources = list(dict.fromkeys([automation_id] + published.get('reply_stop_sources', [])))
    row = db.row('''select p.id,r.email_id,r.data->>'email_name' from automation_replies p
        join automation_reply_routes r on r.cid=p.cid and r.id=p.route_id
        where r.cid=%s and r.contact_id=%s and r.automation_id=any(%s) and p.data->>'qualifying'='true'
        and p.received_at >= %s::timestamptz and (r.automation_id<>%s or r.enrolment_id=%s)
        order by p.received_at,p.id limit 1''', cid, previous['contact_id'], sources,
        previous.get('created') or stamp(), automation_id, previous['id'])
    return {'rule_type': 'replied', 'reply_id': row[0], 'automation_email_id': row[1], 'email_name': row[2]} if row else None


def apply_reply(db, cid, ident, route, incoming):
    from . import automations as a, automation_exit_rules as exits
    from .shared import contacts
    with db.transaction():
        status = db.single('select data->>\'actions_status\' from automation_replies where cid=%s and id=%s for update', cid, ident)
        if status == 'processed':
            return
        # Record the event once; duplicate callbacks cannot duplicate activity.
        if incoming['qualifying']:
            db.execute('''insert into automation_email_events(id,cid,contact_id,contact_email,automation_id,automation_email_id,
                enrolment_id,send_node_id,send_step_run_id,event_type,ts,data)
                values(%s,%s,%s,%s,%s,%s,%s,%s,%s,'reply',now(),%s) on conflict(id) do nothing''',
                ident, cid, route['contact_id'], route['data']['contact_email'], route['automation_id'], route['email_id'],
                route['enrolment_id'], route['data']['node_id'], route['step_run_id'],
                {'reply_id': ident, 'email_name': route['data'].get('email_name')})
        db.execute("update automation_replies set data=data||%s where cid=%s and id=%s", {'actions_status': 'recorded'}, cid, ident)
    if not incoming['qualifying']:
        db.execute("update automation_replies set data=data||%s where cid=%s and id=%s", {'actions_status': 'processed'}, cid, ident)
        return
    # Automation lock order matches normal execution. Do not hold a reply-row
    # lock while acquiring automation locks; inbound callbacks may race sends.
    aids = [row[0] for row in db.execute("select id from automations where cid=%s and data->'published'->>'stop_on_reply'='true' order by id", cid).fetchall()]
    for aid in aids:
        with a._locked_automation(db, cid, aid) as automation:
            enrolments = list(db.execute("select id from automation_enrolments where cid=%s and automation_id=%s and contact_id=%s and data->>'status'=any(%s) order by id", cid, aid, route['contact_id'], list(a.ACTIVE_ENROLMENT_STATUSES)))
            for (eid,) in enrolments:
                exits.apply(db, cid, automation, eid, 'reply', reply_id=ident)
    # Tag additions are state based, so replaying a partially processed callback
    # cannot fire another tag-added transition for a tag already present.
    with db.transaction():
        contacts.lock_exit_rule_changes(db, cid)
        row = db.row(f'select email from contacts."contacts_{cid}" where contact_id=%s for update', route['contact_id'])
        if row and row[0].lower() == route['data']['contact_email']:
            counts = {}
            for tag in sorted(set(route['data'].get('reply_tags') or [])):
                db.execute('insert into alltags(cid,tag,added,count) values(%s,%s,now(),0) on conflict(cid,tag) do nothing', cid, tag)
                contacts.add_tag(db, cid, row[0], route['contact_id'], tag, None, {}, counts, [],
                    {'type': 'api'}, 'reply:' + ident, 0, automation_trigger_strict=True)
            for tag, count in counts.items():
                db.execute('update alltags set count=count+%s where cid=%s and tag=%s', count, cid, tag)
        db.execute('update automation_replies set data=data||%s where cid=%s and id=%s', {'actions_status': 'processed'}, cid, ident)


def forward_reply(db, cid, ident, route, incoming):
    with db.transaction():
        row = db.row('select data from automation_replies where cid=%s and id=%s for update', cid, ident)
        status = row[0].get('forward_status')
        if status in ('accepted', 'uncertain', 'sending'):
            return status
        db.execute('update automation_replies set data=data||%s where cid=%s and id=%s', {'forward_status': 'sending', 'forward_started_at': stamp()}, cid, ident)
    try:
        row = connections.current(db, cid, 'postmark')
        if not row or row[0] != route['connection_id'] or not row[3]:
            raise transport.TransportError('forward_connection_unavailable', retryable=True)
        secret = connections.unseal(cid, row[0], 'postmark', row[2], row[3])
        msg = EmailMessage(policy=SMTP)
        msg['From'] = route['data']['fromaddr']
        msg['To'] = route['data']['forward_to']
        msg['Reply-To'] = incoming['from']
        msg['Subject'] = 'Re: ' + incoming['subject'][:800]
        msg['Message-ID'] = '<edcom-reply-' + ident + '@' + route['data']['sender'].split('@')[-1] + '>'
        msg['Auto-Submitted'] = 'auto-generated'
        msg['X-EDCOM-Reply-Forward'] = ident
        msg['X-PM-Message-Stream'] = row[2]['stream_id']
        msg.set_content('Reply from: ' + incoming['from'] + '\nOriginal email: ' + route['data'].get('email_name', '') + '\n\n' + incoming['text'])
        for attachment in incoming.get('attachments', []):
            content = base64.b64decode(attachment['Content'], validate=True)
            msg.add_attachment(content, maintype='application', subtype='octet-stream', filename=attachment['Name'])
        transport.postmark_submit(row[2], secret, msg.as_bytes(), route['data']['sender'], route['data']['forward_to'])
        patch = {'forward_status': 'accepted', 'forwarded_at': stamp(), 'forward_error': None}
    except transport.TransportError as error:
        patch = {'forward_status': 'uncertain' if error.uncertain else 'failed', 'forward_error': error.code}
    except Exception:
        patch = {'forward_status': 'failed', 'forward_error': 'forward_preparation_failed'}
    db.execute('update automation_replies set data=data||%s where cid=%s and id=%s', patch, cid, ident)
    return patch['forward_status']


def parse_incoming(doc, route):
    if not isinstance(doc, dict) or not isinstance(doc.get('Headers', []), list) or len(doc.get('Headers', [])) > 200:
        raise falcon.HTTPBadRequest(title='Invalid inbound message')
    headers = {}
    for header in doc.get('Headers', []):
        if not isinstance(header, dict) or not isinstance(header.get('Name'), str) or not isinstance(header.get('Value'), str):
            raise falcon.HTTPBadRequest(title='Invalid inbound headers')
        name = header['Name'].lower()
        headers[name] = headers.get(name, '') + header['Value']
    sender = parseaddr(str(doc.get('From') or ''))[1].lower()
    if not sender or '@' not in sender or any(c in sender for c in '\r\n'):
        raise falcon.HTTPBadRequest(title='Invalid reply sender')
    message_id = doc.get('MessageID')
    if not isinstance(message_id, str) or not 1 <= len(message_id) <= 512 or any(ord(c) < 32 for c in message_id):
        raise falcon.HTTPBadRequest(title='Invalid reply message identifier')
    automated = (headers.get('auto-submitted', 'no').strip().lower() != 'no' or
        any(name in headers for name in ('x-autoreply', 'x-autorespond', 'x-edcom-reply-forward')) or
        headers.get('precedence', '').strip().lower() in ('bulk', 'junk', 'list') or
        'delivery-status' in headers.get('content-type', '').lower() or
        sender.split('@')[0] in ('mailer-daemon', 'postmaster'))
    attachments = doc.get('Attachments') or []
    if not isinstance(attachments, list) or len(attachments) > 50:
        raise falcon.HTTPBadRequest(title='Too many reply attachments')
    for attachment in attachments:
        if (not isinstance(attachment, dict) or not isinstance(attachment.get('Content'), str) or
            not isinstance(attachment.get('Name'), str) or len(attachment['Name']) > 255 or
            any(ord(c) < 32 for c in attachment['Name'])):
            raise falcon.HTTPBadRequest(title='Invalid reply attachment')
        try:
            base64.b64decode(attachment['Content'], validate=True)
        except ValueError:
            raise falcon.HTTPBadRequest(title='Invalid reply attachment') from None
    text = doc.get('TextBody') or doc.get('StrippedTextReply') or ''
    if not isinstance(text, str):
        raise falcon.HTTPBadRequest(title='Invalid reply body')
    # HTML-only messages remain readable as a safe attached HTML document;
    # this content is never rendered inside the EDCOM application.
    html = doc.get('HtmlBody') or ''
    if not text and isinstance(html, str) and html:
        attachments = attachments + [{'Name': 'original-reply.html', 'Content': base64.b64encode(html.encode()).decode()}]
        text = 'This reply contains HTML only. Its original body is attached.'
    subject = doc.get('Subject') or 'Reply'
    if not isinstance(subject, str) or any(ord(c) < 32 for c in subject):
        raise falcon.HTTPBadRequest(title='Invalid reply subject')
    return {'message_id': message_id, 'from': sender, 'subject': subject, 'text': text, 'attachments': attachments,
        'qualifying': not automated and sender == route['data']['contact_email'], 'automated': automated}


class Inbound:
    def on_post(self, req, resp, connection_id):
        from . import automations as a
        with open_db() as db:
            cid = db.single("select owner_cid from customer_connections where id=%s and provider='postmark'", connection_id)
            try:
                auth = req.get_header('Authorization') or ''
                if not cid or not auth.startswith('Basic ') or len(auth) > 1024:
                    raise ValueError()
                user, secret = base64.b64decode(auth[6:], validate=True).decode('ascii').split(':', 1)
                if not hmac.compare_digest(user, connection_id) or not hmac.compare_digest(secret, password(cid, connection_id)):
                    raise ValueError()
            except (ValueError, UnicodeError, connections.SecretUnavailable):
                raise falcon.HTTPUnauthorized(title='Inbound authentication failed') from None
            doc = req.context.get('doc') or {}
            recipient = str(doc.get('OriginalRecipient') or '').lower()
            match = re.fullmatch(r'([a-z0-9_-]{1,38})\+([a-z0-9_-]{24})@inbound\.postmarkapp\.com', recipient)
            if not match:
                req.context['result'] = {'accepted': True}
                return
            raw = db.row('''select id,connection_id,automation_id,email_id,enrolment_id,contact_id,step_run_id,data
                from automation_reply_routes where cid=%s and connection_id=%s and id=%s''', cid, connection_id, match[2])
            if not raw:
                req.context['result'] = {'accepted': True}
                return
            route = dict(zip(('id','connection_id','automation_id','email_id','enrolment_id','contact_id','step_run_id','data'), raw))
            if route['data'].get('inbound_address', '').lower() != match[1] + '@inbound.postmarkapp.com':
                req.context['result'] = {'accepted': True}
                return
            incoming = parse_incoming(doc, route)
            current_email = db.single(f'select email from contacts."contacts_{cid}" where contact_id=%s', route['contact_id'])
            if not current_email or current_email.lower() != route['data']['contact_email']:
                incoming['qualifying'] = False

            ident = hashlib.sha256((cid + ':' + route['id'] + ':' + incoming['message_id']).encode()).hexdigest()
            incoming.update(actions_status='pending', forward_status='pending')
            db.execute('''insert into automation_replies(id,cid,route_id,message_id,data) values(%s,%s,%s,%s,%s)
                on conflict(id) do nothing''', ident, cid, route['id'], incoming['message_id'], incoming)
            # A replay must use the original immutable message, not altered body
            # or qualification fields supplied in a duplicate callback.
            incoming = db.single('select data from automation_replies where cid=%s and id=%s', cid, ident)
            apply_reply(db, cid, ident, route, incoming)
            status = forward_reply(db, cid, ident, route, incoming)
            if status == 'failed':
                raise falcon.HTTPServiceUnavailable(title='Reply saved; mailbox forwarding will retry')
            req.context['result'] = {'accepted': True}
            resp.set_header('Cache-Control', 'no-store')
