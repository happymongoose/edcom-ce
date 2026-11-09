import uuid
from test_base import TestBase


class TestContactStatus(TestBase):
    def setUp(self):
        super().setUp()
        self.cid=self.user_cookie['cid']
        self.email='ui-consent-'+uuid.uuid4().hex+'@example.invalid'
        self.headers={'X-Auth-UID':self.user_cookie['uid'],'X-Auth-Cookie':self.user_cookie['id']}
        self.lst=self.user_post('/api/lists',json={'name':'UI consent fixture'})
        self.user_post('/api/lists/'+self.lst['id']+'/feed',json={'email':self.email,'data':{'Name':'Owned person'}})
        self.addCleanup(self.cleanup)

    def cleanup(self):
        ident=self.db.single(f'select contact_id from contacts."contacts_{self.cid}" where email=%s',self.email)
        if ident:
            for prefix in ('contact_values_','contact_lists_'):
                self.db.execute(f'delete from contacts."{prefix}{self.cid}" where contact_id=%s',ident)
            self.db.execute(f'delete from contacts."contacts_{self.cid}" where contact_id=%s',ident)
        self.db.execute('delete from lists where id=%s',self.lst['id'])
        self.db.execute('delete from marketing_consent_events where email=%s',self.email)
        self.db.execute('delete from marketing_consent_states where email=%s',self.email)
        self.db.execute('delete from unsublogs where email=%s',self.email)

    def test_retained_complaint_and_unsubscribe_are_explained_without_resubscribing(self):
        self.db.execute('insert into unsublogs(cid,email,rawhash,unsubscribed,complained,bounced) values(%s,%s,0,true,true,false)',self.cid,self.email)
        result=self.simulate_get('/api/contacts',params={'search':self.email,'include_status':True},headers=self.headers)
        self.assertEqual(result.status_code,200,result.text)
        status=result.json['contacts'][0]['sending_status']
        self.assertEqual(status['label'],'Complaint recorded')
        self.assertIn('Unsubscribed',status['reasons'])
        self.assertTrue(status['delivery_blocked'])
        detail=self.user_get('/api/contactdata/'+self.email)
        self.assertTrue(detail['marketing_status']['unsubscribed'])
        self.assertTrue(self.db.single('select complained from unsublogs where cid=%s and email=%s',self.cid,self.email))

    def test_absence_of_restrictions_does_not_claim_new_consent(self):
        result=self.user_get('/api/contacts?include_status=true&search='+self.email)
        self.assertEqual(result['contacts'][0]['sending_status']['label'],'No recorded restrictions')
        self.assertNotIn('consented',result['contacts'][0]['sending_status'])

    def test_history_is_owned_bounded_and_omits_private_event_fields(self):
        for number in range(23):
            self.db.execute("insert into marketing_consent_events(cid,operation_id,email,event_type,occurred_at,data) values(%s,%s,%s,'consented',now(),%s)",self.cid,'ui-event-'+str(number),self.email,{'source':'Owned signup','secret':'PRIVATE SECRET'})
        self.db.execute("insert into marketing_consent_events(cid,operation_id,email,event_type,occurred_at,data) values(%s,'ui-foreign',%s,'withdrawn',now(),%s)",self.admin_cookie['cid'],self.email,{'source':'FOREIGN SOURCE'})
        path='/api/contactdata/'+self.email+'/consent-history'
        first=self.user_get(path)
        self.assertEqual(len(first['events']),20);self.assertTrue(first['has_more'])
        self.assertEqual(len(self.user_get(path+'?page=2')['events']),3)
        self.assertNotIn('PRIVATE SECRET',str(first));self.assertNotIn('FOREIGN SOURCE',str(first))
        self.assertEqual(self.simulate_get(path+'?page=-1',headers=self.headers).status_code,400)
        self.assertEqual(self.simulate_get(path).status_code,401)
        missing=self.simulate_get('/api/contactdata/missing@example.invalid/consent-history',headers=self.headers)
        self.assertEqual(missing.status_code,404)

    def test_people_filters_use_retained_restrictions_and_reject_unknown_sort(self):
        self.db.execute('insert into unsublogs(cid,email,rawhash,unsubscribed,complained,bounced) values(%s,%s,0,true,true,false)',self.cid,self.email)
        for reason,total in [('unsubscribed',1),('complained',1),('bounced',0),('excluded',0)]:
            response=self.simulate_get('/api/contacts',params={'search':self.email,'restriction':reason,'include_status':True,'sort':'name'},headers=self.headers)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json['total'],total)
        for values in ({'sort':'rawText'},{'restriction':'subscribed'}):
            self.assertEqual(self.simulate_get('/api/contacts',params=values,headers=self.headers).status_code,400)
        self.assertTrue(self.db.single('select complained from unsublogs where cid=%s and email=%s',self.cid,self.email))
