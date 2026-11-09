"""Bounded, read-only workspace summaries. Never returns email bodies or secrets."""
import falcon
from datetime import datetime,timedelta


class Identity:
    def on_get(self,req,resp):
        if req.context.get('api'):raise falcon.HTTPForbidden(title='Sign in to view this workspace')
        db=req.context['db']
        name=db.single("select data->>'name' from companies where id=%s",db.get_cid())
        if name is None:raise falcon.HTTPForbidden(title='Workspace unavailable')
        resp.set_header('Cache-Control','no-store')
        req.context['result']={'name':name,'workspace':'administration' if req.context['admin'] else 'customer'}


class Overview:
    def on_get(self, req, resp):
        if req.context.get('api'):
            raise falcon.HTTPForbidden(title='Sign in to view this workspace')
        db = req.context['db']
        cid = db.get_cid()
        resp.set_header('Cache-Control', 'no-store')
        if req.context['admin']:
            count = db.single("select count(*) from companies where cid=%s and coalesce(data->>'admin','false')!='true'", cid)
            req.context['result'] = {'workspace': 'administration', 'customers': count}
            return
        # Materialise before any further query on the shared cursor.
        emails = list(db.execute("""select id, data->>'name', data->>'subject',
                data->>'modified', data->>'sent_at', data->>'scheduled_for'
            from campaigns where cid=%s
            order by coalesce(data->>'modified',data->>'created','') desc,id limit 6""", cid))
        journeys = list(db.execute("""select id,data->>'name',data->>'status',data->>'modified'
            from automations where cid=%s
            order by coalesce(data->>'modified',data->>'created','') desc,id limit 5""", cid))
        lists = db.single('select count(*) from lists where cid=%s', cid)
        domains=bool(db.single("select 1 from clientdkim where cid=%s and data->'verified'='true'::jsonb limit 1",cid))
        now=datetime.utcnow();week=(now-timedelta(days=7)).isoformat()+'Z'
        started=db.single("select count(*) from campaigns where cid=%s and data->>'sent_at'>=%s and data->>'sent_at'<=%s",cid,week,now.isoformat()+'Z')
        req.context['result'] = {
            'workspace': 'customer', 'list_count': lists,
            'setup':{'domain_verified':domains,'audience_added':bool(lists),'email_created':bool(emails)},
            'sending_summary':{'period':'Last 7 days','broadcasts_started':started},
            'emails': [{'id': row[0], 'name': row[1] or row[2] or 'Untitled email',
                        'modified': row[3], 'status': 'Sent' if row[4] else 'Scheduled' if row[5] else 'Draft'} for row in emails],
            'automations': [{'id': row[0], 'name': row[1] or 'Untitled automation',
                             'status': row[2] or 'draft', 'modified': row[3]} for row in journeys],
        }


class Search:
    def on_get(self, req, resp):
        if req.context.get('api'):
            raise falcon.HTTPForbidden(title='Sign in to search this workspace')
        query=(req.get_param('q') or '').strip()
        if len(query)>160:raise falcon.HTTPBadRequest(title='Search is too long')
        resp.set_header('Cache-Control','no-store')
        result=[]
        if len(query)>=2:
            db=req.context['db'];cid=db.get_cid()
            if req.context['admin']:
                rows=list(db.execute("select id,data->>'name' from companies where cid=%s and strpos(lower(coalesce(data->>'name','')),lower(%s))>0 order by lower(data->>'name'),id limit 12",cid,query))
                result=[{'type':'customer','id':ident,'name':name or 'Unnamed customer'} for ident,name in rows]
            else:
                for table,kind in [('campaigns','email'),('txntemplates','transactional'),('automations','automation')]:
                    rows=list(db.execute("select id,coalesce(nullif(data->>'name',''),data->>'subject','Untitled') from "+table+" where cid=%s and strpos(lower(coalesce(data->>'name','')||' '||coalesce(data->>'subject','')),lower(%s))>0 order by id limit 6",cid,query))
                    result.extend({'type':kind,'id':ident,'name':name} for ident,name in rows)
                people=list(db.execute(f'''select email from contacts."contacts_{cid}"
                    where strpos(lower(email),lower(%s))>0 order by email limit 6''',query))
                result.extend({'type':'person','id':email,'name':email} for email, in people)
        req.context['result']={'query':query,'results':result,'limited':True}


class Emails:
    def on_get(self,req,resp):
        from .shared.crud import check_noadmin
        check_noadmin(req)
        query=(req.get_param('q') or '').strip()
        kind=req.get_param('type') or 'all'
        status=req.get_param('status') or 'all'
        order=req.get_param('sort') or 'updated'
        page=req.get_param_as_int('page',min_value=1,max_value=100000) or 1
        if len(query)>160 or kind not in ('all','broadcast','transactional') or status not in ('all','draft','scheduled','sent','template') or order not in ('updated','name'):
            raise falcon.HTTPBadRequest(title='Invalid email filters')
        db=req.context['db'];cid=db.get_cid()
        # Only projected metadata crosses this boundary, never stored email HTML.
        source="""with emails as (
            select id,'broadcast' as kind,coalesce(nullif(data->>'name',''),data->>'subject','Untitled email') as name,
                data->>'subject' as subject,coalesce(data->>'modified',data->>'created','') as modified,
                case when coalesce(data->>'sent_at','')!='' then 'sent'
                     when coalesce(data->>'scheduled_for','')!='' then 'scheduled' else 'draft' end as status
            from campaigns where cid=%s
            union all
            select id,'transactional',coalesce(nullif(data->>'name',''),data->>'subject','Untitled template'),
                data->>'subject',coalesce(data->>'modified',data->>'created',''),'template'
            from txntemplates where cid=%s), filtered as (
            select * from emails where (%s='all' or kind=%s) and (%s='all' or status=%s)
            and strpos(lower(name||' '||coalesce(subject,'')),lower(%s))>0) """
        params=(cid,cid,kind,kind,status,status,query)
        total=db.single(source+'select count(*) from filtered',*params)
        pages=max(1,(total+24)//25);page=min(page,pages)
        ordering='lower(name),kind,id' if order=='name' else 'modified desc,kind,id'
        rows=list(db.execute(source+'select id,kind,name,subject,modified,status from filtered order by '+ordering+' limit 25 offset %s',*params,(page-1)*25))
        resp.set_header('Cache-Control','no-store')
        req.context['result']={'emails':[dict(zip(('id','type','name','subject','modified','status'),row)) for row in rows],
            'page':page,'pages':pages,'total':total,'page_size':25}
