"""Read-only delivery evidence for a bounded transactional log page.

Admissions establish attempts, not Inbox placement. Only applied, owned native
feedback supplies a deferral reason. Never infer a retry time or resend a message.
"""
from datetime import timezone
from email.utils import parseaddr

from .shared.utils import parse_txnid


def stamp(value):
    return value.replace(tzinfo=timezone.utc).isoformat() if value.tzinfo is None else value.isoformat()


def delivery_evidence(db, cid, msgid, record, injected_at):
    if not msgid or record.get('event') != 'Injection':
        return None
    email = parseaddr(record.get('to', ''))[1].strip().lower()
    if not email:
        return None
    attempts = list(db.execute("""select sink_id,send_id,min(created_at),max(created_at),count(*),
        bool_or(status='sent'),bool_or(status in ('admitted','unknown'))
        from delivery_admissions where cid=%s and email=%s and created_at>=%s
        group by sink_id,send_id order by max(created_at) desc limit 101""", cid, email, injected_at))
    if len(attempts) > 100:
        return None
    attempts = [row for row in attempts if len(row[1]) == 44 and parse_txnid(row[1])[0] == msgid]
    if not attempts:
        return None
    send_ids = {row[1] for row in attempts}
    if len(send_ids) != 1:
        return None
    send_id = next(iter(send_ids))
    result = {
        'attempt_count': sum(row[4] for row in attempts),
        'first_attempt_at': stamp(min(row[2] for row in attempts)),
        'last_attempt_at': stamp(max(row[3] for row in attempts)),
        'state': 'delivered' if any(row[5] for row in attempts) else 'awaiting_result',
        'next_retry_at': None,
    }
    if result['state'] == 'delivered' or any(row[6] for row in attempts):
        return result
    # Materialise admissions before this query: DB uses a shared cursor.
    feedback = db.row("""select payload from native_feedback_batches
        where sink_id=any(%s) and status='applied' and created_at>=%s
        and (payload @> %s or payload @> %s)
        order by created_at desc limit 1""", list({row[0] for row in attempts}), injected_at,
        {'events': [{'c': send_id, 't': 'defer'}]},
        {'statevents': [{'c': send_id, 't': 'defer'}]})
    if feedback:
        reasons = [event.get('m', '') for key in ('events', 'statevents')
                   for event in (feedback[0].get(key) or [])
                   if event.get('c') == send_id and event.get('t') == 'defer']
        if reasons:
            result.update(state='deferred', reason=str(reasons[-1])[:8192])
    return result
