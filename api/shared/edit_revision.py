"""Optional conditional writes for editor clients; legacy callers remain valid."""
import hashlib
import json
from contextlib import contextmanager, nullcontext
import falcon

EDITABLE_TABLES = frozenset(('campaigns', 'messages', 'txntemplates', 'automation_emails'))
DERIVED = frozenset(('id', 'cid', 'linkurls', 'delivered', 'send', 'hard', 'soft',
                     'opened', 'clicked', 'opened_all', 'clicked_all', 'linkclicks',
                     'unsubscribed', 'complained', 'bounced'))


def revision(document):
    value = {key: value for key, value in document.items() if key not in DERIVED}
    return '"' + hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                          separators=(',', ':')).encode('utf-8')).hexdigest() + '"'


@contextmanager
def guard(req, table, ident):
    expected = req.get_header('If-Match')
    if not expected or table not in EDITABLE_TABLES:
        yield
        return
    db = req.context['db']
    # DB.transaction is not nestable: preserve an existing state-transition lock.
    transaction = db.transaction() if db.conn.autocommit else nullcontext()
    with transaction:
        row = db.row('select data from ' + table + ' where id=%s and cid=%s for update', ident, db.get_cid())
        if row is None:
            raise falcon.HTTPNotFound(title='Draft not found')
        if expected != revision(row[0]):
            raise falcon.HTTPPreconditionFailed(
                title='This draft changed in another window',
                description='Your changes have not been saved. Keep this window open, copy your changes, and reload the latest draft in another window before resolving the conflict.')
        yield
