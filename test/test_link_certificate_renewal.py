import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "renew_link_certificate.sh"


@unittest.skipUnless(SCRIPT.exists() and os.geteuid() == 0 and shutil.which("openssl"), "Requires source checkout and root Linux fixture")
class LinkCertificateRenewalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.root / "state"
        self.live = self.state / "live" / "fixture.example"
        self.live.mkdir(parents=True)
        self.challenge = self.root / "challenge"
        self.challenge.mkdir()
        self.dest = self.root / "destination"
        self.dest.mkdir()
        self.log = self.root / "docker.jsonl"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        fake = self.bin / "docker"
        fake.write_text("#!/usr/bin/python3\nimport sys,os,json\nwith open(os.environ['FAKE_LOG'],'a') as f:f.write(json.dumps(sys.argv[1:])+'\\n')\nif sys.argv[1]=='run':sys.exit(int(os.environ.get('FAKE_CERTBOT_EXIT','0')))\n")
        fake.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.bin) + ":" + os.environ["PATH"],
                        FAKE_LOG=str(self.log), EDCOM_LINK_CERTBOT_STATE=str(self.state),
                        EDCOM_LINK_CHALLENGE_ROOT=str(self.challenge),
                        EDCOM_LINK_CERT_DESTINATION=str(self.dest))
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-keyout", str(self.live / "privkey.pem"), "-out", str(self.live / "fullchain.pem"),
                        "-days", "2", "-subj", "/CN=fixture.example",
                        "-addext", "subjectAltName=DNS:fixture.example"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def run_script(self, *args):
        return subprocess.run(["bash", str(SCRIPT), *args], env=self.env,
                              capture_output=True, text=True)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_invalid_domain_never_runs_certbot(self):
        self.assertNotEqual(self.run_script("../bad").returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_dry_run_uses_webroot_and_does_not_install(self):
        result = self.run_script("fixture.example", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        args = self.calls()[0]
        self.assertIn("--webroot", args)
        self.assertIn("--dry-run", args)
        self.assertNotIn("--force-renewal", args)
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_changed_certificate_installed_and_proxies_validated_before_reload(self):
        result = self.run_script("fixture.example")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.dest / "fixture.example.certificate_chain.crt").read_bytes(),
                         (self.live / "fullchain.pem").read_bytes())
        self.assertEqual((self.dest / "fixture.example.private.key").stat().st_mode & 0o777, 0o600)
        commands = self.calls()
        checks = [i for i, c in enumerate(commands) if "nginx" in c and "-t" in c]
        reloads = [i for i, c in enumerate(commands) if "nginx" in c and "reload" in c]
        self.assertEqual(len(checks), 2)
        self.assertEqual(len(reloads), 2)
        self.assertLess(max(checks), min(reloads))

    def test_unchanged_certificate_does_not_reload(self):
        for source, target in [("fullchain.pem", "certificate_chain.crt"), ("privkey.pem", "private.key")]:
            shutil.copyfile(self.live / source, self.dest / ("fixture.example." + target))
        self.assertEqual(self.run_script("fixture.example").returncode, 0)
        self.assertEqual(len(self.calls()), 1)

    def test_failed_certbot_keeps_serving_files_unchanged(self):
        self.env["FAKE_CERTBOT_EXIT"] = "1"
        sentinel = self.dest / "fixture.example.certificate_chain.crt"
        sentinel.write_text("original")
        self.assertNotEqual(self.run_script("fixture.example").returncode, 0)
        self.assertEqual(sentinel.read_text(), "original")
        self.assertEqual(len(self.calls()), 1)

    def test_mismatched_private_key_is_not_installed(self):
        (self.live / "privkey.pem").write_text("invalid fixture key")
        self.assertNotEqual(self.run_script("fixture.example").returncode, 0)
        self.assertEqual(list(self.dest.iterdir()), [])
