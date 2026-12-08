"""Marketing holds for permanent recipient-server policy refusals, not opt-outs."""
import re
from contextlib import nullcontext
import falcon

POLICY = re.compile(r'\b(block(?:ed|list|listed)?|blacklist(?:ed)?|spam|policy|not authori[sz]ed|access denied|prohibited|spf|dkim|dmarc)\b', re.I)


def permanent_policy_refusal(message):
    message = message or ''
    code = re.match(r'^\s*([45]\d\d)\b', message)
    if code:
        permanent = int(code[1]) >= 500
    else:
        # Older native callbacks omitted the three-digit SMTP code.
        permanent = bool(re.match(r'^\s*5\.7\.\d+\b', message) or
                         re.match(r'^\s*permanent failure\b', message, re.I))
    return permanent and bool(POLICY.search(message) or re.search(r'\b5\.7\.\d+\b', message))


def blocked(db, cid, email):
    return bool(db.single('select true from delivery_policy_blocks where cid=%s and email=%s',
                          cid, email.strip().lower()))


def require_clear(db, cid, email):
    if blocked(db, cid, email):
        raise falcon.HTTPBadRequest(title='Delivery blocked by receiving server',
            description='Marketing delivery is held for review after a permanent receiving-server policy rejection. Consent is unchanged.')


def marketing_send(db, send_id):
    # Match dispatch ownership precedence, including cross-table ID collisions.
    node = db.row('select node_type from automation_step_runs where id=%s', send_id)
    if node is not None:
        return node[0] == 'send_email'
    return bool(db.single('select true from campaigns where id=%s', send_id) or
                db.single('select true from messages where id=%s', send_id))


def record(db, sink, send_id, cid, email, message):
    if not permanent_policy_refusal(message) or not marketing_send(db, send_id):
        return False
    email = (email or '').strip().lower()
    if not email or not cid:
        raise ValueError('Missing policy rejection identity')
    parent = db.single('select cid from companies where id=%s', cid)
    if sink['cid'] not in (cid, parent):
        raise ValueError('Policy rejection owner mismatch')
    # A callback must name a real handoff to this exact recipient. Notifications
    # and transactional identities never create marketing holds.
    if not db.single('''select true from delivery_admissions where sink_id=%s
        and cid=%s and send_id=%s and email=%s and status in ('admitted','rejected','unknown')''',
        sink['id'], cid, send_id, email):
        raise ValueError('Policy rejection has no matching delivery admission')
    from .delivery_admission import recipient_lock
    with db.transaction() if db.conn.autocommit else nullcontext():
        recipient_lock(db, cid, email)
        from .shared.contacts import lock_exit_rule_changes
        lock_exit_rule_changes(db, cid)
        db.execute('''insert into delivery_policy_blocks(cid,email,reason,sink_id,send_id)
            values(%s,%s,'recipient_server_policy',%s,%s) on conflict(cid,email) do nothing''',
            cid, email, sink['id'], send_id)
    return True
