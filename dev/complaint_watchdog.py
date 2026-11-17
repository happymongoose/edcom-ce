#!/usr/bin/env python3
"""Independent, read-only pipeline probes and quiet Postmark email alerts.

Run by systemd on EDCOM. --probe is the only permitted Native SSH command.
No received message, contact identity, SMTP credential or token is reported.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import smtplib
import ssl
import stat
import subprocess
import tempfile
import time
from datetime import datetime
from email.message import EmailMessage

STATE = Path('/var/lib/edcom-complaint-watchdog/state.json')
CONFIG = Path('/etc/edcom-complaint-watchdog.json')
MAX_SCAN = 10000


def read_json(path, limit=65536, private=False):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit or (private and info.st_mode & 0o077):
            raise ValueError('Unsafe JSON file')
        raw = os.read(fd, limit + 1)
        if len(raw) > limit:
            raise ValueError('Oversize JSON file')
        return json.loads(raw)
    finally:
        os.close(fd)


def write_state(path, value):
    raw = json.dumps(value, sort_keys=True, allow_nan=False).encode()
    fd, name = tempfile.mkstemp(prefix='.watchdog-', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, 'wb') as target:
            target.write(raw)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def run(args, stdin=None):
    completed = subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=20, check=True)
    if len(completed.stdout) > 65536:
        raise ValueError('Oversize command response')
    return completed.stdout


def config(path):
    doc = read_json(path, private=True)
    if type(doc.get('format')) is not int or doc['format'] != 1 or doc.get('role') not in ('edcom', 'native'):
        raise ValueError('Invalid role')
    if not re.fullmatch('[0-9a-f]{64}', doc.get('machine_id', '')):
        raise ValueError('Invalid machine identity')
    peer = doc['peer']
    if not re.fullmatch(r'[0-9.]{7,15}', peer['host']) or not re.fullmatch('[0-9a-f]{64}', peer['machine_id']):
        raise ValueError('Invalid peer')
    for name in ('identity', 'known_hosts'):
        if peer[name] != '/etc/edcom-complaint-watchdog/' + name:
            raise ValueError('Unexpected SSH path')
    smtp = doc['smtp']
    if smtp['stream'] != 'outbound' or smtp['to'] != 'simon@happymongoose.co.uk':
        raise ValueError('Unexpected alert destination or stream')
    for field in ('from', 'to'):
        if not re.fullmatch(r'[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+', smtp[field]):
            raise ValueError('Invalid alert address')
    return doc


def native_trust_configured(path):
    # Native's mta.conf is YAML. Read only this root-level list, accepting the
    # block form and the JSON-compatible inline form written by management.
    # Unsupported syntax fails the probe rather than inventing a trust result.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 2 * 1024 * 1024:
            raise ValueError('Unsafe native configuration')
        raw = os.read(fd, 2 * 1024 * 1024 + 1).decode()
    finally:
        os.close(fd)
    lines = raw.splitlines()
    for i, line in enumerate(lines):
        if not line.startswith('Feedback Trusted DKIM Domains:'):
            continue
        value = line.split(':', 1)[1].strip()
        if value:
            domains = json.loads(value)
        else:
            domains = []
            for next_line in lines[i + 1:]:
                if not next_line.strip() or next_line.lstrip().startswith('#'):
                    continue
                if not next_line.lstrip().startswith('- '):
                    break
                domains.append(next_line.strip()[2:].strip().strip('\"\''))
        if not isinstance(domains, list) or any(not isinstance(d, str) or not re.fullmatch(r'[a-zA-Z0-9.-]+', d) for d in domains):
            raise ValueError('Unsupported native trust configuration')
        return bool(domains)
    return False


def native_probe(now):
    data = json.loads(run(['docker', 'inspect', '--format', '{{json .State}}', 'edcom-velocity']))
    problems = []
    if not data['Running'] or data['Paused'] or data['Restarting']:
        return ['native.sender_unavailable']
    mounts = json.loads(run(['docker', 'inspect', '--format', '{{json .Mounts}}', 'edcom-velocity']))
    roots = [Path(m['Source']) for m in mounts if m['Destination'] == '/conf' and m['Type'] == 'bind']
    if len(roots) != 1 or roots[0].is_symlink() or not roots[0].is_absolute():
        raise ValueError('Unknown native configuration mount')
    root = roots[0]
    if not native_trust_configured(root / 'mta.conf'):
        problems.append('native.provider_trust_not_configured')
    state = read_json(root / 'globalState.json', limit=8 * 1024 * 1024)
    for mta in state.get('mtas', {}).values():
        for limits in mta.get('iplimits', {}).values():
            if str(limits.get('defermatch', '')).lower() != 's775':
                continue
            until = datetime.fromisoformat(limits['deferuntil'].replace('Z', '+00:00')).timestamp()
            if until > now:
                problems.append('native.microsoft_s775_backoff')
    feedback = root / 'feedback-v1'
    scanned = 0
    for part in ('held', 'records', 'batches'):
        directory = feedback / part
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError('Missing or unsafe feedback directory')
        with os.scandir(directory) as entries:
            for entry in entries:
                scanned += 1
                if scanned > MAX_SCAN:
                    raise ValueError('Feedback scan limit reached')
                if not entry.name.endswith('.json'):
                    continue
                if not entry.is_file(follow_symlinks=False):
                    raise ValueError('Unsafe feedback entry')
                age = now - entry.stat(follow_symlinks=False).st_mtime
                if part == 'held' and entry.name.startswith('complaint-'):
                    problems.append('native.complaint_held')
                elif part == 'held':
                    problem = held_feedback_problem(Path(entry.path))
                    if problem:
                        problems.append(problem)
                elif part != 'held' and age > 900:
                    # All-feedback backlog can strand complaints before they are classified.
                    problems.append('native.feedback_backlog')
    return sorted(set(problems))


def held_feedback_problem(path):
    # A complaint can also be quarantined after becoming an outbox record or
    # batch. Never call an unreadable/corrupt held record healthy, since its
    # event type cannot then be established. Raw .eml files are never opened.
    try:
        payload = read_json(path, limit=2 * 1024 * 1024)
    except (OSError, ValueError, UnicodeError):
        return 'native.feedback_held_unclassified'
    if isinstance(payload, dict):
        events = payload.get('events', [])
        other = payload.get('statevents', [])
        if not isinstance(events, list) or not isinstance(other, list):
            return 'native.feedback_held_unclassified'
        events = events + other + ([payload['event']] if 'event' in payload else [])
    else:
        events = payload
    if not isinstance(events, list) or not 1 <= len(events) <= 1024 or any(not isinstance(e, dict) or not isinstance(e.get('t'), str) for e in events):
        return 'native.feedback_held_unclassified'
    return 'native.complaint_held' if any(e['t'] == 'complaint' for e in events) else None


COMPLAINT_SQL = """BEGIN READ ONLY;
SET LOCAL statement_timeout='8s';
SELECT json_build_object(
 'held',count(*) FILTER (WHERE status='held'),
 'stale',count(*) FILTER (WHERE status IN ('pending','processing') AND created_at < now()-interval '15 minutes'))
FROM native_feedback_batches
WHERE payload @> '{"events":[{"t":"complaint"}]}'::jsonb
   OR payload @> '{"statevents":[{"t":"complaint"}]}'::jsonb;
ROLLBACK;
"""


def edcom_probe():
    # Direct local DB, no API, pool, scheduler or application worker dependency.
    raw = run(['docker', 'exec', '-i', 'edcom-destination-database', 'sh', '-c',
               'exec psql -X -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'], COMPLAINT_SQL)
    counts = json.loads(raw.strip())
    return ([ 'edcom.complaint_held' ] if counts['held'] else []) + ([ 'edcom.complaint_backlog' ] if counts['stale'] else [])


def probe(doc, now, state_path=STATE):
    machine = hashlib.sha256(Path('/etc/machine-id').read_text().strip().encode()).hexdigest()
    if machine != doc['machine_id']:
        raise ValueError('Machine identity changed')
    try:
        state = read_json(state_path, private=True)
    except FileNotFoundError:
        state = {}
    try:
        problems = native_probe(now) if doc['role'] == 'native' else edcom_probe()
    except Exception:
        problems = [doc['role'] + '.probe_failed']
    return {'format': 1, 'role': doc['role'], 'machine_id': machine, 'observed_at': now,
            'finished_at': state.get('finished_at', 0), 'mail_failed': bool(state.get('mail_failed')),
            'problems': problems}


def peer_probe(doc, now):
    peer = doc['peer']
    raw = run(['ssh', '-F', '/dev/null', '-T', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8',
               '-o', 'StrictHostKeyChecking=yes', '-o', 'IdentitiesOnly=yes',
               '-o', 'UserKnownHostsFile=' + peer['known_hosts'], '-i', peer['identity'], 'root@' + peer['host']])
    value = json.loads(raw)
    if (value['format'] != 1 or value['machine_id'] != peer['machine_id']
            or value['role'] != ('native' if doc['role'] == 'edcom' else 'edcom')
            or not -60 <= now - value['observed_at'] <= 60
            or not isinstance(value['problems'], list)
            or any(not isinstance(p, str) or not re.fullmatch(r'(native|edcom)\.[a-z][a-z0-9_]{0,63}', p) for p in value['problems'])):
        raise ValueError('Invalid peer response')
    problems = []
    if peer.get('monitor_required', False) and not -60 <= now - value['finished_at'] <= 900:
        problems.append('peer.monitor_stale')
    if peer.get('monitor_required', False) and value['mail_failed']:
        problems.append('peer.alert_email_failed')
    if doc['role'] == 'edcom':
        problems += value['problems']
    return problems


def transition(previous, problems, now):
    """Two observations confirm changes; daily reminders for unchanged incidents."""
    key = sorted(set(problems))
    candidate = previous.get('candidate') == key
    streak = previous.get('streak', 0) + 1 if candidate else 1
    active = previous.get('active', [])
    state = dict(previous, candidate=key, streak=streak, finished_at=now)
    sent = previous.get('sent_at', [previous['notified_at']] if previous.get('notified_at') else [])
    sent = [timestamp for timestamp in sent if 0 <= now - timestamp < 86400]
    state['sent_at'] = sent
    if streak < 2:
        return state, None
    due = key != active or (key and now - previous.get('notified_at', 0) >= 86400)
    # Avoid notification storms on flapping changes, without discarding state.
    if due and len(sent) < 4 and now - previous.get('notified_at', 0) >= 900:
        return state, {'problems': key, 'recovery': not key, 'previous': active}
    return state, None


def email(doc, notice):
    settings = doc['smtp']
    message = EmailMessage()
    message['From'] = settings['from']
    message['To'] = settings['to']
    message['Subject'] = 'EDCOM complaint monitoring: ' + ('recovered' if notice['recovery'] else 'attention needed')
    message['X-PM-Message-Stream'] = settings['stream']
    labels = {
        'native.provider_trust_not_configured': 'Provider complaint signing domains are not configured; incoming reports require review.',
        'native.complaint_held': 'Incoming complaint reports are retained for review instead of automatic processing.',
        'native.feedback_backlog': 'Native delivery feedback has been queued for more than 15 minutes.',
        'native.feedback_held_unclassified': 'Native has unreadable or unclassified held feedback; complaint processing cannot be confirmed.',
        'native.microsoft_s775_backoff': 'Microsoft is explicitly rate limiting mail with S775; Native is backing off.',
        'native.sender_unavailable': 'The Native sender container is unavailable.',
        'native.probe_failed': 'Native complaint/backlog checks could not be completed.',
        'edcom.complaint_held': 'EDCOM has complaint receipts held for reconciliation.',
        'edcom.complaint_backlog': 'EDCOM complaint processing has been pending for more than 15 minutes.',
        'edcom.probe_failed': 'The EDCOM database complaint checks could not be completed.',
        'peer.unreachable_or_invalid': 'The Native read-only probe is unreachable or failed identity/freshness validation.',
        'peer.monitor_stale': 'The peer monitor has stopped completing checks.',
        'peer.alert_email_failed': 'The peer monitor could not submit its alert email.',
    }
    message.set_content('Independent monitor on ' + doc['role'] + '.\n\n' +
                        ('The previously reported checks have recovered.' if notice['recovery'] else
                         'Checks requiring attention:\n' + '\n'.join('- ' + labels.get(p, p) for p in notice['problems'])) +
                        '\n\nNo routine success emails. Unchanged problems are reminded at most daily; '
                        'all alerts are capped at four emails per rolling day.\n'
                        'A healthy probe does not establish genuine provider report compatibility.\n')
    with smtplib.SMTP('smtp.postmarkapp.com', 587, timeout=15) as smtp:
        smtp.ehlo()
        smtp.starttls(context=ssl.create_default_context())
        smtp.ehlo()
        smtp.login(settings['username'], settings['password'])
        refused = smtp.send_message(message)
        if refused:
            raise ValueError('Alert recipient refused')


def check(doc, now, state_path=STATE, sender=email):
    try:
        previous = read_json(state_path, private=True)
    except FileNotFoundError:
        previous = {}
    local = probe(doc, now, state_path)
    problems = local['problems'] if doc['role'] == 'edcom' else []
    try:
        problems += peer_probe(doc, now)
    except Exception:
        problems.append('peer.unreachable_or_invalid')
    state, notice = transition(previous, problems, now)
    if notice:
        try:
            sender(doc, notice)
        except Exception:
            state['mail_failed'] = True
        else:
            state.update(active=notice['problems'], notified_at=now, mail_failed=False,
                         sent_at=state['sent_at'] + [now])
    write_state(state_path, state)
    print('Complaint watchdog check completed; alert submission ' + ('failed' if state.get('mail_failed') else 'healthy'))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--probe', action='store_true')
    args = parser.parse_args()
    try:
        doc = config(CONFIG)
        if args.probe:
            print(json.dumps(probe(doc, time.time()), allow_nan=False))
        else:
            with open(STATE.parent / 'lock', 'a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                check(doc, time.time())
        return 0
    except Exception:
        print('Complaint watchdog failed; inspect private configuration and service health')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
