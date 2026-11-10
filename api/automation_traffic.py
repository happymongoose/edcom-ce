"""Equal-probability random routing per visit, with durable retry protection."""
import falcon
from contextlib import nullcontext
import secrets

PATH_FIELDS = ('path_a_node_id', 'path_b_node_id', 'path_c_node_id')

def paths(node):
    count=node.get('path_count')
    if type(count) is not int or count not in (2,3):
        raise falcon.HTTPBadRequest(title='Split traffic requires two or three paths')
    targets=[node.get(key) for key in PATH_FIELDS[:count]]
    if any(not isinstance(x,str) or not x or x==node.get('id') for x in targets) or len(set(targets))!=count:
        raise falcon.HTTPBadRequest(title='Split traffic requires distinct, different target steps')
    if count==2 and node.get('path_c_node_id'):
        raise falcon.HTTPBadRequest(title='A two-path split cannot have a third target')
    return targets

def assign(db,cid,automation_id,revision,node,enrolment_id,claim_token):
    targets=paths(node)
    scope={'node_id':node['id'],'revision':revision,'paths':targets}
    with db.transaction() if db.conn.autocommit else nullcontext():
        data=db.single('''select data from automation_enrolments
            where cid=%s and automation_id=%s and id=%s and data->>'claim_token'=%s
            and data->>'current_node_id'=%s for update''',cid,automation_id,enrolment_id,claim_token,node['id'])
        if data is None:
            raise falcon.HTTPConflict(title='Traffic split execution claim was lost')
        pending=data.get('traffic_split_choice') or {}
        if not isinstance(pending,dict):
            raise falcon.HTTPBadRequest(title='Saved traffic split choice is invalid')
        if all(pending.get(k)==v for k,v in scope.items()):
            selected=pending.get('path_index')
            if type(selected) is not int or not 0<=selected<len(targets):
                raise falcon.HTTPBadRequest(title='Saved traffic split choice is invalid')
        else:
            selected=secrets.randbelow(len(targets))
            db.execute('''update automation_enrolments set data=data||%s
                where cid=%s and automation_id=%s and id=%s''',
                {'traffic_split_choice':dict(scope,path_index=selected)},cid,automation_id,enrolment_id)
    return selected,targets[selected]
