def run(db):
    db.execute("""
        create table if not exists broadcast_subject_tests (
            campaign_id text primary key references campaigns(id) on delete cascade,
            cid text not null, data jsonb not null
        );
        create index if not exists broadcast_subject_tests_account_idx
            on broadcast_subject_tests(cid);
        create table if not exists broadcast_subject_batches (
            id text primary key,
            campaign_id text not null references broadcast_subject_tests(campaign_id) on delete cascade,
            cid text not null, status text not null, data jsonb not null
        );
        create index if not exists broadcast_subject_batches_status_idx
            on broadcast_subject_batches(campaign_id, status);
        create table if not exists broadcast_subject_recipients (
            id bigserial primary key,
            campaign_id text not null references broadcast_subject_tests(campaign_id) on delete cascade,
            cid text not null, recipient text not null,
            cohort text not null default 'remainder', variant_id text,
            status text not null default 'pending',
            batch_id text references broadcast_subject_batches(id) on delete set null,
            data jsonb not null,
            unique(cid, campaign_id, recipient)
        );
        create index if not exists broadcast_subject_recipients_dispatch_idx
            on broadcast_subject_recipients(campaign_id, cohort, status, id);
        create index if not exists broadcast_subject_recipients_batch_idx
            on broadcast_subject_recipients(batch_id);
    """)
