"""Prevent signed-token downgrade while retaining proven pre-upgrade links."""
def run(db):
    db.execute("""alter table delivery_admissions add column if not exists token_version smallint not null default 0;
        alter table delivery_admissions add column if not exists legacy_link_allowed boolean not null default true;
        create index if not exists native_token_contract_idx on delivery_admissions(send_id,email) where token_version=1""")
