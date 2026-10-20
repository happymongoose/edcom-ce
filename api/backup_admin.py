"""Platform-admin facade for the private host backup broker. No provider secrets."""
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import socket
import struct
import time
from urllib.parse import urlsplit

import bcrypt
import falcon

SOCKET = '/backup-control/control.sock'
KEY = Path('/backup-control/client.key')
MAX_BYTES = 2 * 1024 * 1024


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def receive(stream, length):
    result = b''
    while len(result) < length:
        block = stream.recv(length - len(result))
        if not block:
            raise OSError('Incomplete backup service response')
        result += block
    return result


def bridge(action, payload, actor):
    packet = {'version': 1, 'action': action, 'payload': payload, 'actor': actor,
              'timestamp': int(time.time()), 'nonce': secrets.token_hex(24)}
    try:
        key = KEY.read_bytes()
        envelope = {'packet': packet, 'signature': hmac.new(key, canonical(packet), hashlib.sha256).hexdigest()}
        raw = canonical(envelope)
        if len(raw) > 128 * 1024:
            raise ValueError('Request too large')
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
            stream.settimeout(75)
            stream.connect(SOCKET)
            stream.sendall(struct.pack('!I', len(raw)) + raw)
            length = struct.unpack('!I', receive(stream, 4))[0]
            if not 0 < length <= MAX_BYTES:
                raise OSError('Invalid backup service response')
            result = json.loads(receive(stream, length))
    except (OSError, ValueError):
        raise falcon.HTTPServiceUnavailable(title='Backup service unavailable',
            description='The host backup service is not connected. Existing email processing is unaffected.')
    if result.get('ok') is not True:
        raise falcon.HTTPConflict(title='Backup action refused',
            description=result.get('message', 'Check the backup service status and try again.'))
    return result['result']


def admin(req):
    if req.context.get('admin') is not True or req.context.get('impersonating') or req.context.get('api'):
        raise falcon.HTTPForbidden()
    req.context['db'].set_cid(None)
    user = req.context['db'].users.get(req.context['uid'])
    if not user or user.get('admin') is not True or user.get('disabled') or user.get('banned'):
        raise falcon.HTTPForbidden()
    # Authentication uses explicit X-Auth headers, not ambient browser cookies.
    return {'uid': str(req.context['uid']), 'session': hashlib.sha256(
        (str(req.context['uid']) + ':' + (req.get_header('X-Auth-Cookie') or '')).encode()).hexdigest()}


def mutation(req):
    actor = admin(req)
    if req.get_header('X-Backup-Action') != '1' or not (req.content_type or '').startswith('application/json'):
        raise falcon.HTTPForbidden()
    origin = req.get_header('Origin')
    if origin:
        from .shared.utils import get_webroot
        configured = urlsplit(get_webroot().strip())
        if origin != configured.scheme + '://' + configured.netloc:
            raise falcon.HTTPForbidden()
    return actor


class BackupOverview:
    def on_get(self, req, resp):
        actor = admin(req)
        resp.set_header('Cache-Control', 'no-store')
        req.context['result'] = bridge('overview', {}, actor)


class BackupAction:
    def on_post(self, req, resp, action):
        actor = mutation(req)
        doc = req.context.get('doc')
        if not isinstance(doc, dict):
            raise falcon.HTTPBadRequest(title='A JSON object is required')
        resp.set_header('Cache-Control', 'no-store')
        if action == 'reauth':
            if set(doc) != {'password'} or not isinstance(doc['password'], str) or len(doc['password']) > 256:
                raise falcon.HTTPBadRequest(title='Enter your current admin password')
            ticket = bridge('reauth-attempt', {}, actor)['ticket']
            # Admin cookies are scoped to the platform company; the login user
            # can belong to its child company. Resolve the already authenticated
            # UID without that company filter, as the password endpoint does.
            req.context['db'].set_cid(None)
            user = req.context['db'].users.get(req.context['uid'])
            try:
                valid = bool(user and user.get('admin') is True and not user.get('disabled') and not user.get('banned')
                             and bcrypt.checkpw(doc['password'].encode(), user.get('hash', '').encode()))
            except ValueError:
                valid = False
            req.context['result'] = bridge('reauth-result', {'ticket': ticket, 'valid': valid}, actor)
        else:
            req.context['result'] = bridge(action, doc, actor)


class BackupOAuthCallback:
    def on_get(self, req, resp):
        # Public callback cannot activate credentials; the original authenticated
        # admin session must inspect and confirm the pending connection afterwards.
        payload = {name: req.get_param(name) or '' for name in ('state', 'code', 'hostname', 'error')}
        resp.set_header('Cache-Control', 'no-store')
        resp.set_header('Referrer-Policy', 'no-referrer')
        bridge('oauth-callback', payload, {'uid': 'callback', 'session': 'callback'})
        raise falcon.HTTPSeeOther('/backups?connection=returned')
