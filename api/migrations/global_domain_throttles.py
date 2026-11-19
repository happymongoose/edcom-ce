"""Move customer rules to their administering account, retaining provenance.

Usage transfer is deliberately manual after activation; see
scripts/migrate_domain_throttle_counters.py and docs/domain-throttles-cutover.md.
Existing rules for the same receiving domain combine using the strictest
applicable limit.
"""
def run(db):
    db.execute('''update domainthrottles rule
        set cid=owner.id, data=rule.data || jsonb_build_object('legacy_customer_id',rule.cid)
        from companies customer join companies owner on owner.id=customer.cid
        where rule.cid=customer.id and customer.data->>'admin' is distinct from 'true'
          and owner.data->>'admin'='true' ''')
    db.execute('alter table domainthrottles alter column cid set not null')
