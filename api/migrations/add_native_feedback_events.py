"""Replay-safe identities for individual native feedback events across batches."""
def run(db):
    db.execute("""create table if not exists native_feedback_events (
        sink_id text not null,event_id text not null,payload_hash text not null,
        status text not null check(status in ('pending','processing','applied','held')),
        first_batch_id text not null,created_at timestamptz not null default now(),
        updated_at timestamptz not null default now(),error_code text,
        primary key(sink_id,event_id));
        create index if not exists native_feedback_event_status_idx on native_feedback_events(status,created_at)""")
