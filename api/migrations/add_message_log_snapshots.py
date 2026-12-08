"""Immutable metadata for native marketing handoffs; no historical replay."""
def run(db):
    db.execute('''create table if not exists message_log_snapshots (
        cid text not null, send_id text not null, delivery_id text not null,
        created_at timestamptz not null default now(), data jsonb not null,
        primary key(cid,send_id,delivery_id));
        create index if not exists message_log_snapshots_send_idx
            on message_log_snapshots(cid,send_id,created_at);
        create index if not exists delivery_admissions_log_idx
            on delivery_admissions(cid,send_id,email,created_at);
        create index if not exists native_feedback_log_payload_idx
            on native_feedback_batches using gin(payload jsonb_path_ops) where status='applied';
    ''')
