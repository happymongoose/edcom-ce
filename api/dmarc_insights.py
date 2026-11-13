"""Bounded, account-scoped explanations of historical receiver claims."""
from datetime import datetime, timezone

DAYS=14
SOURCE_LIMIT=100

def overview(db,owner,at=None):
    at=at or datetime.now(timezone.utc)
    end_at=int(at.timestamp())
    cutoff=end_at-DAYS*86400
    # Deduplicated persisted reports only. A receiver's overlapping periods may
    # still describe the same messages; these are claims, never unique deliveries.
    domains=[]
    for name,reports,total,passed,begin,end,reporters in list(db.execute("""
        select domain,count(*),coalesce(sum((data->>'total')::numeric),0),
               coalesce(sum((data->>'aligned')::numeric),0),min((data->>'begin')::bigint),
               max((data->>'end')::bigint),count(distinct data->>'reporter')
        from dmarc_reports where owner_cid=%s and (data->>'end')::bigint >= %s and (data->>'end')::bigint <= %s
        group by domain order by domain""",owner,cutoff,end_at)):
        domains.append({'domain':name,'reports':int(reports),'messages':int(total),'passed':int(passed),
                        'failed':int(total-passed),'begin':begin,'end':end,'reporters':int(reporters)})
    rows=list(db.execute("""
        select domain,r->>'source_ip',sum((r->>'count')::numeric),
            sum(case when r->>'dkim'='pass' or r->>'spf'='pass' then (r->>'count')::numeric else 0 end),
            sum(case when r->>'disposition'='quarantine' then (r->>'count')::numeric else 0 end),
            sum(case when r->>'disposition'='reject' then (r->>'count')::numeric else 0 end)
        from dmarc_reports cross join lateral jsonb_array_elements(data->'rows') r
        where owner_cid=%s and (data->>'end')::bigint >= %s and (data->>'end')::bigint <= %s
        group by domain,r->>'source_ip'
        order by (sum((r->>'count')::numeric)-sum(case when r->>'dkim'='pass' or r->>'spf'='pass'
            then (r->>'count')::numeric else 0 end)) desc, sum((r->>'count')::numeric) desc,domain,r->>'source_ip'
        limit %s""",owner,cutoff,end_at,SOURCE_LIMIT+1))
    sources=[{'domain':name,'ip':ip,'messages':int(total),'passed':int(passed),'failed':int(total-passed),
              'quarantined':int(quarantined),'rejected':int(rejected)}
             for name,ip,total,passed,quarantined,rejected in rows[:SOURCE_LIMIT]]
    ips=[x['ip'] for x in sources]
    known={x[0] for x in db.execute("""
        select distinct ip->>'ip' from companies c
        join routes rt on rt.cid=c.cid and rt.id in (select jsonb_array_elements_text(c.data->'routes'))
        cross join lateral jsonb_array_elements(rt.data->'published'->'rules') rule
        cross join lateral jsonb_array_elements(rule->'splits') split
        join policies p on p.cid=c.cid and p.id=split->>'policy'
        cross join lateral jsonb_array_elements(p.data->'published'->'sinks') target
        join sinks s on s.cid=c.cid and s.id=target->>'sink'
        cross join lateral jsonb_array_elements(s.data->'ipdata') ip
        where c.id=%s and ip->>'ip'=any(%s)""",owner,ips)} if ips else set()
    for source in sources:source['known_edcom']=source['ip'] in known
    return {'days':DAYS,'domains':domains,'sources':sources,'sources_truncated':len(rows)>SOURCE_LIMIT,
            'reports':sum(x['reports'] for x in domains),'messages':sum(x['messages'] for x in domains),
            'passed':sum(x['passed'] for x in domains),'failed':sum(x['failed'] for x in domains)}
