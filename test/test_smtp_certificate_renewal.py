"""Safety regression tests for the independent inbound SMTP renewal helper."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("smtp_renewal", Path(__file__).resolve().parents[1] / "dev/host_smtp_certificate_renewal.py")
renewal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renewal)


class SMTPRenewalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.base = self.root / "sender"
        (self.base / "conf").mkdir(parents=True)
        self.lineage = self.root / "lineages/smtp.example.com"
        self.lineage.mkdir(parents=True)
        (self.lineage / "fullchain.pem").write_bytes(b"certificate")
        (self.lineage / "privkey.pem").write_bytes(b"private key")
        self.settings = {"version": 1, "domains": ["smtp.example.com", "mail.example.com"], "address": "192.0.2.1"}
        self.item = {"Id": "same-container"}
        self.target = self.base / "conf" / renewal.BUNDLE
        self.real_validate_pair = renewal.validate_pair
        self.real_active_base = renewal.active_base
        for name, replacement in [
            ("LINEAGES", self.lineage.parent),
            ("inspect_native", lambda: self.item),
            ("active_base", lambda item: self.base),
            ("validate_pair", lambda *args: "expected"),
            ("probe", lambda domain, address: {"domain": domain, "certificate_sha256": "expected", "remaining_days": 80}),
        ]:
            context = patch.object(renewal, name, replacement)
            context.start()
            self.addCleanup(context.stop)

    def invoke(self, **kwargs):
        return renewal.perform(self.settings, self.item, self.base, **kwargs)

    def test_atomic_deployment_and_idempotence_without_restart(self):
        first = self.invoke(deploy_only=True)
        self.assertTrue(first["serving_files_changed"])
        self.assertFalse(first["sender_restarted"])
        self.assertEqual(len(first["checks"]), 2)
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o600)
        second = self.invoke(deploy_only=True)
        self.assertFalse(second["serving_files_changed"])
        self.assertEqual(self.target.read_bytes(), b"certificate\nprivate key\n")

    def test_failed_public_readback_restores_previous_bundle(self):
        renewal.atomic_write(self.target, b"old certificate and key")
        with patch.object(renewal, "probe", side_effect=ConnectionRefusedError):
            with self.assertRaises(ConnectionRefusedError):
                self.invoke(deploy_only=True)
        self.assertEqual(self.target.read_bytes(), b"old certificate and key")

    def test_failed_first_deployment_removes_only_owned_candidate(self):
        with patch.object(renewal, "probe", return_value={"certificate_sha256": "wrong", "remaining_days": 50}):
            with self.assertRaises(ValueError):
                self.invoke(deploy_only=True)
        self.assertFalse(self.target.exists())

    def test_active_sender_change_aborts_before_writing(self):
        with patch.object(renewal, "inspect_native", return_value={"Id": "different-container"}):
            with self.assertRaises(ValueError):
                self.invoke(deploy_only=True)
        self.assertFalse(self.target.exists())

    def test_staging_never_claims_public_acceptance(self):
        with patch.object(renewal, "probe", side_effect=AssertionError("must not probe")):
            result = self.invoke(deploy_only=True, stage_only=True)
        self.assertEqual(result["status"], "smtp_certificate_staged_activation_pending")
        self.assertEqual(result["checks"], [])

    def test_dry_run_preserves_serving_files_and_disables_hooks(self):
        commands = []
        with patch.object(renewal, "no_hooks") as hooks, patch.object(renewal, "run", side_effect=lambda *args: commands.append(args)):
            result = self.invoke(dry_run=True)
        hooks.assert_called_once_with("smtp.example.com")
        self.assertIn("--dry-run", commands[0])
        self.assertIn("--no-directory-hooks", commands[0])
        self.assertIn(str(self.base / "conf/letsencrypt-challenge"), commands[0])
        self.assertFalse(self.target.exists())
        self.assertFalse(result["serving_files_changed"])

    def test_dry_run_detects_changed_lineage(self):
        def mutate(*args):
            (self.lineage / "privkey.pem").write_bytes(b"changed")
        with patch.object(renewal, "no_hooks"), patch.object(renewal, "run", side_effect=mutate):
            with self.assertRaises(ValueError):
                self.invoke(dry_run=True)

    def test_symlink_bundle_rejected_without_touching_target(self):
        victim = self.root / "victim"
        victim.write_bytes(b"preserved")
        self.target.symlink_to(victim)
        with self.assertRaises(ValueError):
            self.invoke(deploy_only=True)
        self.assertEqual(victim.read_bytes(), b"preserved")

    def test_insecure_bundle_rejected(self):
        self.target.write_bytes(b"old")
        self.target.chmod(0o644)
        with self.assertRaises(ValueError):
            self.invoke(deploy_only=True)

    def test_config_validation_and_private_permissions(self):
        path = self.root / "config.json"
        path.write_text(json.dumps(self.settings))
        path.chmod(0o600)
        self.assertEqual(renewal.load_config(path), self.settings)
        for domains in [[], ["smtp.example.com"] * 2, [{}], ["*.example.com"], ["x.example.com; touch /tmp/pwn"], ["UPPER.example.com"]]:
            with self.subTest(domains=domains):
                value = dict(self.settings, domains=domains)
                path.write_text(json.dumps(value))
                with self.assertRaises(ValueError):
                    renewal.load_config(path)
        path.write_text(json.dumps(self.settings))
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            renewal.load_config(path)

    def create_pair(self, label, hostname="smtp.example.com"):
        import subprocess
        cert, key = self.root / (label + ".crt"), self.root / (label + ".key")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=" + hostname, "-addext", "subjectAltName=DNS:" + hostname,
                        "-keyout", str(key), "-out", str(cert)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return cert, key

    def test_real_certificate_chain_hostname_and_key_validation(self):
        cert, key = self.create_pair("valid")
        # Restore the real function shadowed by the per-test deployment stubs.
        real = self.real_validate_pair
        result = real(cert, key, ["smtp.example.com"], ca_file=cert)
        self.assertRegex(result, r"^[a-f0-9]{64}$")

    def test_real_certificate_wrong_hostname_rejected(self):
        import subprocess
        cert, key = self.create_pair("wrong-name")
        with self.assertRaises(subprocess.CalledProcessError):
            self.real_validate_pair(cert, key, ["other.example.com"], ca_file=cert)

    def test_real_certificate_mismatched_key_rejected(self):
        cert, key = self.create_pair("first")
        _, wrong_key = self.create_pair("second")
        with self.assertRaises(ValueError):
            self.real_validate_pair(cert, wrong_key, ["smtp.example.com"], ca_file=cert)

    def sender_inventory(self):
        original = self.root / "original"
        releases = self.root / "releases"
        original.mkdir()
        releases.mkdir()
        base = releases / "candidate"
        base.mkdir()
        image = "sha256:" + "a" * 64
        for name in ("conf", "mail", "logs"):
            (base / name).mkdir()
        marker = {"new_install": str(base), "original_install": str(original), "candidate": image}
        (base / "RELEASE.json").write_text(json.dumps(marker))
        item = {"Image": image, "State": {"Running": True}, "HostConfig": {"NetworkMode": "host"},
                "Mounts": [{"Destination": "/" + name, "Source": str(base / name), "Type": "bind", "RW": True}
                           for name in ("conf", "mail", "logs")]}
        return original, releases, base, marker, item

    def test_versioned_sender_identity_and_mounts_validated(self):
        original, releases, base, marker, item = self.sender_inventory()
        self.assertEqual(self.real_active_base(item, original, releases), base)
        item["Mounts"][0]["RW"] = False
        with self.assertRaises(ValueError):
            self.real_active_base(item, original, releases)

    def test_sender_recovery_cycle_and_wrong_image_rejected(self):
        original, releases, base, marker, item = self.sender_inventory()
        item["Image"] = "sha256:" + "b" * 64
        with self.assertRaises(ValueError):
            self.real_active_base(item, original, releases)
        item["Image"] = marker["candidate"]
        marker["original_install"] = str(base)
        (base / "RELEASE.json").write_text(json.dumps(marker))
        with self.assertRaises(ValueError):
            self.real_active_base(item, original, releases)

    def test_renewal_hooks_refused(self):
        folder = self.root / "renewals"
        folder.mkdir()
        (folder / "smtp.example.com.conf").write_text("deploy_hook = restart-sender\n")
        with patch.object(renewal, "RENEWALS", folder), patch.object(renewal, "CERTBOT_CLI", self.root / "absent"):
            with self.assertRaises(ValueError):
                renewal.no_hooks("smtp.example.com")


if __name__ == "__main__":
    unittest.main()
