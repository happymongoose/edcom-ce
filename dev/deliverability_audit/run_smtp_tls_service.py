#!/usr/bin/env python3
"""Exact Velocity binary STARTTLS/hot-renewal acceptance on an isolated network."""
import hashlib
import json
import os
from pathlib import Path
import smtplib
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import run_velocity_service as fixture


def main():
    if os.environ.get("EDCOM_ISOLATED_VELOCITY_FIXTURE") != "1":
        raise SystemExit("Explicit disposable fixture required")
    if any(row.split()[1] == "00000000" for row in Path("/proc/net/route").read_text().splitlines()[1:]):
        raise SystemExit("Public network access must be disabled")
    for name in ("conf", "mail", "logs"):
        if list(Path("/" + name).iterdir()):
            raise SystemExit("Empty disposable tmpfs paths required")
    binary = Path(sys.argv[1])
    hostname = "sender.fixture.invalid"
    Path("/conf/mta.conf").write_text("Platform URL: http://127.0.0.1:18000\nManagement IP: 127.0.0.1\nTLS Enabled: false\nMTA Password: " + fixture.KEY + "\n")
    Path("/conf/ipaddresses").write_text("127.0.0.2\n")
    Path("/conf/receiving_domains").write_text(hostname + "\n")
    bundle = Path("/conf/smtp-certificate.pem")
    def replace(content):
        temporary = bundle.with_suffix(".new")
        temporary.write_bytes(content)
        temporary.chmod(0o600)
        temporary.replace(bundle)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        contents, fingerprints, certificates = [], [], []
        for serial in (101, 102):
            key, cert = root / (str(serial) + ".key"), root / (str(serial) + ".crt")
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-set_serial", str(serial),
                            "-subj", "/CN=" + hostname, "-addext", "subjectAltName=DNS:" + hostname,
                            "-keyout", str(key), "-out", str(cert)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            contents.append(cert.read_bytes() + key.read_bytes())
            certificates.append(cert.read_text())
            fingerprints.append(hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest())
        replace(contents[0])
        server = fixture.ThreadingHTTPServer(("127.0.0.1", 18000), fixture.API)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with Path("/logs/exact-smtp-tls.log").open("wb") as trace:
            process = subprocess.Popen([str(binary)], stdout=trace, stderr=trace)
            try:
                deadline = time.monotonic() + 20
                while True:
                    assert process.poll() is None, "Candidate exited"
                    try:
                        with socket.create_connection(("127.0.0.1", 81), timeout=.2):
                            break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise AssertionError("Candidate management startup timed out")
                        time.sleep(.1)
                settings = {"accesskey": fixture.KEY, "sinkid": "fixture-sink", "allips": ["127.0.0.2"],
                            "allsinks": ["fixture-sink"], "unsubscribe_key": "11" * 32,
                            "ipdomains": {"127.0.0.2": {"domain": hostname, "linkdomain": "127.0.0.2"}},
                            "mtasettings": {"fixture": {"numconns": 1, "retryfor": 1, "sendsperconn": 10,
                              "deferwaitsecs": [1], "connerrwaitsecs": [1], "ipsettings": {"allips": True, "captime": "2026-11-08T00:00:00Z"}}}}
                assert fixture.request("http://127.0.0.1:81/settings", settings)[0] == 200
                def connect(version, name=hostname):
                    context = ssl.create_default_context(cadata="".join(certificates))
                    context.minimum_version = version
                    context.maximum_version = version
                    client = smtplib.SMTP(timeout=5)
                    client.connect("127.0.0.2", 25)
                    client._host = name
                    client.ehlo()
                    assert client.has_extn("starttls") and not client.has_extn("auth")
                    try:
                        client.starttls(context=context)
                        client.ehlo()
                        assert not client.has_extn("auth")
                        return hashlib.sha256(client.sock.getpeercert(binary_form=True)).hexdigest()
                    finally:
                        client.close()
                deadline = time.monotonic() + 10
                while True:
                    try:
                        first = connect(ssl.TLSVersion.TLSv1_2)
                        break
                    except (ConnectionRefusedError, AssertionError):
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(.1)
                assert first == fingerprints[0]
                replace(contents[1])
                second = connect(ssl.TLSVersion.TLSv1_3)
                assert second == fingerprints[1] and second != first
                replace(b"owned invalid certificate fixture")
                try:
                    connect(ssl.TLSVersion.TLSv1_2)
                except ssl.SSLError:
                    pass
                else:
                    raise AssertionError("Invalid replacement certificate was silently accepted")
                replace(contents[1])
                assert connect(ssl.TLSVersion.TLSv1_2) == fingerprints[1]
                try:
                    connect(ssl.TLSVersion.TLSv1_2, "foreign.fixture.invalid")
                except ssl.SSLError:
                    pass
                else:
                    raise AssertionError("Uncovered hostname accepted")
                assert process.poll() is None
                result = {"status": "passed", "exact_binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                          "public_egress": False, "smtp_tls12": True, "smtp_tls13": True,
                          "renewal_without_restart": True, "invalid_replacement_fails_closed": True,
                          "valid_replacement_recovers": True, "foreign_hostname_rejected": True,
                          "smtp_auth_not_added": True, "messages_sent": 0}
                Path("/results/exact-smtp-tls.json").write_text(json.dumps(result, indent=2))
                print(json.dumps(result), flush=True)
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                server.shutdown()


if __name__ == "__main__":
    main()
