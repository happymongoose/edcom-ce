"""Separate editor drafts from legacy live rows; retain publication receipts."""
def run(db):
    db.execute('''create table if not exists automation_email_publications (
        cid text not null,
        automation_id text not null references automations(id) on delete cascade,
        email_id text not null references automation_emails(id) on delete cascade,
        data jsonb not null,
        primary key(cid,automation_id,email_id)
    )''')
    db.execute('''create table if not exists automation_email_drafts (
        cid text not null,
        automation_id text not null references automations(id) on delete cascade,
        email_id text not null references automation_emails(id) on delete cascade,
        data jsonb not null,
        primary key(cid,automation_id,email_id)
    )''')
