"""Message-scoped inbound replies. Human correspondence stays in the mailbox."""
import re
import secrets
from datetime import datetime
from email.utils import parseaddr

import falcon

REPLY_TYPES = ('replied_email', 'not_replied_email')


def stamp():
    return datetime.utcnow().isoformat() + 'Z'


def setting(db, cid):
    row = db.row('select connection_id,data from automation_reply_settings where cid=%s', cid)
    return dict(row[1], connection_id=row[0]) if row and row[1].get('mode') == 'central_imap' and row[1].get('enabled') else None


def tracking_required(automation, email):
    published = automation.get('published') or {}
    return bool(email.get('track_replies') or published.get('stop_on_reply') or any(
        item.get('type') in REPLY_TYPES and (not item.get('automation_email_id') or item['automation_email_id'] == email['id'])
        for node in published.get('nodes', []) for item in (node.get('condition') or {}).get('items', [])))


def route_reply(db, cid, automation, email, enrolment, node, run_id, replyto, fromaddr):
    required = tracking_required(automation, email)
    # Postmark messages keep their ordinary Reply-To and do not participate.
    if node.get('delivery_service') == 'postmark':
        return replyto
    config = setting(db, cid)
    if not required and not config:
        return replyto
    from .reply_mailbox import configuration, available
    mailbox = configuration()
    if not config or not mailbox or not available(db, mailbox) or config.get('mailbox_id') != mailbox['id']:
        raise falcon.HTTPBadRequest(title='Reply tracking is not connected', description='Connect the reply inbox in Settings → Connections before sending this Velocity email.')
    destination = parseaddr(replyto or fromaddr)[1].lower()
    sender = parseaddr(fromaddr)[1].lower()
    central_local, central_domain = mailbox['reply_address'].split('@')
    if (not destination or not sender or any(ch in destination + sender for ch in '\r\n') or
        (destination.split('@')[-1] == central_domain and destination.split('@')[0].split('+')[0] == central_local)):
        raise falcon.HTTPBadRequest(title='Choose a normal mailbox for the original Reply-To address')
    data = {'message_kind': automation.get('reply_message_kind', 'automation'), 'contact_email': enrolment['contact_email'].lower(), 'forward_to': destination,
        'fromaddr': fromaddr, 'sender': sender, 'reply_tags': (email.get('reply_tags') or []) if email.get('track_replies') else [], 'created': stamp(),
        'node_id': node['id'], 'step_run_id': run_id, 'reply_address': mailbox['reply_address'], 'mailbox_id': mailbox['id'], 'email_name': email.get('name') or 'Automation email'}
    ident = secrets.token_hex(12)
    db.execute('''insert into automation_reply_routes(id,cid,connection_id,automation_id,email_id,enrolment_id,contact_id,step_run_id,data)
        values(%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict(cid,step_run_id) do nothing''',
        ident, cid, config['connection_id'], automation['id'], email['id'], enrolment['id'], enrolment['contact_id'], run_id, data)
    ident = db.single('select id from automation_reply_routes where cid=%s and step_run_id=%s', cid, run_id)
    local, domain = mailbox['reply_address'].split('@')
    return local + '+edcom-' + ident + '@' + domain


def broadcast_reply(db, cid, campaign_id, send_id, row, replyto, fromaddr):
    """Per-recipient native batch field; templates and other providers are untouched."""
    from .shared.send import varre, get_defval
    def resolve(value):
        def substitute(match):
            key, fallback = get_defval(match.group(1))
            return str(row.get(key) or fallback)
        return varre.sub(substitute, value)
    address = row['Email'].strip().lower()
    contact_id = db.single(f'select contact_id from contacts."contacts_{cid}" where lower(email)=%s', address)
    if contact_id is None:
        raise falcon.HTTPBadRequest(title='Reply tracking recipient is missing', description='Refresh this campaign audience before sending.')
    campaign = db.single('select data from campaigns where cid=%s and id=%s', cid, campaign_id) or {}
    return route_reply(db, cid, {'id': 'broadcast:' + campaign_id, 'reply_message_kind': 'broadcast'},
        {'id': campaign_id, 'name': campaign.get('name') or 'Broadcast'},
        {'id': 'broadcast:' + campaign_id, 'contact_id': contact_id, 'contact_email': address},
        {'id': 'broadcast'}, 'broadcast:' + campaign_id + ':' + send_id + ':' + str(contact_id),
        resolve(replyto) or parseaddr(resolve(fromaddr))[1], resolve(fromaddr))


def has_reply(db, cid, automation_id, enrolment, email_id=None):
    return bool(db.single('''select 1 from automation_replies p join automation_reply_routes r on r.cid=p.cid and r.id=p.route_id
        where r.cid=%s and r.automation_id=%s and r.enrolment_id=%s and r.contact_id=%s
        and p.data->>'qualifying'='true' and (%s::text is null or r.email_id=%s) limit 1''',
        cid, automation_id, enrolment['id'], enrolment['contact_id'], email_id or None, email_id or None))


def stop_match(db, cid, automation_id, previous, published):
    if not previous or previous.get('reply_path') or not (published or {}).get('stop_on_reply'):
        return None
    sources = list(dict.fromkeys([automation_id] + published.get('reply_stop_sources', [])))
    row = db.row('''select p.id,r.email_id,r.data->>'email_name' from automation_replies p
        join automation_reply_routes r on r.cid=p.cid and r.id=p.route_id
        where r.cid=%s and r.contact_id=%s and r.automation_id=any(%s) and p.data->>'qualifying'='true'
        and p.received_at >= %s::timestamptz and (r.automation_id<>%s or r.enrolment_id=%s)
        order by p.received_at,p.id limit 1''', cid, previous['contact_id'], sources,
        previous.get('created') or stamp(), automation_id, previous['id'])
    return {'rule_type': 'replied', 'reply_id': row[0], 'automation_email_id': row[1], 'email_name': row[2],
        **({'reply_node_id': published['reply_node_id']} if published.get('reply_node_id') else {})} if row else None


def apply_opt_out(db, cid, ident, route, incoming):
    from .shared import contacts
    from .delivery_admission import recipient_lock
    from .events import persist_marketing_unsubscribe
    with db.transaction():
        recipient_lock(db, cid, route['data']['contact_email'])
        contacts.lock_exit_rule_changes(db, cid)
        row = db.row(f'select email from contacts."contacts_{cid}" where contact_id=%s for update', route['contact_id'])
        state = db.single("select data->>'actions_status' from automation_replies where cid=%s and id=%s for update", cid, ident)
        if state == 'processed': return
        matched = bool(row and row[0].lower() == route['data']['contact_email'] and not incoming['automated'])
        if matched:
            persist_marketing_unsubscribe(db, cid, row[0], 'reply:' + ident)
            if route['data'].get('message_kind') != 'broadcast': db.execute("""insert into automation_email_events(id,cid,contact_id,contact_email,automation_id,automation_email_id,
                enrolment_id,send_node_id,send_step_run_id,event_type,ts,data)
                values(%s,%s,%s,%s,%s,%s,%s,%s,%s,'reply',now(),%s) on conflict(id) do nothing""",
                ident, cid, route['contact_id'], row[0], route['automation_id'], route['email_id'], route['enrolment_id'],
                route['data']['node_id'], route['step_run_id'], {'reply_id': ident, 'email_name': route['data'].get('email_name'),
                    'reason': 'Unsubscribed: requested by reply', 'opt_out_request': incoming['opt_out_request']})
        db.execute('update automation_replies set data=data||%s where cid=%s and id=%s',
            {'actions_status': 'processed', 'opt_out_status': 'unsubscribed' if matched else 'identity_changed', 'opt_out_checked_at': stamp(),
             'forward_status': 'handled_opt_out' if matched else 'uncertain'}, cid, ident)


def apply_reply(db, cid, ident, route, incoming):
    if incoming.get('opt_out_request'):
        return apply_opt_out(db, cid, ident, route, incoming)
    from . import automations as a, automation_exit_rules as exits
    from .shared import contacts
    with db.transaction():
        status = db.single('select data->>\'actions_status\' from automation_replies where cid=%s and id=%s for update', cid, ident)
        if status == 'processed':
            return
        # Record the event once; duplicate callbacks cannot duplicate activity.
        if incoming['qualifying'] and route['data'].get('message_kind') != 'broadcast':
            db.execute('''insert into automation_email_events(id,cid,contact_id,contact_email,automation_id,automation_email_id,
                enrolment_id,send_node_id,send_step_run_id,event_type,ts,data)
                values(%s,%s,%s,%s,%s,%s,%s,%s,%s,'reply',now(),%s) on conflict(id) do nothing''',
                ident, cid, route['contact_id'], route['data']['contact_email'], route['automation_id'], route['email_id'],
                route['enrolment_id'], route['data']['node_id'], route['step_run_id'],
                {'reply_id': ident, 'email_name': route['data'].get('email_name')})
        db.execute("update automation_replies set data=data||%s where cid=%s and id=%s", {'actions_status': 'recorded'}, cid, ident)
    if not incoming['qualifying'] or route['data'].get('message_kind') == 'broadcast':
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
        any(kind in headers.get('content-type', '').lower() for kind in ('delivery-status', 'disposition-notification')) or
        sender.split('@')[0] in ('mailer-daemon', 'postmaster'))
    subject = doc.get('Subject') or 'Reply'
    if not isinstance(subject, str) or any(ord(c) < 32 for c in subject):
        raise falcon.HTTPBadRequest(title='Invalid reply subject')
    return {'message_id': message_id, 'from': sender, 'subject': subject,
        'qualifying': not automated and sender == route['data']['contact_email'], 'automated': automated}
