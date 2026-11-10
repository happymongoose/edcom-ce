"""Customer-owned settings and explicit authentication checks; no message sends."""
import json
import os
import re
import stat
from urllib.parse import urlsplit
import ipaddress

import falcon
import shortuuid
from cryptography.fernet import Fernet, InvalidToken
from .shared.crud import check_noadmin

PROVIDERS = ('postmark', 'ntfy')
ACTION_HEADER = 'X-Customer-Connection-Action'
DEFAULTS = {
    'postmark': {'smtp_host':'smtp.postmarkapp.com', 'smtp_port':587, 'tls':'starttls', 'username':'', 'stream_id':'outbound'},
    'ntfy': {'server_url':'https://ntfy.sh', 'auth_mode':'token', 'username':'', 'default_topic':''},
}

class SecretUnavailable(ValueError):
    pass


def cipher():
    fd = None
    try:
        fd = os.open(os.environ.get('CUSTOMER_CONNECTIONS_KEY_FILE', '/config/customer-connections.key'), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 128 or info.st_mode & 0o077:
            raise SecretUnavailable()
        return Fernet(os.read(fd, 128).strip())
    except (OSError, ValueError):
        raise SecretUnavailable() from None
    finally:
        if fd is not None:
            os.close(fd)


def context(provider, config):
    fields = ('smtp_host','smtp_port','tls','username','stream_id') if provider == 'postmark' else ('server_url','auth_mode','username')
    return {field:config[field] for field in fields}


def seal(owner, ident, provider, config, secret):
    payload = {'owner':owner, 'id':ident, 'provider':provider, 'context':context(provider,config), 'secret':secret}
    return cipher().encrypt(json.dumps(payload, separators=(',',':')).encode()).decode('ascii')


def unseal(owner, ident, provider, config, encrypted):
    try:
        value = json.loads(cipher().decrypt(encrypted.encode('ascii')))
        expected = {'owner':owner, 'id':ident, 'provider':provider, 'context':context(provider,config)}
        if any(value.get(k) != v for k,v in expected.items()) or not isinstance(value.get('secret'), str):
            raise SecretUnavailable()
        return value['secret']
    except (InvalidToken, ValueError, TypeError, KeyError, AttributeError, UnicodeError):
        raise SecretUnavailable() from None


def invalid(message='Check the connection settings.'):
    raise falcon.HTTPBadRequest(title='Invalid connection settings', description=message)


def text(doc, name, maximum=256, default=''):
    value = doc.get(name, default)
    if not isinstance(value,str) or len(value)>maximum or any(ord(c)<32 or ord(c)==127 for c in value):
        invalid('A connection field contains an invalid value.')
    return value


def validate(provider, doc):
    if not isinstance(doc,dict) or type(doc.get('revision')) is not int or doc['revision']<0:
        invalid('Reload the settings before saving.')
    allowed = set(DEFAULTS[provider]) | {'revision','password'} | ({'token'} if provider=='ntfy' else set())
    if set(doc)-allowed:
        invalid('Unexpected connection fields.')
    config = dict(DEFAULTS[provider])
    for key in config:
        if key in doc:
            config[key] = doc[key]
    if provider=='postmark':
        if config['smtp_host']!='smtp.postmarkapp.com' or type(config['smtp_port']) is not int or config['smtp_port']!=587 or config['tls']!='starttls':
            invalid('Postmark requires smtp.postmarkapp.com on port 587 with STARTTLS.')
        config['username']=text(config,'username').strip()
        config['stream_id']=text(config,'stream_id',100).strip()
        if not config['username'] or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,99}',config['stream_id']):
            invalid('Enter your SMTP username and a valid message stream ID.')
        secret=text(doc,'password',4096) if 'password' in doc else None
    else:
        raw=text(config,'server_url',1024).strip()
        try:
            u=urlsplit(raw)
            host=u.hostname
            if u.scheme!='https' or not host or u.username is not None or u.password is not None or u.query or u.fragment or u.path not in ('','/') or u.port not in (None,443):
                raise ValueError()
            # Destination validation is repeated and DNS-pinned by the stage 2
            # transport. Saving credentials never resolves or connects to a host.
            host=host.encode('idna').decode('ascii').lower()
            if len(host)>253 or host.endswith('.') or not re.fullmatch(r'[a-z0-9.-]+',host) or '.' not in host or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',label) for label in host.split('.')):
                raise ValueError()
            try:
                address=ipaddress.ip_address(host)
            except ValueError:
                address=None
            if address is not None or host.endswith(('.localhost','.local','.internal','.test','.invalid')):
                raise ValueError()
            config['server_url']='https://'+host
        except (ValueError,UnicodeError):
            invalid('Enter a public HTTPS ntfy server address without a path, port, login or query string.')
        if config['auth_mode'] not in ('token','password'):
            invalid('Choose token or username/password authentication.')
        config['username']=text(config,'username').strip()
        if (config['auth_mode']=='password' and not config['username']) or (config['auth_mode']=='token' and config['username']):
            invalid('Enter the username for password authentication; leave it empty for token authentication.')
        config['default_topic']=text(config,'default_topic',64).strip()
        if config['default_topic'] and not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',config['default_topic']):
            invalid('Topics may contain letters, numbers, underscores and hyphens, up to 64 characters.')
        field='token' if config['auth_mode']=='token' else 'password'
        other='password' if field=='token' else 'token'
        if other in doc:
            invalid('Only supply credentials for the selected authentication method.')
        secret=text(doc,field,4096) if field in doc else None
    if secret is not None and (not secret.strip() or secret in ('********','••••••••')):
        invalid('Enter a new secret, or leave the replacement field untouched to keep the saved secret.')
    return config,secret


def authorize(req, write=False):
    check_noadmin(req)
    owner=req.context['db'].get_cid()
    if not owner or not req.context.get('uid') or req.query_string:
        raise falcon.HTTPForbidden()
    if write and req.get_header(ACTION_HEADER)!='1':
        raise falcon.HTTPForbidden()
    return owner


def current(db, owner, provider):
    return db.row('select id,revision,config,secret from customer_connections where owner_cid=%s and provider=%s',owner,provider)


def public(provider, row=None):
    config=dict(DEFAULTS[provider])
    if row and row[3]:
        config.update({k:row[2][k] for k in config if k in row[2]})
    return {'provider':provider, 'id':row[0] if row else None, 'revision':row[1] if row else 0,
            'config':config, 'configured':bool(row and row[3]), 'verified':False}


def ready():
    try:
        cipher()
        return True
    except SecretUnavailable:
        return False


def change(req, provider, remove=False):
    owner=authorize(req,True)
    if provider not in PROVIDERS:
        raise falcon.HTTPNotFound()
    doc=req.context.get('doc')
    if remove:
        if not isinstance(doc,dict) or set(doc)!={'revision'} or type(doc['revision']) is not int or doc['revision']<1:
            invalid('Reload the settings before removing the connection.')
        config,secret=dict(DEFAULTS[provider]),None
    else:
        config,secret=validate(provider,doc)
    db=req.context['db']
    with db.transaction():
        db.execute("select pg_advisory_xact_lock(hashtextextended(%s,0))",'customer-connection:'+owner+':'+provider)
        row=current(db,owner,provider)
        if doc['revision']!=(row[1] if row else 0):
            raise falcon.HTTPConflict(title='Connection changed',description='Reload these settings before applying your changes.')
        if remove:
            encrypted=None
        elif secret is None:
            if not row or not row[3] or context(provider,row[2])!=context(provider,config):
                invalid('Enter credentials for this connection. Changing its server, username, stream or authentication method requires re-entering the secret.')
            encrypted=row[3]
            try:
                unseal(owner,row[0],provider,config,encrypted)
            except SecretUnavailable:
                raise falcon.HTTPServiceUnavailable(title='Saved credentials are unavailable. Ask the operator to check encrypted storage.') from None
        else:
            encrypted=None
        ident=row[0] if row else shortuuid.uuid()
        revision=(row[1] if row else 0)+1
        if not remove and secret is not None:
            try:
                encrypted=seal(owner,ident,provider,config,secret)
            except SecretUnavailable:
                raise falcon.HTTPServiceUnavailable(title='The operator must configure encrypted connection storage.') from None
        # Even diagnostic SQL tracing must not serialize a credential envelope.
        trace = db._trace
        db._trace = False
        try:
            db.execute('''insert into customer_connections(id,owner_cid,provider,revision,config,secret) values(%s,%s,%s,%s,%s,%s)
                on conflict(owner_cid,provider) do update set revision=excluded.revision,config=excluded.config,secret=excluded.secret,modified_at=now()''',ident,owner,provider,revision,config,encrypted)
        finally:
            db._trace = trace
        db.execute('insert into customer_connection_audit(owner_cid,provider,actor,action,revision) values(%s,%s,%s,%s,%s)',owner,provider,req.context['uid'],'remove' if remove else 'save',revision)
        result=public(provider,(ident,revision,config,encrypted))
    req.context['result']=result


class Connections:
    def on_get(self,req,resp):
        owner=authorize(req)
        resp.set_header('Cache-Control','no-store')
        req.context['result']={'encryption_ready':ready(), 'connections':[public(p,current(req.context['db'],owner,p)) for p in PROVIDERS]}


class Connection:
    def on_put(self,req,resp,provider):
        change(req,provider)


class RemoveConnection:
    def on_post(self,req,resp,provider):
        change(req,provider,True)


class TestConnection:
    def on_post(self,req,resp,provider):
        owner=authorize(req,True)
        if provider not in PROVIDERS:
            raise falcon.HTTPNotFound()
        doc=req.context.get('doc')
        if not isinstance(doc,dict) or set(doc)!={'revision'} or type(doc['revision']) is not int or doc['revision']<1:
            invalid('Save the connection before testing it.')
        from .connection_checks import check_connection
        db=req.context['db']
        with db.transaction():
            db.execute('select pg_advisory_xact_lock(hashtextextended(%s,0))','customer-connection:'+owner+':'+provider)
            row=current(db,owner,provider)
            if not row or row[1]!=doc['revision']:
                raise falcon.HTTPConflict(title='Connection changed',description='Reload these settings before testing the saved connection.')
            if not row[3]:
                invalid('Save the connection before testing it.')
            if db.single("select exists(select 1 from customer_connection_audit where owner_cid=%s and provider=%s and action='test' and created_at>now()-interval '30 seconds')",owner,provider):
                raise falcon.HTTPTooManyRequests(title='Wait before testing again',description='Try again in 30 seconds.',retry_after=30)
            validate(provider,dict(row[2],revision=row[1]))
            try:
                secret=unseal(owner,row[0],provider,row[2],row[3])
            except SecretUnavailable:
                raise falcon.HTTPServiceUnavailable(title='Saved credentials are unavailable. Ask the operator to check encrypted storage.') from None
            db.execute('insert into customer_connection_audit(owner_cid,provider,actor,action,revision) values(%s,%s,%s,%s,%s)',owner,provider,req.context['uid'],'test',row[1])
            req.context['result']=dict(check_connection(provider,row[2],secret),provider=provider,revision=row[1])
        resp.set_header('Cache-Control','no-store')
