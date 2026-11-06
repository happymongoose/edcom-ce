def run(db):
    db.execute("""
        create table if not exists delivery_admissions (
            sink_id text not null,
            attempt_id text not null,
            cid text not null,
            send_id text not null,
            delivery_id text not null,
            email text not null,
            status text not null check(status in ('admitted','sent','rejected','unknown','blocked')),
            reason text,
            created_at timestamptz not null default now(),
            updated_at timestamptz not null default now(),
            primary key(sink_id,attempt_id)
        );
        create unique index if not exists delivery_admission_active_idx
            on delivery_admissions(sink_id,send_id,delivery_id,email)
            where status in ('admitted','sent','unknown');
    """)
