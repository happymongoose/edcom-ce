def run(db):
    db.execute('''
        create table if not exists funnel_participations (
            cid text not null, funnel_id text not null, email text not null,
            run_id text not null, contact_id integer,
            state text not null check(state in ('active','cancelled','completed')),
            legacy boolean not null default false,
            updated_at timestamptz not null default now(),
            primary key(cid,funnel_id,email));
        alter table funnelqueue add column if not exists run_id text;
        alter table funnelqueue add column if not exists cancelled boolean not null default false;
        create index if not exists funnelqueue_run_idx on funnelqueue(cid,email,run_id,messageid);
        create table if not exists funnel_dispatches (
            batch_id text not null, email text not null, cid text not null,
            message_id text not null, funnel_id text not null,
            queue_id bigint not null, run_id text,
            processed boolean not null default false,
            created_at timestamptz not null default now(),
            primary key(batch_id,email), unique(queue_id));
        create index if not exists funnel_dispatches_run_idx on funnel_dispatches(cid,email,run_id,message_id);
    ''')
