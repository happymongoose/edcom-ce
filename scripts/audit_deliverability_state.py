#!/usr/bin/env python3
"""Read-only aggregate suppression consistency audit. No recipient data or repairs."""
import argparse
import json
from pathlib import Path
import sys
sys.path.append(str(Path(__file__).resolve().parents[1]))
from api.shared import config as _config
from api.shared.db import open_db
from api.automations import ACTIVE_ENROLMENT_STATUSES
from psycopg2 import sql


def audit(db,customer_id=None):
    totals={'customers_checked':0,
        'profile_block_without_retained':dict.fromkeys(('unsubscribed','complained','bounced'),0),
        'retained_block_missing_from_profile':dict.fromkeys(('unsubscribed','complained','bounced'),0),
        'active_enrolments_for_blocked_contacts':0,'native_state':{}}
    with db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        customers=list(db.execute('select id from companies where id=%s',customer_id)) if customer_id else list(db.execute('select id from companies'))
        for cid, in customers:
            table=sql.Identifier('contacts','contacts_'+cid)
            if not db.single('select to_regclass(%s)',table.as_string(db.conn)):continue
            totals['customers_checked']+=1;conditions=[]
            for prop,column in [('Unsubscribed','unsubscribed'),('Complained','complained'),('Bounced','bounced')]:
                truth=sql.SQL("(lower(coalesce(c.props->{}->>0,'')) in ('true','t','yes','1'))").format(sql.Literal(prop))
                retained=sql.SQL('coalesce(u.{},false)').format(sql.Identifier(column))
                query=sql.SQL('select count(*) filter(where {} and not {}),count(*) filter(where {} and not {}) from {} c left join unsublogs u on u.cid=%s and u.email=c.email').format(truth,retained,retained,truth,table)
                row=db.row(query,cid)
                totals['profile_block_without_retained'][column]+=row[0]
                totals['retained_block_missing_from_profile'][column]+=row[1]
                conditions.append(sql.SQL('({} or {})').format(truth,retained))
            query=sql.SQL("select count(*) from automation_enrolments e join {} c on c.contact_id=e.contact_id left join unsublogs u on u.cid=%s and u.email=c.email where e.cid=%s and e.data->>'status'=any(%s) and ({})").format(table,sql.SQL(' or ').join(conditions))
            totals['active_enrolments_for_blocked_contacts']+=db.single(query,cid,cid,list(ACTIVE_ENROLMENT_STATUSES))
        for name in ('native_feedback_batches','native_feedback_events','delivery_admissions'):
            if not db.single('select to_regclass(%s)',name):
                totals['native_state'][name]={'schema_present':False};continue
            rows=db.execute(sql.SQL('select status,count(*),extract(epoch from max(now()-created_at))::bigint from {} group by status').format(sql.Identifier(name)))
            totals['native_state'][name]={'schema_present':True,'statuses':{
                status:{'count':count,'oldest_age_seconds':age} for status,count,age in rows}}
    return totals


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--customer-id')
    args=parser.parse_args()
    with open_db() as db:result=audit(db,args.customer_id)
    print(json.dumps(result,sort_keys=True))

if __name__=='__main__':main()
