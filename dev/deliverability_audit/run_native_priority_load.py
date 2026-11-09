#!/usr/bin/env python3
"""Actual send-lists/native executable/SMTP contention; no public network or mail."""
import base64
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import msgpack
import run_velocity_service as fixture


class SlowSMTP(fixture.socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(30)
        self.wfile.write(b"220 fixture ESMTP\r\n")
        recipient = None
        while True:
            line = self.rfile.readline()
            if not line:
                return
            command = line.decode().strip()
            if command.startswith("EHLO"):
                reply = b"250 fixture\r\n"
            elif command.startswith("MAIL FROM:"):
                reply = b"250 sender\r\n"
            elif command.startswith("RCPT TO:"):
                recipient = command[8:].strip("<>")
                reply = b"250 recipient\r\n"
            elif command == "DATA":
                self.wfile.write(b"354 continue\r\n")
                parts = []
                while True:
                    part = self.rfile.readline()
                    if not part:
                        return
                    if part == b".\r\n":
                        break
                    parts.append(part[1:] if part.startswith(b"..") else part)
                time.sleep(.01)
                raw = b"".join(parts)
                parsed = BytesParser(policy=policy.default).parsebytes(raw)
                assert parseaddr(parsed["To"])[1] == recipient
                assert str(parsed["Subject"]) == "Isolated SMTP priority load"
                with fixture.lock:
                    if recipient in received:
                        raise AssertionError("Duplicate SMTP delivery")
                    received[recipient] = time.monotonic()
                    order.append(recipient)
                reply = b"250 accepted\r\n"
            elif command == "QUIT":
                self.wfile.write(b"221 bye\r\n")
                return
            else:
                reply = b"250 ok\r\n"
            self.wfile.write(reply)


final_check=lambda:None
submit_command=lambda command:fixture.request("http://127.0.0.1:81/send-lists",command)
received = {}
order = []


def main():
    if os.environ.get("EDCOM_ISOLATED_VELOCITY_FIXTURE") != "1":
        raise SystemExit("Explicit isolated fixture opt-in required")
    if any(row.split()[1] == "00000000" for row in Path("/proc/net/route").read_text().splitlines()[1:]):
        raise SystemExit("Requires Docker network none")
    for name in ("conf", "mail", "logs"):
        if list(Path("/" + name).iterdir()) and not (name=="logs" and os.environ.get("EDCOM_REAL_COUPLED_FIXTURE")=="1"):
            raise SystemExit("Empty disposable tmpfs directories required")
    Path("/conf/mta.conf").write_text("Platform URL: http://127.0.0.1:18000\nManagement IP: 127.0.0.1\nTLS Enabled: false\nMTA Password: " + fixture.KEY + "\n")
    Path("/conf/ipaddresses").write_text("127.0.0.2\n")
    Path("/conf/receiving_domains").write_text("sender.fixture.invalid\n")
    Path("/etc/resolv.conf").write_text("nameserver 127.0.0.1\noptions timeout:1 attempts:1\n")
    servers = [
        fixture.ThreadingHTTPServer(("127.0.0.1", 18000), fixture.API),
        fixture.SMTPServer(("127.0.0.3", 25), SlowSMTP),
        fixture.DNSserver(("127.0.0.1", 53), fixture.DNS),
    ]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    trace = open("/logs/priority-native.log", "wb")
    process = subprocess.Popen([sys.argv[1]], stdout=trace, stderr=trace)
    def wait(check, timeout=120):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            assert process.poll() is None, "Native sender exited"
            with fixture.lock:
                if check():
                    return
            time.sleep(.01)
        raise AssertionError("Native fixture timed out")
    try:
        def ready():
            try:
                with socket.create_connection(("127.0.0.1", 81), timeout=.1):
                    return True
            except OSError:
                return False
        wait(ready, 15)
        domains = {"127.0.0.2": {"domain": "sender.fixture.invalid", "linkdomain": "127.0.0.2"}}
        settings = {"accesskey": fixture.KEY, "unsubscribe_key": "11" * 32,
                    "sinkid": "fixture-sink", "allips": ["127.0.0.2"], "allsinks": ["fixture-sink"],
                    "ipdomains": domains, "mtasettings": {"fixture": {"numconns": 1,
                    "retryfor": 1, "sendsperconn": 1000, "deferwaitsecs": [1], "connerrwaitsecs": [1],
                    "ipsettings": {"allips": True, "captime": "2026-11-06T00:00:00Z"}}}}
        restart=os.environ.get("EDCOM_PRIORITY_RESTART")=="1"
        def class_telemetry(label,empty=False):
            if os.environ.get('EDCOM_FIXTURE_TELEMETRY_CLASSES')!='1':return
            assert restart,'Class telemetry rehearsal requires held restart mode'
            import urllib.request
            from api.native_telemetry import validate
            deadline=time.monotonic()+60
            while time.monotonic()<deadline:
                request=urllib.request.Request('http://127.0.0.1:81/telemetry',headers={'Authorization':'Bearer '+fixture.KEY})
                with urllib.request.urlopen(request,timeout=5) as response:raw=response.read(16385)
                value=validate(raw)
                parts=value['campaigns']['classes'];waits=value['connection_waits']
                want_bulk,want_urgent=(0,0) if empty else (32,18)
                if value['complete'] and parts['bulk']['spools']==want_bulk and parts['transactional']['spools']==want_urgent and waits['bulk']['waiting']==want_bulk and waits['transactional']['waiting']==want_urgent:
                    break
                time.sleep(.2)
            else:raise AssertionError('Actual connection-wait counters did not match held/empty fixture requests')
            assert parts['unclassified']['spools']==0
            if not empty:
                assert parts['bulk']['oldest_age_seconds'] is not None and parts['transactional']['oldest_age_seconds'] is not None
                assert waits['bulk']['oldest_age_seconds'] is not None and waits['transactional']['oldest_age_seconds'] is not None
            else:assert waits['transactional']['oldest_age_seconds'] is None
            assert fixture.KEY not in raw.decode() and 'recipient.fixture.invalid' not in raw.decode()
            Path('/results/edcom-native-classes-'+label+'.json').write_text(json.dumps(value))
        if restart:settings["ippauses"]=[{"settingsid":"fixture","domaingroupid":"recipient.fixture.invalid","ip":"127.0.0.2","discard":False}]
        fixture.request("http://127.0.0.1:81/settings", settings)
        expected = set()
        def send(sendid, recipients, delivery_class):
            data = io.BytesIO()
            msgpack.pack(["Email"], data)
            for recipient in recipients:
                msgpack.pack({0: recipient}, data)
                if recipient!=os.environ.get('EDCOM_PRIORITY_BLOCKED_RECIPIENT'):expected.add(recipient)
            command = {"accesskey": fixture.KEY, "id": "fixture-send", "sendid": sendid,
                       "settingsid": "fixture", "deliveryclass": delivery_class,
                       "domaincounts": {"recipient.fixture.invalid": len(recipients)},
                       "listdata": base64.b64encode(data.getvalue()).decode(),
                       "from": "sender@sender.fixture.invalid", "returnpath": "bounce@sender.fixture.invalid",
                       "subject": "Isolated SMTP priority load", "bodydomain": "127.0.0.2",
                       "template": "<p>Isolated full native priority fixture</p>"}
            assert submit_command(command)[0] == 200
        for batch in range(32):
            send("bulk-%d" % batch, ["bulk-%d-%d@recipient.fixture.invalid" % (batch, n) for n in range(20)], "bulk")
        if not restart:wait(lambda: len(received) >= 20)
        injected = {}
        for n in range(17):
            recipient = "urgent-%d@recipient.fixture.invalid" % n
            injected[recipient] = time.monotonic()
            send("urgent-%d" % n, [recipient], "transactional")
        blocked=os.environ.get('EDCOM_PRIORITY_BLOCKED_RECIPIENT')
        if blocked:send('blocked-urgent',[blocked],'transactional')
        if restart:
            expected_spools=32+17+bool(blocked)
            wait(lambda: len(list(Path('/conf').glob('send-*/state.json')))==expected_spools)
            classes={}
            for path in Path('/conf').glob('send-*/state.json'):
                saved=json.loads(path.read_text())
                kind=saved['cmd'].get('deliveryclass')
                classes[kind]=classes.get(kind,0)+1
            assert classes=={'bulk':32,'transactional':17+bool(blocked)},classes
            assert not received and not fixture.admissions,'Pause did not keep SMTP idle'
            class_telemetry('before-restart')
            process.kill();process.wait(timeout=10)
            process=subprocess.Popen([sys.argv[1]],stdout=trace,stderr=trace)
            wait(ready,15)
            assert not received,'Paused queue started SMTP during recovery'
            class_telemetry('after-restart')
            settings['ippauses']=[]
            fixture.request('http://127.0.0.1:81/settings',settings)
        wait(lambda: set(injected).issubset(received))
        with fixture.lock:
            urgent_positions = [order.index(r) for r in injected]
            latencies = sorted(received[r] - started for r, started in injected.items())
            # A bounded share of slots must still go to bulk during the urgent burst.
            segment = order[min(urgent_positions):max(urgent_positions)+1]
            assert any(r.startswith("bulk-") for r in segment), "Bulk starved"
            assert max(urgent_positions) < 320, "Urgent burst waited for most of the bulk send"
            assert latencies[-1] < 4, "Urgent delivery latency exceeded isolated load budget"
        wait(lambda: len(received) == len(expected) and len(fixture.outcomes) == len(expected))
        assert set(received) == expected
        assert all(item["outcome"] == "sent" for item in fixture.outcomes)
        assert len({item["attempt_id"] for item in fixture.outcomes}) == len(expected)
        final_check()
        class_telemetry('drained',empty=True)
        result = {"status": "passed", "actual_native_binary": True, "queued_restart_verified": restart, "actual_send_lists": True,
                  "actual_smtp_data": len(received), "bulk_recipients": 640,
                  "transactional_recipients": 17, "lost": 0, "duplicates": 0,
                  "transactional_latency_p50_seconds": round(latencies[len(latencies)//2], 3),
                  "transactional_latency_p95_seconds": round(latencies[int(len(latencies)*.95)], 3),
                  "last_transactional_position": max(urgent_positions),
                  "bulk_progress_during_transactional_burst": True,
                  "admission_service": "real EDCOM HTTP and PostgreSQL" if os.environ.get("EDCOM_REAL_COUPLED_FIXTURE")=="1" else "controlled HTTP fixture", "public_egress": False}
        Path("/results/edcom-native-priority-load.json").write_text(json.dumps(result) + "\n")
        print(json.dumps(result), flush=True)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)
        for server in servers:
            server.shutdown()
            server.server_close()
        trace.close()
        Path("/results/edcom-native-priority-load.log").write_bytes(Path("/logs/priority-native.log").read_bytes())


if __name__ == "__main__":
    main()
