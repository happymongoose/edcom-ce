import json
import smtplib
import ssl
import unittest
from unittest.mock import MagicMock,patch
import dns.resolver
from api import connection_checks as c
from api.customer_connections import DEFAULTS

class TestConnectionChecks(unittest.TestCase):
    def test_public_dns_rejects_mixed_private_reserved_and_translation_answers(self):
        for ip in ('127.0.0.1','10.1.2.3','169.254.169.254','::1','::ffff:127.0.0.1','64:ff9b::7f00:1','ff02::1','2002:7f00:1::'):
            with self.subTest(ip=ip),patch.object(c.dns.resolver,'Resolver') as resolver:
                resolver.return_value.resolve.side_effect=[['8.8.8.8',ip],[]]
                with self.assertRaisesRegex(c.CheckError,'not_public'):c.public_addresses('notify.example.com')
    def test_public_dns_is_bounded_and_no_answer_or_timeout_fails_closed(self):
        with patch.object(c.dns.resolver,'Resolver') as resolver:
            resolver.return_value.resolve.side_effect=[['8.8.8.8'],[]]
            self.assertEqual(c.public_addresses('notify.example.com'),['8.8.8.8'])
            self.assertEqual(resolver.return_value.lifetime,3)
            resolver.return_value.resolve.side_effect=dns.resolver.LifetimeTimeout
            with self.assertRaisesRegex(c.CheckError,'dns_unavailable'):c.public_addresses('notify.example.com')
    def test_smtp_auth_uses_pinned_address_tls_hostname_and_never_submits_mail(self):
        with patch.object(c,'public_addresses',return_value=['8.8.8.8']),patch.object(c.socket,'create_connection') as connect,patch.object(c.smtplib,'SMTP') as smtp,patch.object(c.ssl,'create_default_context') as context:
            smtp.return_value.getreply.return_value=(220,b'ready')
            result=c.check_connection('postmark',dict(DEFAULTS['postmark'],username='owned'),'secret')
            self.assertTrue(result['passed']);self.assertFalse(result['message_sent'])
            connect.assert_called_once_with(('8.8.8.8',587),timeout=3)
            self.assertEqual(smtp.return_value._host,'smtp.postmarkapp.com')
            smtp.return_value.starttls.assert_called_once_with(context=context.return_value)
            smtp.return_value.login.assert_called_once_with('owned','secret')
            calls=[call[0] for call in smtp.return_value.method_calls]
            self.assertLess(calls.index('starttls'),calls.index('login'))
            for method in ('mail','rcpt','data','sendmail','send_message'):getattr(smtp.return_value,method).assert_not_called()
            smtp.return_value.close.assert_called_once()
    def test_smtp_rejection_tls_and_unexpected_errors_are_sanitized(self):
        for error,code in ((smtplib.SMTPAuthenticationError(535,b'secret reflected'),'authentication_failed'),(ssl.SSLError('secret reflected'),'tls_failed'),(OSError('secret reflected'),'unavailable')):
            with self.subTest(code=code),patch.object(c,'public_addresses',return_value=['8.8.8.8']),patch.object(c.socket,'create_connection'),patch.object(c.smtplib,'SMTP') as smtp:
                smtp.return_value.getreply.return_value=(220,b'ready');smtp.return_value.login.side_effect=error
                result=c.check_connection('postmark',dict(DEFAULTS['postmark'],username='owned'),'secret')
                self.assertFalse(result['passed']);self.assertEqual(result['code'],code);self.assertNotIn('reflected',json.dumps(result))
                smtp.return_value.close.assert_called_once()
    def ntfy(self,body=None,status=200,headers=None,mode='token'):
        response=MagicMock();response.status=status
        response.getheader.side_effect=lambda key,default=None:(headers or {}).get(key,{'Content-Type':'application/json'}.get(key,default))
        response.read.return_value=json.dumps({'username':'owned'} if body is None else body).encode()
        with patch.object(c,'public_addresses',return_value=['8.8.8.8']),patch.object(c.socket,'create_connection') as connect,patch.object(c.ssl,'create_default_context') as context,patch.object(c.http.client,'HTTPSConnection') as conn:
            conn.return_value.getresponse.return_value=response
            config=dict(DEFAULTS['ntfy'],auth_mode=mode,username='owned' if mode=='password' else '')
            result=c.check_connection('ntfy',config,'secret')
            connect.assert_called_once_with(('8.8.8.8',443),timeout=3)
            context.return_value.wrap_socket.assert_called_once_with(connect.return_value,server_hostname='ntfy.sh')
            request=conn.return_value.request.call_args
            self.assertEqual(request.args,('GET','/v1/account'))
            self.assertEqual(request.kwargs['headers']['Authorization'],'Bearer secret' if mode=='token' else 'Basic b3duZWQ6c2VjcmV0')
            self.assertEqual(conn.return_value.request.call_count,1)
            conn.return_value.close.assert_called_once()
            return result
    def test_ntfy_both_auth_modes_and_no_notification_submission(self):
        for mode in ('token','password'):
            self.assertTrue(self.ntfy(mode=mode)['passed'])
    def test_ntfy_anonymous_200_or_wrong_identity_is_not_authentication(self):
        for body in ({},{'username':''},[],{'username':True}):self.assertFalse(self.ntfy(body)['passed'])
        self.assertFalse(self.ntfy({'username':'other'},mode='password')['passed'])
    def test_ntfy_redirects_rejections_and_rate_limits_do_not_follow_or_leak(self):
        for status,code in ((301,'invalid_response'),(302,'invalid_response'),(401,'authentication_failed'),(403,'authentication_failed'),(404,'unsupported'),(429,'rate_limited'),(500,'invalid_response')):
            self.assertEqual(self.ntfy(status=status)['code'],code)
    def test_ntfy_wrong_mime_encoding_and_excessive_length_are_rejected(self):
        for headers in ({'Content-Type':'text/html'},{'Content-Encoding':'gzip'},{'Content-Length':'65537'},{'Content-Length':'bad'}):
            self.assertEqual(self.ntfy(headers=headers)['code'],'invalid_response')
    def test_provider_exception_never_echoes_credentials(self):
        with patch.object(c,'ntfy_authenticate',side_effect=RuntimeError('Bearer private-secret')):
            result=c.check_connection('ntfy',DEFAULTS['ntfy'],'private-secret')
            self.assertEqual(result['code'],'unavailable');self.assertNotIn('private-secret',json.dumps(result))
    def test_missing_starttls_never_releases_credentials(self):
        with patch.object(c,'public_addresses',return_value=['8.8.8.8']),patch.object(c.socket,'create_connection'),patch.object(c.smtplib,'SMTP') as smtp:
            smtp.return_value.getreply.return_value=(220,b'ready')
            smtp.return_value.starttls.side_effect=smtplib.SMTPNotSupportedError('STARTTLS unavailable')
            self.assertEqual(c.check_connection('postmark',dict(DEFAULTS['postmark'],username='owned'),'secret')['code'],'unsupported')
            smtp.return_value.login.assert_not_called()
    def test_unexpected_destinations_and_providers_fail_before_dns_or_socket(self):
        with patch.object(c,'public_addresses') as resolve:
            self.assertFalse(c.check_connection('unknown',{},'secret')['passed'])
            self.assertFalse(c.check_connection('postmark',dict(DEFAULTS['postmark'],smtp_host='example.com'),'secret')['passed'])
            for url in ('http://example.com','https://user@example.com','https://example.com:8443','https://example.com/send','https://example.com/?token=secret'):
                self.assertFalse(c.check_connection('ntfy',dict(DEFAULTS['ntfy'],server_url=url),'secret')['passed'])
            resolve.assert_not_called()
    def test_deadline_interrupts_socket_and_tls_failure_closes_raw_connection(self):
        sock=MagicMock()
        with patch.object(c.threading,'Timer') as timer:
            c.expire_socket(lambda:sock)
            timer.call_args.args[1]();sock.shutdown.assert_called_once_with(c.socket.SHUT_RDWR)
        with patch.object(c,'public_addresses',return_value=['8.8.8.8']),patch.object(c.socket,'create_connection') as connect,patch.object(c.ssl,'create_default_context') as context:
            context.return_value.wrap_socket.side_effect=ssl.SSLError('private reflected value')
            self.assertEqual(c.check_connection('ntfy',DEFAULTS['ntfy'],'secret')['code'],'tls_failed')
            connect.return_value.close.assert_called_once()
