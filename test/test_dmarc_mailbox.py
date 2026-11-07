import os,ssl,socket
from unittest.mock import patch
import pytest
from cryptography.fernet import Fernet
from api import dmarc_mailbox as m

def test_encryption_is_owner_and_mailbox_bound(tmp_path,monkeypatch):
    key=tmp_path/'key';key.write_bytes(Fernet.generate_key());key.chmod(0o600)
    monkeypatch.setenv('DMARC_MAILBOX_KEY_FILE',str(key))
    encrypted=m.seal('owner-a','mailbox-a','owned-secret')
    assert 'owned-secret' not in encrypted
    assert m.unseal('owner-a','mailbox-a',encrypted)=='owned-secret'
    for owner,mailbox in [('owner-b','mailbox-a'),('owner-a','mailbox-b')]:
        with pytest.raises(m.MailboxError):m.unseal(owner,mailbox,encrypted)
    with pytest.raises(m.MailboxError):m.unseal('owner-a','mailbox-a',encrypted[:-2]+'XX')
    key.chmod(0o644)
    with pytest.raises(m.MailboxError):m.seal('a','b','secret')
def test_missing_key_and_symlink_fail_closed(tmp_path,monkeypatch):
    target=tmp_path/'actual';target.write_bytes(Fernet.generate_key());target.chmod(0o600)
    link=tmp_path/'link';link.symlink_to(target)
    monkeypatch.setenv('DMARC_MAILBOX_KEY_FILE',str(link))
    with pytest.raises(m.MailboxError):m.seal('a','b','secret')
    monkeypatch.setenv('DMARC_MAILBOX_KEY_FILE',str(tmp_path/'absent'))
    with pytest.raises(m.MailboxError):m.seal('a','b','secret')
@pytest.mark.parametrize('addresses',[[],['127.0.0.1'],['169.254.169.254'],['10.0.0.1'],['::1'],['8.8.8.8','192.168.1.1'],['::ffff:127.0.0.1']])
def test_nonpublic_and_mixed_dns_is_rejected(addresses):
    class Resolver:
        lifetime=0;timeout=0
        def resolve(self,host,family):return addresses if family=='A' else []
    with patch.object(m.dns.resolver,'Resolver',return_value=Resolver()):
        with pytest.raises(m.MailboxError):m.public_addresses('mail.example.test')
def test_public_dns_addresses_are_pinned():
    class Resolver:
        def resolve(self,host,family):return ['8.8.8.8'] if family=='A' else ['2001:4860:4860::8888']
    with patch.object(m.dns.resolver,'Resolver',return_value=Resolver()):
        assert m.public_addresses('MAIL.EXAMPLE.TEST')==('mail.example.test',['8.8.8.8','2001:4860:4860::8888'])
    client=object.__new__(m.PinnedIMAP);client.pinned_ip='8.8.8.8';client.port=993;client.host='mail.example.test'
    class TLS:
        def wrap_socket(self,raw,server_hostname):assert server_hostname=='mail.example.test';return 'verified'
    client.ssl_context=TLS()
    with patch.object(m.socket,'create_connection',return_value=object()) as call:
        assert client._create_socket(10)=='verified'
        call.assert_called_once_with(('8.8.8.8',993),10)
def test_readonly_login_logs_out_and_does_not_mutate():
    calls=[]
    class Client:
        def __init__(self,host,ip):calls.append(('connect',host,ip))
        def login(self,*args):calls.append(('login',));return 'OK',[]
        def select(self,folder,readonly):calls.append(('select',folder,readonly));return 'OK',[b'0']
        def logout(self):calls.append(('logout',))
    with patch.object(m,'public_addresses',return_value=('mail.example.test',['8.8.8.8'])),patch.object(m,'PinnedIMAP',Client):
        with m.connect('mail.example.test','user','secret'):pass
    assert calls==[('connect','mail.example.test','8.8.8.8'),('login',),('select','INBOX',True),('logout',)]
def test_errors_do_not_echo_server_secrets():
    class Client:
        def __init__(self,*args):pass
        def login(self,*args):raise m.imaplib.IMAP4.error('reflect-secret')
        def logout(self):pass
    with patch.object(m,'public_addresses',return_value=('mail.example.test',['8.8.8.8'])),patch.object(m,'PinnedIMAP',Client):
        with pytest.raises(m.MailboxError) as result:
            with m.connect('mail.example.test','user','secret'):pass
    assert str(result.value)=='mail_protocol_or_login_failed'
def test_literal_limit_applies_even_if_server_lies_about_message_size():
    client=object.__new__(m.PinnedIMAP);client.literal_bytes=0
    with pytest.raises(m.MailboxError):client.read(m.MAX_MESSAGE+1)
    client.literal_bytes=m.MAX_MESSAGE*2
    with pytest.raises(m.MailboxError):client.read(1)
def test_search_range_filters_backwards_wildcard_and_limits():
    class Client:
        def uid(self,*args):return 'OK',[b'5 6 7 8']
    assert m.pending_uids(Client(),8)==[]
    assert m.pending_uids(Client(),5,2)==[6,7]
    assert m.pending_uids(Client(),0,2)==[5,6]
def test_fetch_checks_size_then_uses_peek_and_rejects_oversize():
    calls=[]
    class Client:
        def uid(self,*args):
            calls.append(args)
            return ('OK',[b'1 (UID 7 RFC822.SIZE 4)']) if 'SIZE' in args[-1] else ('OK',[(b'1 (UID 7 BODY[] {4}',b'test'),b')'])
    assert m.fetch_message(Client(),7)==b'test'
    assert calls==[('FETCH','7','(RFC822.SIZE)'),('FETCH','7','(BODY.PEEK[])')]
    class Huge:
        def uid(self,*args):return 'OK',[b'1 (RFC822.SIZE 999999999999)']
    with pytest.raises(m.MailboxError):m.fetch_message(Huge(),7)
