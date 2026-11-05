def run(db):
    db.execute("""
        create table if not exists marketing_consent_states (
            cid text not null, email text not null,
            withdrawal_barrier_at timestamptz,
            consented_at timestamptz,
            consent_id text,
            primary key (cid, email)
        );
        create table if not exists marketing_consent_events (
            cid text not null, operation_id text not null, email text not null,
            event_type text not null, occurred_at timestamptz not null,
            received_at timestamptz not null default now(), data jsonb not null,
            primary key (cid, operation_id)
        );
        create index if not exists marketing_consent_events_contact_idx
            on marketing_consent_events (cid, email, received_at);
        insert into marketing_consent_states (cid,email,withdrawal_barrier_at)
            select cid,email,now() from unsublogs where unsubscribed
            on conflict (cid,email) do nothing;
        create or replace function record_marketing_withdrawal() returns trigger
        language plpgsql as $$
        declare stamp timestamptz := clock_timestamp();
        begin
            if new.unsubscribed then
                insert into marketing_consent_states(cid,email,withdrawal_barrier_at)
                values(new.cid,lower(new.email),stamp)
                on conflict(cid,email) do update set withdrawal_barrier_at=
                    greatest(marketing_consent_states.withdrawal_barrier_at,excluded.withdrawal_barrier_at);
                insert into marketing_consent_events(cid,operation_id,email,event_type,occurred_at,data)
                values(new.cid,md5(random()::text || stamp::text),lower(new.email),'withdrawn',stamp,
                    '{"basis":"suppression_log","ordering":"receipt_time"}'::jsonb);
            end if;
            return new;
        end;
        $$;
        drop trigger if exists marketing_withdrawal on unsublogs;
        create trigger marketing_withdrawal after insert or update of unsubscribed on unsublogs
            for each row execute procedure record_marketing_withdrawal();
    """)
    # Historical contact-only flags need a conservative known-withdrawn-by barrier.
    # Never invent a historical consent/withdrawal timestamp.
    for cid, in db.execute("select id from companies").fetchall():
        table = 'contacts."contacts_' + cid + '"'
        if db.single("select to_regclass(%s)", table) is not None:
            from psycopg2 import sql
            db.execute(sql.SQL("""
                insert into marketing_consent_states(cid,email,withdrawal_barrier_at)
                select %s,lower(email),now() from contacts.{}
                where lower(coalesce(props->'Unsubscribed'->>0,'')) in ('true','1','t','yes')
                on conflict(cid,email) do nothing
            """).format(sql.Identifier("contacts_"+cid)),cid)

