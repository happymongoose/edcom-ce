"""Real Redis and Celery: CSV preparation and writes beat a statistics backlog."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from unittest.mock import patch
import uuid
import unittest
import test_base
from api import lists
from api.shared import contacts
from api.shared.tasks import HIGH_PRIORITY, LOW_PRIORITY
from api.shared.s3 import s3_write
from api.shared.utils import gather_init, redis_connect


class TestImportPriority(test_base.TestBase):
    @unittest.skipUnless(os.environ.get('EDCOM_DISPOSABLE_VOLUME_CHECK')=='1','Requires isolated Docker broker')
    def test_real_csv_import_finishes_before_waiting_statistics(self):
        self.assertEqual(contacts.dedupe_blocks.priority,HIGH_PRIORITY)
        self.assertEqual(contacts.write_block.priority,HIGH_PRIORITY)
        self.assertEqual(lists.refresh_bucket_active.priority,LOW_PRIORITY)
        cid=self.user_cookie['cid'];self.db.set_cid(cid)
        target=self.user_post('/api/lists',json={'name':'Owned priority CSV import'})['id']
        nonce=uuid.uuid4().hex;key='priority-fixture/'+nonce+'.csv';probe='import-priority-'+nonce
        emails=['priority-'+nonce+'-'+str(i)+'@example.invalid' for i in range(501)]
        s3_write(os.environ['s3_transferbucket'],key,('Email,First Name\n'+'\n'.join(e+',Priority' for e in emails)).encode())
        rdb=redis_connect();worker=None
        with tempfile.TemporaryDirectory() as directory:
            Path(directory,'import_worker.py').write_text("import json,os\nfrom api.app import tasks as app\nfrom celery.signals import task_prerun\nfrom api.shared.utils import redis_connect\n@task_prerun.connect\ndef record(task_id,task,**kwargs):\n redis_connect().rpush(os.environ['IMPORT_PRIORITY_PROBE'],json.dumps({'name':task.name,'priority':task.request.delivery_info.get('priority')}))\n")
            env=dict(os.environ,PYTHONPATH=directory+':/:/test',SYNC_TASKS='',development='',IMPORT_PRIORITY_PROBE=probe)
            with patch.dict(os.environ,{'SYNC_TASKS':'','development':''}):
                for _ in range(200):
                    gather=gather_init(self.db,'refresh_active',1)
                    lists.refresh_bucket_active.apply_async(args=(cid,0,1,gather,0))
                response=self.simulate_post('/api/lists/'+target+'/import',json={
                    'key':key,'colmap':['Email','First Name'],'override':False},headers={
                        'X-Auth-UID':self.user_cookie['uid'],'X-Auth-Cookie':self.user_cookie['id']})
                self.assertEqual(response.status_code,200,response.text)
            try:
                with open('/tmp/import-priority-worker.log','w') as log:
                    worker=subprocess.Popen(['celery','-A','import_worker.app','worker','--pool=solo','--concurrency=1',
                        '--queues=celery','--hostname=import-priority@fixture','--loglevel=WARNING','--without-gossip','--without-mingle','--without-heartbeat'],
                        env=env,stdout=log,stderr=subprocess.STDOUT)
                    deadline=time.monotonic()+60
                    while time.monotonic()<deadline:
                        count=self.db.single(f'''select count(*) from contacts."contact_lists_{cid}" where list_id=%s''',target)
                        data=self.db.single('select data from lists where id=%s',target)
                        if count==501 and not data.get('processing'):break
                        if worker.poll() is not None:self.fail('Isolated worker exited; see /tmp/import-priority-worker.log')
                        time.sleep(.1)
                    else:self.fail('CSV import did not become immediately usable')
                    observed=[json.loads(v) for v in rdb.lrange(probe,0,-1)]
                    names=[v['name'] for v in observed]
                    self.assertEqual(names[0],'api.shared.contacts.dedupe_blocks')
                    self.assertEqual(names[1:3],['api.shared.contacts.write_block']*2)
                    self.assertTrue(all(v['priority']==HIGH_PRIORITY for v in observed[:3]))
                    self.assertEqual(data['count'],501)
                    print('Priority acceptance: 501 contacts ready after preparation and two writes, ahead of 200 queued statistics jobs')
            finally:
                if worker and worker.poll() is None:worker.terminate();worker.wait(timeout=30)
                rdb.delete(probe)
                contacts.erase(self.db,cid,emails,unsublog=False)
                self.db.execute('delete from lists where id=%s',target)
