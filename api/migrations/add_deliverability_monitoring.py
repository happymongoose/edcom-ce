"""Read-only monitoring state; no changes to delivery or consent tables."""
def run(db):
    db.execute("""
      create index if not exists deliverability_feedback_unresolved_idx
        on native_feedback_batches(sink_id,status,created_at) where status<>'applied';
      create index if not exists deliverability_admissions_unresolved_idx
        on delivery_admissions(sink_id,status,created_at) where status in ('admitted','unknown');
      create table if not exists deliverability_monitor_state (
        owner_cid text primary key, data jsonb not null default '{}');
      create table if not exists deliverability_monitor_runs (
        id text primary key, owner_cid text not null, requested_at timestamptz not null default now(),
        started_at timestamptz, finished_at timestamptz, status text not null,
        data jsonb not null default '{}');
      create index if not exists deliverability_monitor_runs_owner_idx
        on deliverability_monitor_runs(owner_cid,requested_at desc);
      create unique index if not exists deliverability_monitor_one_active_idx
        on deliverability_monitor_runs(owner_cid) where status in ('queued','running');
      create table if not exists deliverability_monitor_observations (
        run_id text not null references deliverability_monitor_runs(id) on delete cascade,
        owner_cid text not null, check_key text not null, observed_at timestamptz not null default now(),
        data jsonb not null, primary key(run_id,check_key));
      create index if not exists deliverability_monitor_observations_owner_idx
        on deliverability_monitor_observations(owner_cid,observed_at desc);
      create index if not exists deliverability_monitor_observations_latest_idx
        on deliverability_monitor_observations(owner_cid,check_key,observed_at desc);
      create table if not exists deliverability_monitor_incidents (
        owner_cid text not null, check_key text not null, data jsonb not null,
        primary key(owner_cid,check_key));
      create table if not exists deliverability_monitor_audit (
        id bigserial primary key, owner_cid text not null, occurred_at timestamptz not null default now(),
        action text not null, actor text, data jsonb not null default '{}');
      create index if not exists deliverability_monitor_audit_owner_idx
        on deliverability_monitor_audit(owner_cid,occurred_at desc);
    """)
