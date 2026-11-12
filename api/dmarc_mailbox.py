"""Public-host IMAP transport with read-only defaults and context-bound encryption."""
from contextlib import contextmanager
import imaplib
import ipaddress
import json
import os
import re
import socket
import ssl
import stat
import threading

import dns.resolver
from cryptography.fernet import Fernet, InvalidToken

from .dmarc_parser import domain, MAX_MESSAGE

class MailboxError(ValueError):
    pass

def key_cipher():
    path=os.environ.get('DMARC_MAILBOX_KEY_FILE','/config/dmarc-mailbox.key')
    fd=None
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size>128 or info.st_mode&0o077:
            raise MailboxError('encryption_key_permissions')
        key=os.read(fd,128).strip()
        return Fernet(key)
    except MailboxError:raise
    except (OSError,ValueError):raise MailboxError('encryption_key_unavailable') from None
    finally:
        if fd is not None:os.close(fd)

def seal(owner,mailbox_id,password):
    data=json.dumps({'owner':owner,'mailbox':mailbox_id,'password':password},separators=(',',':')).encode()
    return key_cipher().encrypt(data).decode('ascii')

def unseal(owner,mailbox_id,ciphertext):
    try:
        data=json.loads(key_cipher().decrypt(ciphertext.encode('ascii')))
        if data['owner']!=owner or data['mailbox']!=mailbox_id or not isinstance(data['password'],str):
            raise MailboxError('credential_context_mismatch')
        return data['password']
    except MailboxError:raise
    except (InvalidToken,ValueError,KeyError,TypeError,UnicodeError):raise MailboxError('credential_unavailable') from None

def public_addresses(host):
    try:host=domain(host)
    except ValueError:raise MailboxError('invalid_mail_host') from None
    resolver=dns.resolver.Resolver();resolver.lifetime=3;resolver.timeout=2
    addresses=[]
    for family in ('A','AAAA'):
        try:addresses.extend(str(x) for x in resolver.resolve(host,family))
        except (dns.resolver.NoAnswer,dns.resolver.NXDOMAIN):continue
        except Exception:raise MailboxError('mail_host_dns_unavailable') from None
    if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
        raise MailboxError('mail_host_not_public')
    return host,list(dict.fromkeys(addresses))

class PinnedIMAP(imaplib.IMAP4_SSL):
    def __init__(self,host,ip):
        self.pinned_ip=ip
        self.literal_bytes=0
        self.deadline_guard=threading.Timer(40,self._expire)
        self.deadline_guard.daemon=True
        self.deadline_guard.start()
        try:super().__init__(host,993,ssl_context=ssl.create_default_context(),timeout=10)
        except BaseException:
            self.deadline_guard.cancel();self._expire();raise
    def _expire(self):
        sock=getattr(self,'sock',None)
        if sock:
            try:sock.shutdown(socket.SHUT_RDWR)
            except OSError:pass
    def logout(self):
        try:return super().logout()
        finally:self.deadline_guard.cancel()
    def _create_socket(self,timeout):
        raw=socket.create_connection((self.pinned_ip,993),timeout)
        try:return self.ssl_context.wrap_socket(raw,server_hostname=self.host)
        except BaseException:raw.close();raise
    def read(self,size):
        if not isinstance(size,int) or size<0 or size>MAX_MESSAGE or self.literal_bytes+size>MAX_MESSAGE*2:
            raise MailboxError('mail_literal_limit')
        self.literal_bytes+=size
        return super().read(size)

@contextmanager
def connect(host,username,password,readonly=True):
    host,addresses=public_addresses(host)
    client=None
    try:
        client=PinnedIMAP(host,addresses[0])
        client.literal_bytes=0
        status,_=client.login(imaplib.IMAP4._quote(client,username),password)
        if status!='OK':raise MailboxError('mail_login_failed')
        status,_=client.select('INBOX',readonly=readonly)
        if status!='OK':raise MailboxError('mail_inbox_unavailable')
        yield client
    except MailboxError:raise
    except ssl.SSLError:raise MailboxError('mail_tls_failed') from None
    except imaplib.IMAP4.error:raise MailboxError('mail_protocol_or_login_failed') from None
    except UnicodeError:raise MailboxError('mail_credential_encoding') from None
    except (OSError,TimeoutError):raise MailboxError('mail_connection_failed') from None
    finally:
        if client:
            try:client.logout()
            except Exception:pass

def uid_validity(client):
    _,values=client.response('UIDVALIDITY')
    value=values[0] if values else None
    if not isinstance(value,bytes) or not re.fullmatch(rb'[0-9]{1,10}',value):
        raise MailboxError('mail_uidvalidity_missing')
    if not 0<int(value)<2**32:raise MailboxError('mail_uidvalidity_missing')
    return value.decode('ascii')

def pending_uids(client,after,limit=25):
    if type(after) is not int or not 0<=after<2**32:raise MailboxError('invalid_cursor')
    if after==2**32-1:return []
    client.literal_bytes=0
    status,values=client.uid('SEARCH',None,'UID',str(after+1)+':*')
    if status!='OK' or len(values)!=1 or not isinstance(values[0],bytes) or len(values[0])>1000000:
        raise MailboxError('mail_search_failed')
    values=values[0].split()
    if any(not re.fullmatch(rb'[0-9]{1,10}',value) for value in values):raise MailboxError('mail_search_invalid')
    numbers=sorted(set(int(value) for value in values))
    if any(not 0<value<2**32 for value in numbers):raise MailboxError('mail_search_invalid')
    # IMAP ranges may run backwards when the cursor exceeds the current last UID.
    return [value for value in numbers if value>after][:limit]

def fetch_message(client,uid):
    if type(uid) is not int or not 0<uid<2**32:raise MailboxError('invalid_uid')
    client.literal_bytes=0
    status,data=client.uid('FETCH',str(uid),'(RFC822.SIZE)')
    rows=[row for row in data if isinstance(row,bytes)] if status=='OK' else []
    matches=[re.search(rb'RFC822.SIZE ([0-9]{1,16})',row) for row in rows]
    sizes=[int(match.group(1)) for match in matches if match]
    if len(sizes)!=1:raise MailboxError('mail_size_unavailable')
    if sizes[0]>MAX_MESSAGE:raise MailboxError('message_size')
    client.literal_bytes=0
    status,data=client.uid('FETCH',str(uid),'(BODY.PEEK[])')
    values=[row[1] for row in data if isinstance(row,tuple) and len(row)==2 and isinstance(row[1],bytes)] if status=='OK' else []
    if len(values)!=1 or len(values[0])>MAX_MESSAGE:raise MailboxError('mail_fetch_failed')
    return values[0]
