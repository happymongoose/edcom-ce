import json,ssl,socket,unittest
from unittest.mock import patch,MagicMock
from email import policy
from email.parser import BytesParser
from provider_tls_fixture import TLSPeer
from api import provider_transport as t,automation_providers as p
from api.customer_connections import DEFAULTS

class TestProviderTransport(unittest.TestCase):
    def peer(self,kind='smtp',mode='accepted'):
        peer=TLSPeer(kind,mode);self.addCleanup(peer.close);return peer
    def context(self,peer):
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT);context.load_verify_locations(cafile=peer.cert);self.assertTrue(context.check_hostname);self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED);return context
    def test_real_starttls_auth_wire_encoding_and_tracking_tokens(self):
        peer=self.peer();connect=socket.create_connection
        def pinned(address,timeout=None):self.assertEqual(address,('8.8.8.8',587));return connect(peer.address,timeout=timeout)
        config=dict(DEFAULTS['postmark'],username='owned-key');enrol={'contact_email':'owned@example.com'}
        with patch('api.automation_providers.get_webroot',return_value='https://edcom.example.com'):
            wire,sender,subject=p.postmark_message('owned','owned-run',enrol,config,'<p>{{First Name}}</p><a href="{{!!webroot}}/l?c=owned-run&r={{!!trackingid}}&u={{!!uid}}">Link</a>','Café =? £5 '+('long '*30)+'\r\nInjected: no','Séndér <sender@example.com>','reply@example.com',{'First Name':'<owned> & safe'},'pm-ownedTLS')
        with patch.object(t,'public_addresses',return_value=['8.8.8.8']),patch.object(t.socket,'create_connection',side_effect=pinned),patch.object(t.ssl,'create_default_context',return_value=self.context(peer)):
            result=t.postmark_submit(config,'owned-smtp-secret',wire,sender,enrol['contact_email'])
        self.assertTrue(result['accepted']);self.assertFalse(result['delivery_confirmed']);self.assertIsNotNone(peer.wire)
        parsed=BytesParser(policy=policy.default).parsebytes(peer.wire)
        self.assertFalse(parsed.defects);self.assertEqual(str(parsed['Subject']),subject);self.assertEqual(parsed['To'],'owned@example.com');self.assertIsNone(parsed['Injected'])
        self.assertEqual(parsed['X-PM-Message-Stream'],'outbound');self.assertIn('&lt;owned&gt; &amp; safe',parsed.get_body(preferencelist=('html',)).get_content());self.assertNotIn('{{!!',parsed.get_body(preferencelist=('html',)).get_content())
        self.assertLess(peer.commands.index('STARTTLS'),peer.commands.index('AUTH'));self.assertFalse(peer.errors)
    def test_disconnect_after_real_data_is_uncertain_and_never_retried(self):
        peer=self.peer(mode='disconnect_after_data');connect=socket.create_connection
        with patch.object(t,'public_addresses',return_value=['8.8.8.8']),patch.object(t.socket,'create_connection',side_effect=lambda address,timeout=None:connect(peer.address,timeout=timeout)) as connection,patch.object(t.ssl,'create_default_context',return_value=self.context(peer)):
            with self.assertRaises(t.TransportError) as error:t.postmark_submit(dict(DEFAULTS['postmark'],username='owned-key'),'owned-smtp-secret',b'From: sender@example.com\r\nTo: owned@example.com\r\nSubject: Owned\r\n\r\nOwned body\r\n','sender@example.com','owned@example.com')
        self.assertTrue(error.exception.uncertain);self.assertFalse(error.exception.retryable);self.assertEqual(connection.call_count,1);self.assertIsNotNone(peer.wire)
    def test_real_pinned_https_ntfy_payload_and_both_auth_methods(self):
        connect=socket.create_connection
        for mode in ('token','password'):
            peer=self.peer('ntfy');config=dict(DEFAULTS['ntfy'],auth_mode=mode,username='owned' if mode=='password' else '')
            payload={'topic':'owned-topic','title':'Owned title','message':'Owned body Café','priority':3,'click':'https://example.com/login'}
            with patch.object(t,'public_addresses',return_value=['8.8.8.8']),patch.object(t.socket,'create_connection',side_effect=lambda address,timeout=None:connect(peer.address,timeout=timeout)),patch.object(t.ssl,'create_default_context',return_value=self.context(peer)):
                result=t.ntfy_publish(config,'owned-secret',payload)
            self.assertEqual(result['provider_message_id'],'ownedTLSMessage');self.assertFalse(result['device_receipt_confirmed']);self.assertEqual(peer.payload,payload);self.assertEqual(peer.commands,['POST / HTTP/1.1'])
            self.assertEqual(peer.authorization,'Bearer owned-secret' if mode=='token' else 'Basic b3duZWQ6b3duZWQtc2VjcmV0');self.assertFalse(peer.errors)
    def test_ntfy_redirect_and_server_error_never_follow_or_blindly_retry(self):
        connect=socket.create_connection
        for status,uncertain in (('302',False),('500',True)):
            peer=self.peer('ntfy',status)
            with patch.object(t,'public_addresses',return_value=['8.8.8.8']),patch.object(t.socket,'create_connection',side_effect=lambda address,timeout=None:connect(peer.address,timeout=timeout)) as connection,patch.object(t.ssl,'create_default_context',return_value=self.context(peer)):
                with self.assertRaises(t.TransportError) as error:t.ntfy_publish(DEFAULTS['ntfy'],'owned-secret',{'topic':'owned','title':'Title','message':'Body','priority':3})
            self.assertEqual(error.exception.uncertain,uncertain);self.assertEqual(connection.call_count,1);self.assertEqual(len(peer.commands),1)
    def test_untrusted_tls_peer_receives_no_credentials(self):
        peer=self.peer('ntfy');connect=socket.create_connection;context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        with patch.object(t,'public_addresses',return_value=['8.8.8.8']),patch.object(t.socket,'create_connection',side_effect=lambda address,timeout=None:connect(peer.address,timeout=timeout)),patch.object(t.ssl,'create_default_context',return_value=context):
            with self.assertRaises(t.TransportError) as error:t.ntfy_publish(DEFAULTS['ntfy'],'must-not-transmit',{'topic':'owned','title':'Title','message':'Body','priority':3})
        self.assertFalse(error.exception.uncertain);self.assertIsNone(peer.authorization)
