"""Immutable per-link action snapshots; legacy links and their uniqueness stay intact."""
def run(db):
    db.execute('''create table if not exists link_tag_actions (
        link_id text primary key references links(id) on delete cascade,
        cid text not null, message_id text not null, actions jsonb not null,
        created_at timestamptz not null default now())''')
