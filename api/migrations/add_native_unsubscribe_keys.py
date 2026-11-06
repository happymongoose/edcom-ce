"""Stable native recipient-token keys independent of rotating API access keys."""
def run(db):
    db.execute("""create table if not exists native_unsubscribe_keys (
        sink_id text primary key, signing_key text not null check(signing_key ~ '^[a-f0-9]{64}$'),
        created_at timestamptz not null default now())""")
