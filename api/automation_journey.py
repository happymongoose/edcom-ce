"""Read-only per-enrolment history and guarded single-step controls."""
import copy, hashlib, json, re
from datetime import datetime, timedelta
import falcon, shortuuid
from .shared.crud import check_noadmin

SUPPORTED = {'wait_duration','wait_calendar','if_has_tag','if_missing_tag','if_conditions',
             'if_opened_email','if_clicked_email','split_traffic','go_to','send_email','send_postmark','exit','unsubscribe_contact'}
FIELDS = ('id','contact_id','contact_email','status','current_node_id','created','modified','published_revision',
          'wake_at','wait','paused_at','debug_hold','last_debug_request','completed_at','exit_metadata')
HISTORY = ('created','finished_at','status','action','node_label','published_revision','next_node_id',
           'result','condition_result','has_tag','opened','clicked','selected_path','target_node_id','branch',
           'reason','skipped','operator_uid','debug_request_id','automation_email_name','subject',
           'email_delivery_status','provider_attempt_state','provider_delivery_status','delivery_confirmed',
           'recipient_email','delivery_provider','sent','throttled','suppressed','suppression_reason','throttle_reason','wake_at','wait_until')


def fingerprint(automation, enrolment):
    return hashlib.sha256(json.dumps([automation.get('published_revision'),enrolment],sort_keys=True,default=str).encode()).hexdigest()


def owned(db,cid,aid,eid):
    from . import automations as a
    auto=db.automations.get(aid)
    if not auto:raise falcon.HTTPForbidden()
    enrol=a._read_run_enrolment(db,cid,aid,eid)
    if not enrol:raise falcon.HTTPNotFound(title='Enrolment not found')
    return auto,enrol


def availability(db,cid,auto,enrol):
    from . import automation_exit_rules as exits
    if auto.get('archived'):return 'This automation is archived.'
    if not auto.get('published'):return 'This automation has no published workflow.'
    if enrol.get('claim_token') or enrol.get('status') not in ('ready','waiting','paused_ready','paused_waiting'):
        return 'This enrolment is completed, exited, held, or already running. Review its recorded status.'
    if enrol.get('pending_rule_exit') or exits.is_unsubscribed(db,cid,enrol['contact_id']):
        return 'This contact has an exit decision or cannot receive these marketing emails.'
    node=next((n for n in auto['published'].get('nodes',[]) if n['id']==enrol.get('current_node_id')),None)
    if not node:return 'The current node is missing from the published workflow.'
    if node['type'] not in SUPPORTED:return 'This action can trigger other work. Use normal processing; single-step is unavailable for this step type.'
    return None


def prepare_step(db,cid,auto,enrol,control):
    """Called inside the execution engine's automation lock, before claiming."""
    from . import automations as a
    if enrol is None:raise falcon.HTTPNotFound(title='Enrolment not found')
    if enrol.get('last_debug_request')==control['request_id']:
        if enrol.get('last_debug_action') != 'advance':raise falcon.HTTPConflict(title='Request ID already used for another action')
        if enrol.get('debug_step_token'):raise falcon.HTTPConflict(title='This manual step is still running')
        return True
    if fingerprint(auto,enrol)!=control['expected']:raise falcon.HTTPConflict(title='The contact moved. Refresh the journey before advancing.')
    reason=availability(db,cid,auto,enrol)
    if reason:raise falcon.HTTPConflict(title='Unable to advance this contact',description=reason)
    patch={'debug_hold':True,'debug_step_token':control['request_id'],'last_debug_request':control['request_id'],
           'debug_operator_uid':control['uid'],'last_debug_action':'advance','modified':a._utc_now()}
    if enrol['status']=='paused_ready':patch['status']='ready'
    if enrol['status']=='paused_waiting':
        patch.update(status='waiting',wake_at=(enrol.get('wait') or {}).get('wake_at') or (enrol.get('wait') or {}).get('wait_until') or a._utc_now())
    db.execute('update automation_enrolments set data=data||%s where cid=%s and id=%s',patch,cid,enrol['id'])
    return False


def pause_after_step(previous,update):
    from . import automations as a
    if not previous.get('debug_hold'):return update
    update={**update,'debug_step_token':None}
    if update.get('status') not in ('ready','waiting'):return update
    status=update['status'];update.update(status='paused_'+status,paused_at=a._utc_now())
    if status=='waiting':
        wait=copy.deepcopy(update.get('wait') or previous.get('wait') or {})
        wake=update.get('wake_at') or wait.get('wake_at')
        wait['remaining_seconds']=a._remaining_seconds(wake,datetime.utcnow())
        if wake:wait['wake_at']=wake
        update.update(wait=wait,wake_at=None)
    return update


class Journey:
    def on_get(self,req,resp,id,enrolment_id):
        check_noadmin(req,True);db=req.context['db'];cid=db.get_cid();auto,enrol=owned(db,cid,id,enrolment_id)
        page=req.get_param_as_int('page') or 1
        if not 1<=page<=10000:raise falcon.HTTPBadRequest(title='Invalid history page')
        rows=list(db.execute("""select id,node_id,node_type,data from automation_step_runs
            where cid=%s and automation_id=%s and enrolment_id=%s
            order by data->>'created',id limit 51 offset %s""",cid,id,enrolment_id,(page-1)*50))
        visits=dict(db.execute("""select node_id,count(*) from automation_step_runs
            where cid=%s and automation_id=%s and enrolment_id=%s and node_type<>'journey_control'
            and data->>'published_revision'=%s group by node_id""",cid,id,enrolment_id,str(auto.get('published_revision'))))
        children=list(db.execute("""select id,automation_id,data->>'status' from automation_enrolments
            where cid=%s and data->>'source_enrolment_id'=%s order by id limit 51""",cid,enrolment_id))
        reason=availability(db,cid,auto,enrol)
        emails=[{'id':eid,'name':name,'subject':subject} for eid,name,subject in db.execute("select id,data->>'name',data->>'subject' from automation_emails where cid=%s and automation_id=%s order by id",cid,id)]
        projection={k:enrol[k] for k in FIELDS if k in enrol}
        if isinstance(enrol.get('last_error'),dict) and isinstance(enrol['last_error'].get('title'),str):projection['last_error']={'title':enrol['last_error']['title'][:200]}
        nodes=(auto.get('published') or {}).get('nodes',[])
        # Provider connection secrets are never needed to draw a graph.
        nodes=[{k:v for k,v in n.items() if k not in ('provider_connection_context','provider_connection_id')} for n in nodes]
        req.context['result']={'automation':{'id':id,'name':auto.get('name'),'status':auto.get('status'),'archived':bool(auto.get('archived')),
            'published_revision':auto.get('published_revision'),'nodes':nodes},'enrolment':projection,
            'expected':fingerprint(auto,enrol),'advance_allowed':reason is None,'advance_reason':reason,'page':page,'has_more':len(rows)>50,
            'emails':emails,'visits':visits,'history':[dict({k:data[k] for k in HISTORY if k in data},id=rid,node_id=nid,node_type=kind) for rid,nid,kind,data in rows[:50]],
            'handoffs':[{'enrolment_id':eid,'automation_id':aid,'status':status} for eid,aid,status in children[:50]],'more_handoffs':len(children)>50}
        resp.set_header('Cache-Control','no-store')


class Control:
    def on_post(self,req,resp,id,enrolment_id):
        from . import automations as a
        from .shared.utils import user_log
        check_noadmin(req);doc=req.context.get('doc') or {}
        if set(doc)!= {'action','expected','request_id'} or doc['action'] not in ('advance','resume') or not re.fullmatch(r'[a-f0-9]{64}',str(doc['expected'])) or not re.fullmatch(r'[A-Za-z0-9_-]{8,80}',str(doc['request_id'])):
            raise falcon.HTTPBadRequest(title='Invalid journey control request')
        db=req.context['db'];cid=db.get_cid();control={**doc,'uid':req.context['uid']}
        if doc['action']=='advance':
            result=a._run_next_automation_enrolment(db,cid,id,enrolment_id,True,debug_control=control)
        else:
            with a._locked_automation(db,cid,id) as auto:
                auto,enrol=owned(db,cid,id,enrolment_id)
                if enrol.get('last_debug_request')==doc['request_id']:
                    if enrol.get('last_debug_action')!='resume':raise falcon.HTTPConflict(title='Request ID already used for another action')
                    req.context['result']={'enrolment':{k:enrol[k] for k in FIELDS if k in enrol},'replayed':True};return
                if fingerprint(auto,enrol)!=doc['expected']:raise falcon.HTTPConflict(title='The contact moved. Refresh the journey.')
                if auto.get('archived') or auto.get('status')!='published':raise falcon.HTTPConflict(title='Resume the automation before resuming this contact')
                if not enrol.get('debug_hold') or enrol.get('claim_token') or enrol['status'] not in ('paused_ready','paused_waiting'):
                    raise falcon.HTTPConflict(title='Only a contact paused by this viewer can be resumed here')
                if a.exit_rules.apply(db,cid,auto,enrolment_id,'journey_resume'):
                    req.context['result']={'exited':True};return
                now=datetime.utcnow();patch={'debug_hold':False,'debug_step_token':None,'last_debug_request':doc['request_id'],
                    'last_debug_action':'resume','paused_at':None,'resumed_at':a._iso_datetime(now),'modified':a._iso_datetime(now),'status':enrol['status'].replace('paused_','')}
                if patch['status']=='waiting':
                    wait=copy.deepcopy(enrol.get('wait') or {});wake=wait.get('wait_until') or a._iso_datetime(now+timedelta(seconds=int(wait.get('remaining_seconds',0))))
                    if wait.get('release_days'):
                        wait['duration_deadline']=wake;wake=a._iso_datetime(a.duration_deadline(wait['release_days'],a._parse_datetime(wake)))
                    wait.update(wake_at=wake,resumed_at=patch['resumed_at']);patch.update(wake_at=wake,wait=wait)
                db.execute('update automation_enrolments set data=data||%s where cid=%s and id=%s',patch,cid,enrolment_id)
                node=a._node_by_id(auto['published'].get('nodes',[]),enrol.get('current_node_id')) or {}
                a._insert_step_run(db,cid,id,enrolment_id,enrol['contact_id'],enrol.get('current_node_id'),'journey_control',
                    {'id':shortuuid.uuid(),'created':a._utc_now(),'status':'completed','action':'journey_resume','operator_uid':req.context['uid'],
                     'debug_request_id':doc['request_id'],'node_label':node.get('label'),'published_revision':auto.get('published_revision')})
                result={'resumed':True}
        user_log(req,'play','manually '+doc['action']+'d contact journey '+enrolment_id+' in ','automations',id,'.')
        req.context['result']={'updated':True,'replayed':bool(result.get('replayed'))}
