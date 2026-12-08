"""Retain recipient-server policy holds separately from consent and bounces."""
def run(db):
    db.execute('''create table if not exists delivery_policy_blocks (
        cid text not null, email text not null,
        reason text not null check(reason='recipient_server_policy'),
        sink_id text not null, send_id text not null,
        created_at timestamptz not null default now(),
        primary key(cid,email)
    )''')
