def run(db):
    db.execute('''create table if not exists automation_reply_settings (
        cid text primary key, connection_id text not null, data jsonb not null);
        create table if not exists automation_reply_routes (
        id text primary key, cid text not null, connection_id text not null,
        automation_id text not null, email_id text not null, enrolment_id text not null,
        contact_id integer not null, step_run_id text not null, data jsonb not null,
        unique(cid,step_run_id));
        create table if not exists automation_replies (
        id text primary key, cid text not null, route_id text not null, message_id text not null,
        received_at timestamptz not null default now(), data jsonb not null);
        create index if not exists automation_replies_owner_idx on automation_replies(cid,received_at);
        create index if not exists automation_reply_routes_contact_idx on automation_reply_routes(cid,contact_id,automation_id,enrolment_id);
    ''')
