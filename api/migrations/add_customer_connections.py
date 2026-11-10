"""Add customer-owned encrypted provider connections without altering delivery."""
def run(db):
    db.execute('''create table if not exists customer_connections (
        id text primary key,
        owner_cid text not null,
        provider text not null check (provider in ('postmark','ntfy')),
        revision bigint not null check (revision > 0),
        config jsonb not null,
        secret text,
        modified_at timestamptz not null default now(),
        unique (owner_cid,provider)
    )''')
    db.execute('''create table if not exists customer_connection_audit (
        owner_cid text not null, provider text not null,
        actor text not null, action text not null,
        revision bigint not null, created_at timestamptz not null default now()
    )''')
    db.execute('create index if not exists customer_connection_audit_owner_idx on customer_connection_audit(owner_cid,created_at)')
