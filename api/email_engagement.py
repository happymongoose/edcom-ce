"""Read-only Velocity rates: one count per confirmed delivered message."""


def rates(delivered=0, opened=0, clicked=0):
    return dict(deliveries=delivered, opens=opened, clicks=clicked,
                or_rate=opened / delivered if delivered else None,
                ctr=clicked / delivered if delivered else None,
                ctor=clicked / opened if opened else None)


def automation_rates(db, cid, automation_id):
    rows = list(db.execute("""with messages as (
        select r.id,r.data->>'automation_email_id' as email_id,
            r.data->'subject_assignment'->>'assignment_id' as assignment_id,
            exists(select 1 from automation_email_events e where e.cid=r.cid
                and e.automation_id=r.automation_id and e.send_step_run_id=r.id
                and e.automation_email_id=r.data->>'automation_email_id'
                and e.contact_id=r.contact_id and e.event_type='open') as opened,
            exists(select 1 from automation_email_events e where e.cid=r.cid
                and e.automation_id=r.automation_id and e.send_step_run_id=r.id
                and e.automation_email_id=r.data->>'automation_email_id'
                and e.contact_id=r.contact_id and e.event_type='click') as clicked
        from automation_step_runs r where r.cid=%s and r.automation_id=%s
            and r.node_type='send_email'
            and coalesce(r.data->>'delivery_provider','edcom')='edcom'
            and exists(select 1 from delivery_admissions a where a.cid=r.cid
                and a.send_id=r.id and a.status='sent'
                and a.email=lower(r.data->>'recipient_email'))
    ) select m.email_id,s.experiment_id,s.data->>'variant_id',count(*),
        count(*) filter(where opened or clicked),count(*) filter(where clicked)
        from messages m left join automation_subject_sends s on s.cid=%s and s.id=m.assignment_id
            and s.automation_id=%s and s.email_id=m.email_id
        group by m.email_id,s.experiment_id,s.data->>'variant_id'""",
        cid, automation_id, cid, automation_id))
    totals, variants = {}, {}
    for email_id, experiment_id, variant_id, delivered, opened, clicked in rows:
        counts = totals.setdefault(email_id, [0, 0, 0])
        for index, value in enumerate((delivered, opened, clicked)):
            counts[index] += value
        variants[(email_id, experiment_id, variant_id)] = rates(delivered, opened, clicked)
    result = {email_id: rates(*counts) for email_id, counts in totals.items()}
    # Read only: viewing results must not choose a winner or release waiting sends.
    tests = list(db.execute("""select id,email_id,data from automation_subject_tests
        where cid=%s and automation_id=%s and data->>'status'<>'archived'""", cid, automation_id))
    for experiment_id, email_id, data in tests:
        result.setdefault(email_id, rates())["subject_test"] = {
            "status": data["status"], "winner_id": data.get("winner_id"),
            "variants": [dict(id=v["id"], subject=v["subject"],
                **variants.get((email_id, experiment_id, v["id"]), rates()))
                for v in data["variants"]],
        }
    return result


def template_rates(db, cid):
    # Older injections lack template/send identities; never attribute by tag or subject.
    rows = list(db.execute("""with messages as (
        select s.data->>'template' as template_id,s.msgid,
            bool_or(s.data->>'open'='true' or s.data->>'click'='true') as opened,
            bool_or(s.data->>'click'='true') as clicked
        from txnsends s where s.cid=%s and nullif(s.data->>'template','') is not null
            and exists(select 1 from delivery_admissions a where a.cid=s.cid
                and a.send_id=s.data->>'send_id' and a.status='sent'
                and a.email=lower(coalesce(s.data->>'recipient',s.data->>'to')))
        group by s.data->>'template',s.msgid
    ) select template_id,count(*),count(*) filter(where opened),
        count(*) filter(where clicked) from messages group by template_id""", cid))
    return {template_id: rates(delivered, opened, clicked)
            for template_id, delivered, opened, clicked in rows}
