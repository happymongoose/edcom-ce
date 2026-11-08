#!/usr/bin/env python3
"""Renew Velocity's inbound SMTP certificate without restarting mail delivery."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import smtplib
import ssl
import stat
import subprocess
import tempfile

ORIGINAL = Path('/root/velocity-install')
RELEASES = Path('/root/velocity-releases')
LINEAGES = Path('/etc/letsencrypt/live')
RENEWALS = Path('/etc/letsencrypt/renewal')
CERTBOT_CLI = Path('/etc/letsencrypt/cli.ini')
NAME = 'edcom-velocity'
BUNDLE = 'smtp-certificate.pem'
MAX_BUNDLE = 1024 * 1024


def run(*args):
    return subprocess.check_output(args, stderr=subprocess.PIPE, timeout=180)


def inspect_native():
    return json.loads(run('docker', 'inspect', NAME))[0]


def active_base(item, original=ORIGINAL, releases=RELEASES):
    mounts = {m['Destination']: m for m in item.get('Mounts', [])}
    base = Path(mounts.get('/conf', {}).get('Source', '/invalid')).parent
    if not item['State']['Running'] or item['HostConfig']['NetworkMode'] != 'host' or base.is_symlink() or base.resolve() != base:
        raise ValueError('Unexpected active sender')
    for name in ('conf', 'mail', 'logs'):
        m = mounts.get('/' + name, {})
        path = base / name
        if m.get('Source') != str(path) or m.get('Type') != 'bind' or not m.get('RW') or path.is_symlink() or path.resolve() != path:
            raise ValueError('Unexpected sender persistent mount')
    current, seen = base, set()
    while current != original:
        if current.parent != releases or current.is_symlink() or current.resolve() != current or current in seen or len(seen) >= 32:
            raise ValueError('Invalid sender recovery chain')
        seen.add(current)
        marker = current / 'RELEASE.json'
        if marker.is_symlink():
            raise ValueError('Invalid sender release marker')
        journal = json.loads(marker.read_text())
        if journal.get('new_install') != str(current) or not re.fullmatch(r'sha256:[a-f0-9]{64}', journal.get('candidate', '')) or (current == base and journal['candidate'] != item['Image']):
            raise ValueError('Sender release identity changed')
        previous = journal.get('original_install')
        if not isinstance(previous, str):
            raise ValueError('Invalid sender recovery parent')
        current = Path(previous)
    return base


def load_config(path):
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077 or metadata.st_uid != 0 or metadata.st_size > 16384:
        raise ValueError('Use a private root-owned regular configuration file')
    value = json.loads(path.read_text())
    if set(value) != {'version', 'domains', 'address'} or type(value['version']) is not int or value['version'] != 1:
        raise ValueError('Unknown SMTP certificate configuration')
    domains = value['domains']
    if not isinstance(domains, list) or not 1 <= len(domains) <= 20 or any(not isinstance(d, str) for d in domains) or len(set(domains)) != len(domains):
        raise ValueError('Choose distinct SMTP certificate names')
    pattern = r'(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?'
    if any(not isinstance(d, str) or not re.fullmatch(pattern, d) for d in domains):
        raise ValueError('Invalid SMTP certificate name')
    address = ipaddress.ip_address(value['address'])
    if address.is_unspecified or address.is_multicast:
        raise ValueError('Invalid SMTP probe address')
    return value


def no_hooks(domain):
    for path in (RENEWALS / (domain + '.conf'), CERTBOT_CLI):
        if path.exists() and re.search(r'^\s*(?:renew|deploy|pre|post)[_-]hook\s*=\s*\S', path.read_text(), re.M):
            raise ValueError('Review existing Certbot hooks before SMTP renewal')


def validate_pair(cert, key, domains, ca_file=None):
    if not 0 < cert.stat().st_size <= MAX_BUNDLE or not 0 < key.stat().st_size <= MAX_BUNDLE:
        raise ValueError('Invalid certificate source size')
    for domain in domains:
        args = ['openssl', 'verify', '-untrusted', str(cert), '-verify_hostname', domain]
        if ca_file is not None:
            args += ['-CAfile', str(ca_file)]
        run(*args, str(cert))
    run('openssl', 'x509', '-in', str(cert), '-noout', '-checkend', '0')
    if run('openssl', 'x509', '-in', str(cert), '-pubkey', '-noout') != run('openssl', 'pkey', '-in', str(key), '-pubout'):
        raise ValueError('Certificate and private key differ')
    return hashlib.sha256(run('openssl', 'x509', '-in', str(cert), '-outform', 'DER')).hexdigest()


def atomic_write(path, content, mode=0o600):
    fd, temporary = tempfile.mkstemp(prefix='.smtp-certificate-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def existing_bundle(path):
    if not path.exists() and not path.is_symlink():
        return None
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077 or metadata.st_size > MAX_BUNDLE:
        raise ValueError('Existing SMTP bundle is not a bounded private regular file')
    return path.read_bytes(), stat.S_IMODE(metadata.st_mode)


def probe(domain, address):
    with smtplib.SMTP(timeout=5) as client:
        client.connect(address, 25)
        client._host = domain
        client.ehlo()
        if not client.has_extn('starttls'):
            raise ValueError('Public SMTP does not offer STARTTLS')
        client.starttls(context=ssl.create_default_context())
        peer = client.sock.getpeercert()
        return {
            'domain': domain,
            'certificate_sha256': hashlib.sha256(client.sock.getpeercert(binary_form=True)).hexdigest(),
            'remaining_days': int((ssl.cert_time_to_seconds(peer['notAfter']) - datetime.now(timezone.utc).timestamp()) / 86400),
            'hostname_and_public_chain_verified': True,
        }


def perform(settings, item, base, deploy_only=False, dry_run=False, stage_only=False):
    domain = settings['domains'][0]
    lineage = LINEAGES / domain
    cert, key = lineage / 'fullchain.pem', lineage / 'privkey.pem'
    target = base / 'conf' / BUNDLE
    before_bundle = existing_bundle(target)
    if not cert.is_file() or not key.is_file():
        raise ValueError('Issue and review the SMTP certificate before enabling renewal')
    if not deploy_only:
        no_hooks(domain)
        before_sources = (cert.read_bytes(), key.read_bytes())
        args = ['certbot', 'renew', '--cert-name', domain, '--webroot',
                '--webroot-path', str(base / 'conf/letsencrypt-challenge'),
                '--non-interactive', '--no-random-sleep-on-renew', '--no-directory-hooks']
        if dry_run:
            args.append('--dry-run')
        run(*args)
        if dry_run:
            if before_sources != (cert.read_bytes(), key.read_bytes()) or before_bundle != existing_bundle(target):
                raise ValueError('Dry run changed serving certificate files')
            return {'status': 'smtp_certificate_renewal_dry_run_passed', 'serving_files_changed': False}
    expected = validate_pair(cert, key, settings['domains'])
    content = cert.read_bytes().rstrip() + b'\n' + key.read_bytes().rstrip() + b'\n'
    if len(content) > MAX_BUNDLE:
        raise ValueError('Combined SMTP certificate bundle is too large')
    current = inspect_native()
    if current['Id'] != item['Id'] or active_base(current) != base:
        raise ValueError('Active sender changed during certificate renewal')
    changed = before_bundle is None or before_bundle[0] != content
    try:
        if changed:
            atomic_write(target, content)
        else:
            target.chmod(0o600)
        checks = [] if stage_only else [probe(d, settings['address']) for d in settings['domains']]
        if any(row['certificate_sha256'] != expected or row['remaining_days'] < 0 for row in checks):
            raise ValueError('Public SMTP did not load the expected renewed certificate')
    except BaseException:
        if changed:
            if before_bundle is None:
                if existing_bundle(target) and target.read_bytes() == content:
                    target.unlink()
            else:
                atomic_write(target, before_bundle[0], before_bundle[1])
        raise
    return {
        'status': 'smtp_certificate_staged_activation_pending' if stage_only else 'smtp_certificate_verified',
        'serving_files_changed': changed,
        'sender_restarted': False,
        'certificate_sha256': expected,
        'domains': settings['domains'],
        'checks': checks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--deploy-only', action='store_true')
    mode.add_argument('--dry-run', action='store_true')
    parser.add_argument('--stage-only', action='store_true')
    args = parser.parse_args()
    if os.geteuid() != 0 or (args.stage_only and not args.deploy_only):
        parser.error('Run as root; staging requires deploy-only')
    os.umask(0o077)
    base = None
    try:
        settings = load_config(args.config)
        with ExitStack() as stack:
            for path in ('/var/lock/edcom-velocity-release.lock', '/run/velocity-certificate-renewal.lock'):
                lock = stack.enter_context(open(path, 'a'))
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            item = inspect_native()
            base = active_base(item)
            result = perform(settings, item, base, args.deploy_only, args.dry_run, args.stage_only)
            result['checked_at'] = datetime.now(timezone.utc).isoformat()
            atomic_write(base / 'logs/smtp-certificate-renewal-status.json', (json.dumps(result) + '\n').encode())
            print(json.dumps(result))
    except Exception as error:
        result = {'status': 'failed', 'error_type': type(error).__name__, 'checked_at': datetime.now(timezone.utc).isoformat()}
        if base is not None:
            atomic_write(base / 'logs/smtp-certificate-renewal-status.json', (json.dumps(result) + '\n').encode())
        print(json.dumps(result))
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
