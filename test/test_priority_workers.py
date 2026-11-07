import importlib.util
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest


class TestPriorityWorkerSupervisor(unittest.TestCase):
    def test_reserved_capacity_commands(self):
        from api.shared.priority_workers import worker_commands
        commands = worker_commands()
        self.assertEqual(len(commands), 2)
        self.assertTrue(all("--concurrency=1" in c for c in commands))
        self.assertEqual([next(a for a in c if a.startswith("--queues=")) for c in commands],
                         ["--queues=celery,interactive", "--queues=transactional"])
        self.assertEqual(len({next(a for a in c if a.startswith("--hostname=")) for c in commands}), 2)

    def run_supervisor(self, fail=False):
        source = Path(__file__).resolve().parents[1] / "api/shared/priority_workers.py"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            child = root / "child.py"
            child.write_text("""import os,signal,sys,time
from pathlib import Path
root=Path(sys.argv[1]);name=sys.argv[2]
def stop(*args):
 (root/(name+'.stopped')).write_text('warm')
 raise SystemExit(0)
signal.signal(signal.SIGTERM,stop)
(root/(name+'.ready')).write_text(str(os.getpid()))
while True:
 if name=='b' and (root/'fail').exists():raise SystemExit(7)
 time.sleep(.01)
""")
            driver = root / "driver.py"
            driver.write_text("""import importlib.util,sys
spec=importlib.util.spec_from_file_location('supervisor',sys.argv[1])
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
raise SystemExit(module.supervise([[sys.executable,sys.argv[2],sys.argv[3],n] for n in ('a','b')],.01))
""")
            process = subprocess.Popen([sys.executable, str(driver), str(source), str(child), str(root)])
            try:
                deadline = time.monotonic() + 10
                while not all((root / (n + ".ready")).exists() for n in ("a", "b")):
                    self.assertIsNone(process.poll(), "supervisor exited before ready")
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.01)
                if fail:
                    (root / "fail").touch()
                else:
                    process.send_signal(signal.SIGTERM)
                self.assertEqual(process.wait(timeout=10), 1 if fail else 0)
                self.assertEqual((root / "a.stopped").read_text(), "warm")
                if not fail:
                    self.assertEqual((root / "b.stopped").read_text(), "warm")
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)

    def test_warm_shutdown_reaches_both_children(self):
        self.run_supervisor()

    def test_unexpected_exit_stops_peer_and_fails_container(self):
        self.run_supervisor(fail=True)
