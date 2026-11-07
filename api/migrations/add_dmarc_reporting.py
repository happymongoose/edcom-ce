"""Customer-scoped read-only DMARC mailbox configuration, reports and receipts."""
def run(db):
    db.execute("""
      create table if not exists dmarc_mailboxes (
        owner_cid text primary key, id text not null unique, revision integer not null default 1,
        data jsonb not null, secret text, updated_at timestamptz not null default now());
      create table if not exists dmarc_domains (
        owner_cid text not null, domain text not null, challenge text not null,
        enabled boolean not null default true, verified_at timestamptz, proof text,
        primary key(owner_cid,domain));
      create unique index if not exists dmarc_verified_domain_owner_idx
        on dmarc_domains(domain) where enabled and verified_at is not null;
      create table if not exists dmarc_reports (
        owner_cid text not null, report_key text not null, domain text not null,
        content_hash text not null, data jsonb not null,
        created_at timestamptz not null default now(),
        primary key(owner_cid,report_key));
      create index if not exists dmarc_reports_owner_time_idx on dmarc_reports(owner_cid,created_at desc);
      create table if not exists dmarc_mail_receipts (
        owner_cid text not null, mailbox_id text not null, uidvalidity text not null, uid bigint not null,
        data jsonb not null, created_at timestamptz not null default now(),
        primary key(owner_cid,mailbox_id,uidvalidity,uid));
      create table if not exists dmarc_reporting_audit (
        id bigserial primary key, owner_cid text not null, occurred_at timestamptz not null default now(),
        action text not null, actor text, data jsonb not null default '{}');
    """)

    # Idempotent for development databases created during this unreleased feature.
    for table in ('dmarc_mailboxes','dmarc_domains','dmarc_reports','dmarc_mail_receipts'):
        name=table+'_owner_fk'
        db.execute(f"do $$ begin if not exists(select 1 from pg_constraint where conname='{name}' and conrelid='{table}'::regclass) then alter table {table} add constraint {name} foreign key(owner_cid) references companies(id) on delete cascade; end if; end $$;")
