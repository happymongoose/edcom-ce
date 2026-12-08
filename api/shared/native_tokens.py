"""Versioned native recipient tokens. Legacy tokens remain a compatibility path.

Keys are private server state, never fields in public sink responses. They have no
short expiry and are independent of API password rotation. Preserve them in backups.
"""
import hashlib
import hmac
import re
import secrets


def signing_key(db,sink_id):
    if not db.single("select to_regclass('native_unsubscribe_keys')"):
        raise RuntimeError('Native token migration required')
    db.execute("""insert into native_unsubscribe_keys(sink_id,signing_key) values(%s,%s)
        on conflict do nothing""",sink_id,secrets.token_hex(32))
    return db.single('select signing_key from native_unsubscribe_keys where sink_id=%s',sink_id)


def verified_uid(db,send_id,token):
    if not token.startswith('v1.'):
        from .send import unencrypt
        email=unencrypt(token)
        if not email:return None
        forbidden=db.single("""select true from delivery_admissions
            where send_id=%s and email=%s and token_version=1 and not legacy_link_allowed limit 1""",send_id,email.lower())
        return None if forbidden else token
    parts=token.split('.')
    if len(parts)!=4 or not re.fullmatch(r'[A-Za-z0-9_-]{1,256}',parts[1]) or not re.fullmatch(r'[A-Za-z0-9_-]{1,1024}',parts[2]) or not re.fullmatch(r'[a-f0-9]{64}',parts[3]):
        return None
    if not db.single("select to_regclass('native_unsubscribe_keys')"):return None
    key=db.single('select signing_key from native_unsubscribe_keys where sink_id=%s',parts[1])
    if not key:return None
    if send_id!='test':
        from ..delivery_admission import owner
        # A customer-scoped reader can verify its parent's sending sink without
        # retrieving the sink configuration or weakening the ownership check.
        sink_cid=db.single('select cid from sinks where id=%s',parts[1]);cid=owner(db,send_id)
        parent=db.single('select cid from companies where id=%s',cid) if cid else None
        if not sink_cid or not cid or sink_cid not in (cid,parent):return None
    message=(send_id+':'+parts[1]+':'+parts[2]).encode()
    expected=hmac.new(bytes.fromhex(key),message,hashlib.sha256).hexdigest()
    return parts[2] if hmac.compare_digest(expected,parts[3]) else None
