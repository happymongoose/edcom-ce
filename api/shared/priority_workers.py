"""Reserve one of two worker slots for transactional orchestration.

Run only after the transactional consumer has been staged and queue routing is
enabled. SIGTERM asks both Celery parents to finish active work; no queue purge,
task revocation or forced child kill is performed here.
"""
import os
import signal
import subprocess
import sys
import time


def worker_commands():
    base = [sys.executable, "-m", "celery", "-A", "api.app.tasks", "worker",
            "--loglevel=INFO", "--concurrency=1", "--without-gossip", "--without-mingle"]
    return [
        base + ["--hostname=edcom-bulk@%h", "--queues=celery,interactive"],
        base + ["--hostname=edcom-transactional@%h", "--queues=transactional"],
    ]


def supervise(commands, poll_interval=0.2):
    children = []
    stopping = False
    failed = False
    notified = set()

    def stop(signum, frame):
        nonlocal stopping
        stopping = True

    previous = {sig: signal.signal(sig, stop) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        for command in commands:
            if stopping:
                break
            children.append(subprocess.Popen(command))
        while children:
            for child in children:
                if child.poll() is not None and not stopping:
                    # Even an unsolicited clean exit loses reserved capacity.
                    failed = True
                    stopping = True
            if stopping:
                for child in children:
                    if child.poll() is None and child.pid not in notified:
                        child.send_signal(signal.SIGTERM)
                        notified.add(child.pid)
            if all(child.poll() is not None for child in children):
                break
            time.sleep(poll_interval)
        return 1 if failed else 0
    finally:
        # Startup failure also requests warm shutdown of already started workers.
        for child in children:
            if child.poll() is None and child.pid not in notified:
                child.send_signal(signal.SIGTERM)
        for child in children:
            child.wait()
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def main():
    if os.environ.get("transactional_task_queue", "").lower() not in ("true", "1"):
        raise RuntimeError("Reserved workers require transactional queue routing")
    return supervise(worker_commands())


if __name__ == "__main__":
    raise SystemExit(main())
