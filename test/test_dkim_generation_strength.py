import base64
import test_base
from Crypto.PublicKey import RSA
class TestNewDKIMKeys(test_base.TestBase):
    def test_real_customer_domain_api_generates_2048_bits_and_hides_private_key(self):
        value=self.user_post('/api/clientdkim',json={'name':'new-dkim-key.fixture.invalid'})
        self.addCleanup(lambda:self.db.execute('delete from clientdkim where id=%s',value['id']))
        assert 'private' not in value['serverentry']
        public=RSA.import_key(base64.b64decode(value['serverentry']['value'].split('p=',1)[1]))
        assert public.size_in_bits()==2048 and not public.has_private()
    def test_real_admin_generation_task_keeps_public_private_pair_consistent(self):
        from api import backends
        from unittest.mock import patch
        import shortuuid
        owner=self.db.companies.add({'name':'DKIM task owner'});keyid=shortuuid.uuid();name='task.fixture.invalid'
        self.db.execute('insert into dkimentries(id,cid,data) values(%s,%s,%s)',keyid,owner,{'entries':{name:{}}})
        try:
            with patch.object(backends,'gather_complete',return_value=None):
                backends.dkim_generate.run(owner,name,'not-completing-fixture')
            entry=self.db.single("select data->'entries'->%s from dkimentries where id=%s",name,keyid)
            private=RSA.import_key(entry['private']);public=RSA.import_key(base64.b64decode(entry['txtvalue'].split('p=',1)[1]))
            assert private.size_in_bits()==2048 and private.n==public.n
        finally:
            self.db.execute('delete from dkimentries where id=%s',keyid)
            self.db.execute('delete from companies where id=%s',owner)
