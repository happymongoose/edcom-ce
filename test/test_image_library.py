import hashlib,json
import io
from PIL import Image
from pathlib import Path
from api import image_library
from api.shared.utils import get_webroot
from test_image_upload_security import TestImageUploadSecurity as _Uploads

class TestImageLibrary(_Uploads):
    def test_previews_are_bounded_and_original_filename_remains_searchable_after_rename(self):
        stream=io.BytesIO();Image.new('RGB',(1600,1200),(80,90,100)).save(stream,format='PNG');original=stream.getvalue()
        response=self.multipart('original signature.png',original)
        self.assertEqual(response.status_code,200,response.text)
        image=self.browse().json['images'][0]
        self.assertEqual((image['width'],image['height'],image['bytes']),(1600,1200,len(original)))
        self.assertEqual((self.public/image['key']).read_bytes(),original)
        preview_key=image['thumbnail_url'].split('/i/',1)[1]
        with Image.open(self.public/preview_key) as preview:
            self.assertEqual(preview.format,'WEBP');self.assertLessEqual(preview.width,320);self.assertLessEqual(preview.height,240)
        self.assertEqual(self.change(image['key'],{'name':'Renamed team signature'}).status_code,200)
        found=self.browse(q='original signature.png').json['images']
        self.assertEqual([row['key'] for row in found],[image['key']])
        self.assertEqual(found[0]['filename'],'original signature.png')

    def test_preview_backfill_is_bounded_owned_and_does_not_follow_symlinks(self):
        key='b'*64+'.png';outside=self.root/'private.png';outside.write_bytes(self.image())
        (self.public/key).symlink_to(outside)
        self.db.execute("insert into image_library(cid,key,name) values(%s,%s,'Owned unavailable original')",self.user_cookie['cid'],key)
        foreign='c'*64+'.png'
        self.db.execute("insert into image_library(cid,key,name) values(%s,%s,'Private other account')",self.admin_cookie['cid'],foreign)
        try:
            result=self.simulate_post('/api/image-library/prepare-previews',json={},headers=self.headers)
            self.assertEqual(result.status_code,200,result.text)
            self.assertLessEqual(result.json['processed'],8)
            self.assertEqual(outside.read_bytes(),self.image())
            self.assertIsNone(self.db.single('select thumbnail from image_library where cid=%s and key=%s',self.admin_cookie['cid'],foreign))
            second=self.simulate_post('/api/image-library/prepare-previews',json={},headers=self.headers)
            self.assertTrue(second.json['complete'])
        finally:self.db.execute('delete from image_library where cid=%s and key=%s',self.admin_cookie['cid'],foreign)

    def setUp(self):
        super().setUp()
        self.cid=self.user_cookie['cid']
        self.db.execute('delete from image_library where cid=%s',self.cid)
        self.db.execute('delete from image_library_imports where cid=%s',self.cid)
    def browse(self,**params):
        return self.simulate_get('/api/image-library',params=params,headers=self.headers)
    def change(self,key,doc):
        return self.simulate_patch('/api/image-library/'+key,json=doc,headers=self.headers)
    def test_repeated_upload_reuses_bytes_and_customer_entry(self):
        data=self.image();a=self.multipart('signature.png',data);b=self.multipart('renamed.png',data)
        self.assertEqual(a.status_code,200,a.text);self.assertEqual(a.json,b.json)
        self.assertEqual(len([p for p in self.public.iterdir() if p.is_file()]),1)
        self.assertEqual(len(list((self.public/'thumbnails').iterdir())),1)
        result=self.browse().json
        self.assertEqual(len(result['images']),1)
        self.assertEqual(result['images'][0]['name'],'signature.png')
        self.assertEqual(result['images'][0]['url'],a.json['link'])
    def test_search_tags_categories_archive_and_restore_preserve_sent_url(self):
        response=self.multipart('signature.png',self.image());key=response.json['link'].rsplit('/',1)[1]
        patch=self.change(key,{'name':'Emma signature','category':'Signatures','tags':['Staff','staff',' Footer ']})
        self.assertEqual(patch.status_code,200,patch.text)
        self.assertEqual(patch.json['tags'],['staff','footer'])
        for params in [{'q':'EMMA'},{'category':'Signatures'},{'tag':'footer'},{'q':'staff'}]:
            self.assertEqual(len(self.browse(**params).json['images']),1)
        self.assertEqual(self.browse(q='%').json['images'],[])
        self.assertEqual(self.change(key,{'archived':True}).status_code,200)
        self.assertEqual(self.browse().json['images'],[])
        self.assertEqual(len(self.browse(archived='true').json['images']),1)
        self.assertEqual((self.public/key).read_bytes(),self.image())
        self.assertEqual(self.change(key,{'archived':False}).json['url'],response.json['link'])
    def test_customer_bound_listing_editing_and_metadata_filters(self):
        mine=self.multipart('Owned.png',self.image()).json['link'].rsplit('/',1)[1]
        foreign='a'*64+'.png'
        self.db.execute("insert into image_library(cid,key,name,category,tags) values(%s,%s,'Private foreign name','Foreign category',%s)",self.admin_cookie['cid'],foreign,['foreign-tag'])
        try:
            self.assertEqual(self.change(foreign,{'name':'stolen'}).status_code,404)
            result=self.browse().json
            self.assertEqual([r['key'] for r in result['images']],[mine])
            self.assertNotIn('Foreign category',result['categories']);self.assertNotIn('foreign-tag',result['tags'])
        finally:self.db.execute('delete from image_library where cid=%s and key=%s',self.admin_cookie['cid'],foreign)
    def test_unauthenticated_and_unimpersonated_administrator_are_rejected(self):
        self.assertEqual(self.simulate_get('/api/image-library').status_code,401)
        h={'X-Auth-UID':self.admin_cookie['uid'],'X-Auth-Cookie':self.admin_cookie['id']}
        self.assertEqual(self.simulate_get('/api/image-library',headers=h).status_code,401)
        h['X-Auth-Impersonate']=self.cid
        self.assertEqual(self.simulate_get('/api/image-library',headers=h).status_code,200)
    def test_invalid_metadata_and_pagination_are_refused(self):
        key=self.multipart('owned.png',self.image()).json['link'].rsplit('/',1)[1]
        for doc in [{'name':''},{'category':'x'*81},{'name':'bad\nname'},{'tags':'bad'},{'tags':['x'*41]},{'tags':['x']*21},{'tags':[{}]},{'archived':'true'},{'cid':'foreign'},{}]:
            self.assertEqual(self.change(key,doc).status_code,400,doc)
        for params in [{'offset':-1},{'offset':'bad'},{'q':'x'*161}]:
            self.assertEqual(self.browse(**params).status_code,400)
    def test_legacy_exact_byte_reuse_and_collision_never_overwrite(self):
        data=self.image();legacy=hashlib.md5(data).hexdigest()+'.png'
        (self.public/legacy).write_bytes(data)
        a=self.multipart('old signature.png',data);self.assertTrue(a.json['link'].endswith(legacy))
        (self.public/legacy).write_bytes(b'owned collision sentinel')
        b=self.multipart('new signature.png',data)
        self.assertEqual(b.status_code,200,b.text)
        self.assertTrue(b.json['link'].endswith(hashlib.sha256(data).hexdigest()+'.png'))
        self.assertEqual((self.public/legacy).read_bytes(),b'owned collision sentinel')
    def test_existing_sha256_mismatch_is_refused_without_overwrite(self):
        data=self.image();key=hashlib.sha256(data).hexdigest()+'.png'
        (self.public/key).write_bytes(b'owned collision sentinel')
        response=self.multipart('owned.png',data)
        self.assertEqual(response.status_code,409)
        self.assertEqual((self.public/key).read_bytes(),b'owned collision sentinel')
    def test_legacy_index_only_owns_referenced_valid_local_images_and_is_idempotent(self):
        data=self.image();key=hashlib.md5(data).hexdigest()+'.png';(self.public/key).write_bytes(data)
        unowned='e'*32+'.png';(self.public/unowned).write_bytes(data)
        invalid='f'*32+'.png';(self.public/invalid).write_bytes(b'not an image')
        escaped='d'*32+'.png';outside=self.root/'outside.png';outside.write_bytes(data);(self.public/escaped).symlink_to(outside)
        ident='image-library-owned-fixture'
        doc={'rawText':'<p>Legacy</p><img src="'+get_webroot()+'/i/'+key+'"><img src="https://foreign.invalid/i/'+unowned+'"><img src="'+get_webroot()+'/i/'+invalid+'"><img src="'+get_webroot()+'/i/'+escaped+'">'}
        self.db.execute('insert into txntemplates(id,cid,data) values(%s,%s,%s)',ident,self.cid,doc)
        try:
            self.db.set_cid(self.cid)
            for _ in range(100):
                result=image_library.import_batch(self.db,self.cid,batch=2)
                if result['complete']:break
            self.assertTrue(result['complete'])
            rows=self.browse().json['images']
            self.assertEqual([r['key'] for r in rows],[key])
            self.assertEqual(rows[0]['category'],'Legacy images')
            self.change(key,{'name':'My signature','category':'Signatures','archived':True})
            result=image_library.import_batch(self.db,self.cid)
            self.assertEqual(result['added'],0)
            self.assertEqual(self.browse(archived='true').json['images'][0]['name'],'My signature')
            self.assertEqual(outside.read_bytes(),data)
        finally:
            self.db.execute('delete from txntemplates where id=%s and cid=%s',ident,self.cid)
    def test_key_traversal_and_foreign_url_updates_are_refused(self):
        key=self.multipart('owned.png',self.image()).json['link'].rsplit('/',1)[1]
        self.assertEqual(self.change(key,{'url':'https://untrusted.invalid/'}).status_code,400)
        self.assertEqual(self.change('not-a-key',{'name':'bad'}).status_code,400)

    def test_serialized_editor_json_with_escaped_slashes_retains_provenance(self):
        data=self.image();key=hashlib.md5(data).hexdigest()+'.png';(self.public/key).write_bytes(data)
        ident='image-library-json-fixture'
        raw=json.dumps({'html':'<img src="'+get_webroot()+'/i/'+key+'">'}).replace('/','\\/')
        self.db.execute('insert into txntemplates(id,cid,data) values(%s,%s,%s)',ident,self.cid,{'rawText':raw})
        try:
            self.db.set_cid(self.cid)
            result=image_library.import_batch(self.db,self.cid)
            self.assertEqual([x['key'] for x in self.browse().json['images']],[key])
        finally:self.db.execute('delete from txntemplates where id=%s and cid=%s',ident,self.cid)
