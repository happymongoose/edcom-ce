import importlib.util
import json
from pathlib import Path
import ssl
import tempfile
import unittest
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location("mailbox_check",
    Path(__file__).resolve().parents[1] / "dev" / "check_test_mailboxes.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class MailboxAccessCheck(unittest.TestCase):
    def config(self):
        return {"host": "mail.example.invalid", "port": 993, "accounts": [
            {"label": "mailbox-1", "username": "owned@example.invalid", "password": "fixture#only"}]}

    @patch.object(check.imaplib, "IMAP4_SSL")
    def test_verified_tls_login_and_examine_only(self, connect):
        connection = connect.return_value
        connection.login.return_value = ("OK", [b"authenticated"])
        connection.select.return_value = ("OK", [b"7"])
        connection.sock.version.return_value = "TLSv1.3"
        result = check.check_mailboxes(self.config())
        self.assertEqual(result["accounts"], [{
            "label": "mailbox-1", "accessible": True, "read_only": True,
            "messages": 7, "tls": "TLSv1.3"}])
        context = connect.call_args.kwargs["ssl_context"]
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertGreaterEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
        connection.login.assert_called_once_with("owned@example.invalid", "fixture#only")
        connection.select.assert_called_once_with("INBOX", readonly=True)
        connection.logout.assert_called_once_with()
        for command in ("fetch", "store", "append", "copy", "expunge", "close"):
            getattr(connection, command).assert_not_called()

    @patch.object(check.imaplib, "IMAP4_SSL")
    def test_invalid_certificate_never_authenticates(self, connect):
        connect.side_effect = ssl.SSLCertVerificationError("secret provider details")
        result = check.check_mailboxes(self.config())
        self.assertEqual(result["accounts"][0]["error"], "certificate_verification_failed")
        self.assertNotIn("secret", json.dumps(result))
        connect.return_value.login.assert_not_called()

    @patch.object(check.imaplib, "IMAP4_SSL")
    def test_auth_error_redacted_and_logged_out(self, connect):
        connect.return_value.login.side_effect = check.imaplib.IMAP4.error("fixture#only owned@example.invalid")
        result = check.check_mailboxes(self.config())
        encoded = json.dumps(result)
        self.assertNotIn("fixture#only", encoded)
        self.assertNotIn("owned@example.invalid", encoded)
        self.assertEqual(result["accounts"][0]["error"], "authentication_rejected")
        connect.return_value.select.assert_not_called()
        connect.return_value.logout.assert_called_once()

    @patch.object(check.imaplib, "IMAP4_SSL")
    def test_examine_rejection_is_not_success(self, connect):
        connect.return_value.login.return_value = ("OK", [])
        connect.return_value.select.return_value = ("NO", [])
        result = check.check_mailboxes(self.config())
        self.assertFalse(result["accounts"][0]["accessible"])
        self.assertEqual(result["accounts"][0]["error"], "read_only_inbox_rejected")

    @patch.object(check.imaplib, "IMAP4_SSL")
    def test_no_partial_connections_for_invalid_duplicate_config(self, connect):
        value = self.config()
        value["accounts"].append(dict(value["accounts"][0], label="mailbox-2"))
        with self.assertRaises(check.InvalidConfig):
            check.check_mailboxes(value)
        connect.assert_not_called()

    @patch.object(check.imaplib, "IMAP4_SSL")
    def test_timeout_is_sanitised(self, connect):
        connect.side_effect = TimeoutError("private details")
        result = check.check_mailboxes(self.config())
        self.assertEqual(result["accounts"][0]["error"], "timeout")
        self.assertNotIn("private", json.dumps(result))

    def test_private_config_file_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "private.json"
            path.write_text(json.dumps(self.config()))
            path.chmod(0o644)
            with self.assertRaises(check.InvalidConfig):
                check.read_config(str(path))
            path.chmod(0o600)
            self.assertEqual(check.read_config(str(path)), self.config())

    def test_rejects_injection_or_non_tls_port(self):
        for field, value in (("host", "https://example.invalid"),
                             ("host", "example.invalid\r\n"),
                             ("port", 143), ("port", True)):
            config = self.config()
            config[field] = value
            with self.assertRaises(check.InvalidConfig):
                check.validate_config(config)


if __name__ == "__main__":
    unittest.main()
