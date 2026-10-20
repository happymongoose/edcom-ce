"""Read-only, sanitised backup health for platform administrators."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import stat

import falcon

STATUS_FILE = Path('/config/backup-health.json')


def health(path=STATUS_FILE, now=None):
    now = now or datetime.now(timezone.utc)
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
            raise ValueError('Invalid health record')
        doc = json.loads(path.read_text())
        if doc.get('format') != 1 or doc.get('environment') != 'production':
            return {'configured': False}
        raw = doc.get('last_verified_at')
        completed = datetime.fromisoformat(raw) if isinstance(raw, str) else None
        if completed is not None and (completed.tzinfo is None or completed > now):
            raise ValueError('Invalid health timestamp')
        max_age = doc.get('max_age_hours', 36)
        if max_age not in (36, 180):
            raise ValueError('Invalid backup interval')
        overdue = completed is None or now - completed > timedelta(hours=max_age)
        failed = doc.get('last_attempt_status') == 'failed'
        scheduled = doc.get('schedule_enabled') is True
        if failed:
            level, message = 'danger', 'The latest backup attempt failed. Check the server backup status before your next update.'
        elif overdue:
            level, message = 'warning', 'There is no verified backup within the expected schedule. Check the server backup status.'
        elif not scheduled:
            level, message = 'warning', 'Automatic nightly backups are not enabled yet.'
        else:
            level, message = 'success', 'Backups are up to date.'
        return {'configured': True, 'level': level, 'message': message,
                'last_verified_at': completed.isoformat() if completed else None,
                'schedule_enabled': scheduled, 'overdue': overdue}
    except FileNotFoundError:
        return {'configured': False}
    except (OSError, ValueError, TypeError):
        return {'configured': True, 'level': 'warning',
                'message': 'Backup health could not be verified. Check the server backup status.',
                'last_verified_at': None, 'schedule_enabled': False}


class BackupHealth:
    def on_get(self, req, resp):
        if (req.context.get('admin') is not True or req.context.get('impersonating')
                or req.context.get('api')):
            raise falcon.HTTPForbidden()
        resp.set_header('Cache-Control', 'no-store')
        req.context['result'] = health()
