"""Durable ownership for native Velocity feedback; no historical replay."""
def run(db):
    db.execute("""
        create table if not exists native_feedback_batches (
            sink_id text not null,
            batch_id text not null,
            payload_hash text not null,
            payload jsonb not null,
            status text not null check (status in ('pending','processing','applied','held')),
            created_at timestamptz not null default now(),
            updated_at timestamptz not null default now(),
            error_code text,
            primary key (sink_id,batch_id)
        );
        create index if not exists native_feedback_pending_idx
            on native_feedback_batches(status,created_at);
    """)
