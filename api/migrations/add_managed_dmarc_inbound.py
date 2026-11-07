"""Opaque per-domain managed reporting addresses; existing IMAP profiles remain intact."""
def run(db):
    db.execute("alter table dmarc_domains add column if not exists managed_alias text")
    db.execute("create unique index if not exists dmarc_managed_alias_idx on dmarc_domains(managed_alias) where managed_alias is not null")
