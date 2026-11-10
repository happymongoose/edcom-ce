"""Server-owned tracked-link actions. Never accept tag commands from click parameters."""
import hashlib,json,re
from contextlib import nullcontext
from html.parser import HTMLParser
import falcon

ATTRS=('data-edcom-add-tags','data-edcom-remove-tags')
STRIP=re.compile(r'''\s+data-edcom-(?:add|remove)-tags\s*=\s*(["']).*?\1''',re.I|re.S)

def tags(value):
    from .shared.utils import fix_tag
    if not isinstance(value,list) or len(value)>20:
        raise falcon.HTTPBadRequest(title='Link actions allow up to 20 tags per action')
    result=[]
    for tag in value:
        if not isinstance(tag,str) or not tag.strip() or len(tag)>128 or fix_tag(tag)!=tag.lower().strip():
            raise falcon.HTTPBadRequest(title='Invalid link action tag')
        tag=fix_tag(tag)
        if tag not in result:result.append(tag)
    return result

def actions_from_anchor(anchor):
    class Parser(HTMLParser):
        attrs=None
        def handle_starttag(self,name,attrs):
            if name.lower()=='a':self.attrs=attrs
    p=Parser();p.feed(anchor)
    if p.attrs is None and any(name in anchor.lower() for name in ATTRS):
        raise falcon.HTTPBadRequest(title='Malformed link action attributes')
    pairs=p.attrs or []
    if any(sum(1 for key,_ in pairs if key==name)>1 for name in ATTRS):
        raise falcon.HTTPBadRequest(title='Duplicate link action attributes')
    values=dict(pairs);actions={}
    for name,kind in zip(ATTRS,('add','remove')):
        raw=values.get(name,'[]')
        if not isinstance(raw,str) or len(raw)>4096:
            raise falcon.HTTPBadRequest(title='Link action metadata exceeds its limit')
        try:value=json.loads(raw)
        except (ValueError,TypeError):raise falcon.HTTPBadRequest(title='Invalid link action metadata')
        actions[kind]=tags(value)
    if set(actions['add']) & set(actions['remove']):
        raise falcon.HTTPBadRequest(title='A link cannot add and remove the same tag')
    return actions if actions['add'] or actions['remove'] else None

def cache_scope(cid,message_id,actions):
    # links.campaign is an opaque compilation cache discriminator. Keep its old
    # uniqueness contract and logical index, while giving changed rules fresh IDs.
    signature=hashlib.sha256(json.dumps([cid,actions],sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return message_id+':link-actions:'+signature

def apply(db,message_id,link_id,email,sender_cid):
    if not link_id or not link_id.startswith('la-') or message_id=='test':return False
    row=db.row('''select a.cid,a.message_id,a.actions from link_tag_actions a
        join links l on l.id=a.link_id where a.link_id=%s and l.track=true''',link_id)
    if not row:return False
    cid,scope,actions=row
    if scope!=message_id:return False
    from .delivery_admission import owner
    if owner(db,message_id)!=cid:return False
    parent=db.single('select cid from companies where id=%s',cid)
    if sender_cid not in (cid,parent):return False
    # Deleted/archived marketing messages must not regain operational effects.
    for table in ('campaigns','messages'):
        archived=db.single('select data->\'archived\' from '+table+' where id=%s and cid=%s',message_id,cid)
        if archived is True:return False
    email=email.strip().lower()
    contact=db.single(f'select contact_id from contacts."contacts_{cid}" where lower(email)=%s',email)
    if contact is None:return False
    step=db.row('select node_type,contact_id,data from automation_step_runs where id=%s',message_id)
    if step and (step[0]!='send_email' or step[1]!=contact or not step[2].get('sent')):return False
    add,remove=tags(actions.get('add')),tags(actions.get('remove'))
    if set(add)&set(remove):raise falcon.HTTPBadRequest(title='Invalid saved link actions')
    from .shared.contacts import update_tags
    from .shared.webhooks import send_webhooks
    events=[]
    with db.transaction() if db.conn.autocommit else nullcontext():
        update_tags(db,cid,[email],add+['-'+tag for tag in remove],events,
            automation_trigger_source={'type':'email_link_click','message_id':message_id,'link_id':link_id})
    if events:send_webhooks(db,cid,events)
    return True
