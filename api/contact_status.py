"""Read-only explanations of recorded marketing restrictions and consent history."""
import falcon
from .shared.crud import check_noadmin


def flag(value):
    if isinstance(value, list): value = value[0] if value else ''
    return str(value).lower() in ('true', 't', 'yes', '1')


def statuses(db, cid, emails):
    if not emails: return {}
    rows = list(db.execute(f'''select c.email,c.props,u.unsubscribed,u.complained,u.bounced,
        exists(select 1 from exclusions e where e.cid=%s and e.item in (lower(c.email),split_part(lower(c.email),'@',2)))
        from contacts."contacts_{cid}" c left join unsublogs u on u.cid=%s and u.email=lower(c.email)
        where lower(c.email)=any(%s)''', cid, cid, [email.lower() for email in emails]))
    result = {}
    for email, props, unsubscribed, complained, bounced, excluded in rows:
        values = dict(unsubscribed=flag(props.get('Unsubscribed')) or bool(unsubscribed),
                      complained=flag(props.get('Complained')) or bool(complained),
                      bounced=flag(props.get('Bounced')) or bool(bounced),
                      soft_bounced=flag(props.get('Soft Bounced')), excluded=bool(excluded))
        prior = result.get(email.lower(), {})
        result[email.lower()] = {name: value or prior.get(name, False) for name,value in values.items()}
    labels = [('complained','Complaint recorded'),('bounced','Hard bounce recorded'),
              ('unsubscribed','Unsubscribed'),('excluded','Excluded from sending'),('soft_bounced','Soft bounce recorded')]
    holds = {email for email, in db.execute('''select email from delivery_policy_blocks
        where cid=%s and email=any(%s)''', cid, list(result))}
    for email,value in result.items():
        value['policy_blocked'] = email in holds
        value['reasons'] = [label for key,label in labels if value[key]]
        if value['policy_blocked']:
            value['reasons'].insert(0,'Delivery blocked by receiving server — review required')
        value['label'] = value['reasons'][0] if value['reasons'] else 'No recorded restrictions'
        value['delivery_blocked'] = value['policy_blocked'] or value['complained'] or value['bounced'] or value['soft_bounced']
    return result


class ConsentHistory:
    def on_get(self, req, resp, email):
        check_noadmin(req, True)
        db = req.context['db']; cid = db.get_cid(); email = email.strip().lower()
        if not 1 <= len(email) <= 254:
            raise falcon.HTTPBadRequest(title='Invalid contact address')
        if not db.single(f'select 1 from contacts."contacts_{cid}" where lower(email)=%s limit 1', email):
            raise falcon.HTTPNotFound(title='Contact not found')
        page = req.get_param_as_int('page') or 1
        if not 1 <= page <= 10000: raise falcon.HTTPBadRequest(title='Invalid history page')
        rows = list(db.execute('''select event_type,occurred_at,received_at,data->>'source',data->>'basis'
            from marketing_consent_events where cid=%s and email=%s
            order by occurred_at desc,operation_id limit 21 offset %s''', cid, email, (page-1)*20))
        resp.set_header('Cache-Control','no-store')
        req.context['result'] = {'page':page,'has_more':len(rows)>20,'events':[
            {'type':row[0],'occurred_at':row[1].isoformat(),'received_at':row[2].isoformat(),
             'source':row[3],'basis':row[4]} for row in rows[:20]]}
