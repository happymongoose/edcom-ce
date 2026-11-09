"""Reusable customer image metadata. No public bucket enumeration or file deletion."""
import json,os,re,hashlib,warnings
from io import BytesIO
from PIL import Image
from pathlib import Path
from urllib.parse import urlsplit
import falcon
from .shared.crud import check_noadmin
from .shared.s3 import s3_size,s3_read,s3_write,InvalidObjectKey
from .shared.utils import get_webroot

KEY=re.compile(r'(?:[0-9a-f]{32}|[0-9a-f]{64})\.(?:jpg|jpeg|png|gif|webp)')
SOURCES=('campaigns','messages','templates','txntemplates','automation_emails')
def key(value):
    if not isinstance(value,str) or not KEY.fullmatch(value):
        raise falcon.HTTPBadRequest(title='Invalid library image')
    return value
def clean(value,limit,label):
    if not isinstance(value,str) or not value.strip() or len(value.strip())>limit or any(ord(c)<32 or ord(c)==127 for c in value):
        raise falcon.HTTPBadRequest(title='Invalid '+label)
    return value.strip()
def register(db,cid,object_key,name,legacy=False):
    key(object_key)
    name=clean(name.replace('\\','/').rsplit('/',1)[-1][:160] or 'Image',160,'image name')
    db.execute("""insert into image_library(cid,key,name,category,filename) values(%s,%s,%s,%s,%s)
        on conflict(cid,key) do update set archived=false,updated_at=now(),filename=coalesce(image_library.filename,excluded.filename)""",
        cid,object_key,name,'Legacy images' if legacy else 'Uncategorized',name)
def store(db,cid,data,extension,name):
    name=clean(name.replace('\\','/').rsplit('/',1)[-1][:160] or 'Image',160,'image name')
    bucket=os.environ['s3_imagebucket']
    old=hashlib.md5(data).hexdigest()+extension
    chosen=hashlib.sha256(data).hexdigest()+extension
    key(chosen)  # Reject unsupported library formats before publishing any bytes.
    prepared=preview_bytes(data,chosen)  # Complete decoding before any public write.
    try:
        if s3_size(bucket,old)==len(data) and s3_read(bucket,old)==data:chosen=old
    except FileNotFoundError:pass
    try:
        if s3_size(bucket,chosen)!=len(data) or s3_read(bucket,chosen)!=data:
            raise falcon.HTTPConflict(title='Stored image does not match its content identifier')
    except FileNotFoundError:s3_write(bucket,chosen,data)
    register(db,cid,chosen,name)
    prepare_preview(db,cid,chosen,data,prepared)
    return chosen
def present(row):
    object_key,name,category,tags,archived,*details=row
    width,height,size,thumbnail,filename=details if details else (None,None,None,None,None)
    return dict(key=object_key,name=name,category=category,tags=tags,archived=archived,
                url=get_webroot().rstrip('/')+'/i/'+object_key,width=width,height=height,bytes=size,
                filename=filename or name,thumbnail_url=get_webroot().rstrip('/')+'/i/'+thumbnail if thumbnail else None)

def preview_bytes(data,object_key):
    from .shared.image_upload import validate_image
    validate_image(data,object_key)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                width,height=image.size
                image.thumbnail((320,240))
                preview=image.convert('RGBA' if 'A' in image.getbands() else 'RGB')
                output=BytesIO();preview.save(output,format='WEBP',quality=78,method=2)
        content=output.getvalue()
    except (OSError,ValueError,Image.DecompressionBombError,Image.DecompressionBombWarning):
        raise falcon.HTTPBadRequest(title='Image could not be decoded')
    return width,height,content

def prepare_preview(db,cid,object_key,data=None,prepared=None):
    """Create a bounded first-frame preview; preserve the original byte for byte."""
    key(object_key)
    bucket=os.environ['s3_imagebucket']
    from .shared.image_upload import MAX_IMAGE_BYTES
    if data is None:
        if s3_size(bucket,object_key)>MAX_IMAGE_BYTES:raise falcon.HTTPPayloadTooLarge(title='Image is too large')
        data=s3_read(bucket,object_key)
    width,height,content=prepared if prepared is not None else preview_bytes(data,object_key)
    thumbnail='thumbnails/'+hashlib.sha256(content).hexdigest()+'.webp'
    try:
        if s3_read(bucket,thumbnail)!=content:raise falcon.HTTPConflict(title='Preview content identifier collision')
    except FileNotFoundError:s3_write(bucket,thumbnail,content)
    db.execute('update image_library set width=%s,height=%s,bytes=%s,thumbnail=%s where cid=%s and key=%s',width,height,len(data),thumbnail,cid,object_key)
def import_batch(db,cid,batch=25):
    # Source identifiers are fixed application tables, never request parameters.
    # Missing optional legacy tables are skipped, not guessed or globally searched.
    host=urlsplit(get_webroot()).netloc
    pattern=re.compile(r'https?://'+re.escape(host)+r'/i/((?:[0-9a-f]{32}|[0-9a-f]{64})\.(?:jpg|jpeg|png|gif|webp))(?=[\s"\x27<>?&#\\]|$)',re.I)
    scanned=added=0;seen=set()
    with db.transaction():
        db.execute("select pg_advisory_xact_lock(hashtextextended(%s,0))",'image-library:'+cid)
        for table in SOURCES:
            exists=db.single("select to_regclass(%s)",table)
            if not exists:continue
            db.execute("insert into image_library_imports(cid,source) values(%s,%s) on conflict do nothing",cid,table)
            cursor,complete=db.row("select last_id,complete from image_library_imports where cid=%s and source=%s",cid,table)
            if complete:continue
            rows=list(db.execute('select id,data from '+table+' where cid=%s and id>%s order by id limit %s',cid,cursor,batch-scanned))
            for ident,data in rows:
                encoded=json.dumps(data,ensure_ascii=False)
                # Decode the known serialized editor-document field before URL matching.
                raw=data.get('rawText') if isinstance(data,dict) else None
                if isinstance(raw,str) and raw.lstrip().startswith(('{','[')):
                    try:encoded+=' '+json.dumps(json.loads(raw),ensure_ascii=False)
                    except (ValueError,RecursionError):pass
                if len(encoded)>10*1024*1024:raise falcon.HTTPBadRequest(title='An older document is too large to index safely')
                for object_key in set(pattern.findall(encoded)):
                    if not KEY.fullmatch(object_key) or object_key in seen:continue
                    seen.add(object_key)
                    if len(seen)>500:raise falcon.HTTPBadRequest(title='Older image indexing exceeded its work limit')
                    if db.single('select key from image_library where cid=%s and key=%s',cid,object_key):continue
                    try:
                        path=Path(os.environ['s3_imagebucket'])/object_key
                        if path.is_symlink() or not path.is_file():continue
                        from .shared.image_upload import MAX_IMAGE_BYTES,validate_image
                        size=s3_size(os.environ['s3_imagebucket'],object_key)
                        if size>MAX_IMAGE_BYTES:continue
                        validate_image(s3_read(os.environ['s3_imagebucket'],object_key),object_key)
                    except (FileNotFoundError,InvalidObjectKey,falcon.HTTPBadRequest,falcon.HTTPPayloadTooLarge):continue
                    result=db.single("""insert into image_library(cid,key,name,category) values(%s,%s,%s,'Legacy images')
                        on conflict do nothing returning key""",cid,object_key,'Legacy image '+object_key[:8])
                    if result:added+=1
                cursor=ident;scanned+=1
            # The extra existence query avoids falsely completing a full batch.
            complete=not bool(db.single('select id from '+table+' where cid=%s and id>%s order by id limit 1',cid,cursor))
            db.execute("update image_library_imports set last_id=%s,complete=%s where cid=%s and source=%s",cursor,complete,cid,table)
            if scanned>=batch:break
        pending=db.single("select count(*) from image_library_imports where cid=%s and not complete",cid)
        # Tables not yet visited also remain pending.
        visited={x[0] for x in db.execute('select source from image_library_imports where cid=%s',cid)}
        remaining=any(db.single('select to_regclass(%s)',t) and t not in visited for t in SOURCES)
    return {'scanned':scanned,'added':added,'complete':not pending and not remaining}
class Collection:
    def on_get(self,req,resp):
        check_noadmin(req,True);db=req.context['db'];cid=db.get_cid()
        query=req.get_param('q') or ''
        category=req.get_param('category') or '';tag=req.get_param('tag') or ''
        if len(query)>160 or len(category)>80 or len(tag)>40:raise falcon.HTTPBadRequest(title='Filter is too long')
        offset=req.get_param_as_int('offset') or 0
        if not 0<=offset<=100000:raise falcon.HTTPBadRequest(title='Invalid page')
        archived=req.get_param('archived')=='true'
        where="""cid=%s and archived=%s and (%s='' or strpos(lower(name||' '||coalesce(filename,'')||' '||category||' '||array_to_string(tags,' ')),lower(%s))>0)
            and (%s='' or category=%s) and (%s='' or %s=any(tags))"""
        params=(cid,archived,query,query,category,category,tag,tag)
        rows=list(db.execute('select key,name,category,tags,archived,width,height,bytes,thumbnail,filename from image_library where '+where+' order by updated_at desc,key limit 49 offset %s',*params,offset))
        categories=[r[0] for r in db.execute('select distinct category from image_library where cid=%s order by category limit 200',cid)]
        tags=[r[0] for r in db.execute('select distinct unnest(tags) as tag from image_library where cid=%s order by tag limit 200',cid)]
        req.context['result']={'images':[present(r) for r in rows[:48]],'has_more':len(rows)>48,'categories':categories,'tags':tags}
class Single:
    def on_patch(self,req,resp,object_key):
        check_noadmin(req,True);db=req.context['db'];cid=db.get_cid();key(object_key)
        doc=req.context.get('doc')
        if not isinstance(doc,dict) or not doc or set(doc)-{'name','category','tags','archived'}:raise falcon.HTTPBadRequest(title='Invalid image details')
        values={}
        for field,limit in [('name',160),('category',80)]:
            if field in doc:values[field]=clean(doc[field],limit,field)
        if 'tags' in doc:
            if not isinstance(doc['tags'],list) or len(doc['tags'])>20:raise falcon.HTTPBadRequest(title='Use at most 20 tags')
            values['tags']=list(dict.fromkeys(clean(t,40,'tag').lower() for t in doc['tags']))
        if 'archived' in doc:
            if not isinstance(doc['archived'],bool):raise falcon.HTTPBadRequest(title='Invalid archive setting')
            values['archived']=doc['archived']
        row=db.row('update image_library set '+','.join(f+'=%s' for f in values)+',updated_at=now() where cid=%s and key=%s returning key,name,category,tags,archived,width,height,bytes,thumbnail,filename',*values.values(),cid,object_key)
        if not row:raise falcon.HTTPNotFound(title='Image not found')
        req.context['result']=present(row)
class Import:
    def on_post(self,req,resp):
        check_noadmin(req,True);db=req.context['db']
        req.context['result']=import_batch(db,db.get_cid())

class PreparePreviews:
    def on_post(self,req,resp):
        check_noadmin(req,True);db=req.context['db'];cid=db.get_cid()
        rows=list(db.execute('select key from image_library where cid=%s and thumbnail is null order by key limit 8',cid))
        for (object_key,) in rows:
            try:prepare_preview(db,cid,object_key)
            except (FileNotFoundError,InvalidObjectKey,falcon.HTTPBadRequest,falcon.HTTPPayloadTooLarge):
                # Unavailable legacy originals remain referenced but are not decoded forever.
                db.execute("update image_library set thumbnail='' where cid=%s and key=%s",cid,object_key)
        req.context['result']={'processed':len(rows),'complete':not bool(db.single('select 1 from image_library where cid=%s and thumbnail is null limit 1',cid))}
