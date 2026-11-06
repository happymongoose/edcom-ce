"""Index case-insensitive native eligibility without changing recipient semantics."""
from psycopg2 import sql


def run(db):
    for cid, in list(db.execute('select id from companies')):
        table = sql.Identifier('contacts', 'contacts_' + cid)
        if not db.single('select to_regclass(%s)', table.as_string(db.conn)):
            continue
        db.execute(sql.SQL('create index if not exists {} on {} (lower(email))').format(
            sql.Identifier('contacts_' + cid + '_email_lower_idx'), table))
