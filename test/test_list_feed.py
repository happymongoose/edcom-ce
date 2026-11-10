import test_base

class TestListFeed(test_base.TestBase):

    def test_public_contact_id(self):
        from urllib.parse import quote

        lst = self.user_post('/api/lists', json={'name': 'public_contact_id'})
        email = 'public-id@example.test'
        user = self.db.users.get(self.user_cookie['uid'])
        headers = {'X-Auth-APIKey': user['apikey']}

        created = self.simulate_post(f'/api/lists/{lst["id"]}/feed',
                                     headers=headers, json={
            'email': email.upper(),
            'data': {'First Name': 'Original', 'contact_id': 'custom value'},
        })
        assert created.status_code == 200
        contact_id = created.json['contact_id']
        assert type(contact_id) is int
        assert created.json == {'email': email, 'result': 'ok', 'contact_id': contact_id}
        assert contact_id == self.db.single(
            f'select contact_id from contacts."contacts_{lst["cid"]}" where email=%s', email)

        updated = self.simulate_post(f'/api/lists/{lst["id"]}/feed',
                                     headers=headers, json={
            'email': email, 'data': {'First Name': 'Updated'},
        })
        assert updated.status_code == 200
        assert updated.json['contact_id'] == contact_id

        read = self.simulate_get('/api/contactdata/' + quote(email, safe=''), headers=headers)
        assert read.status_code == 200
        assert read.json['contact_id'] == contact_id
        assert read.json['email'] == email
        assert read.json['properties']['First Name'] == 'Updated'
        assert read.json['properties']['contact_id'] == 'custom value'
        assert read.json['lists'] == [lst['id']]

        missing = self.simulate_get('/api/contactdata/missing-id%40example.test', headers=headers)
        assert missing.status_code == 404

    def test_feed_without_contact_returns_null_id(self):
        lst = self.user_post('/api/lists', json={'name': 'excluded_contact_id'})
        email = 'excluded-id@example.test'
        self.user_post('/api/exclusion/e/add', json={'data': [email]})
        try:
            result = self.user_post(f'/api/lists/{lst["id"]}/feed', json={'email': email})
            assert result == {'email': email, 'result': 'ok', 'contact_id': None}
            assert self.db.single(
                f'select contact_id from contacts."contacts_{lst["cid"]}" where email=%s', email) is None
        finally:
            self.db.execute('delete from exclusions where cid=%s and item=%s', lst['cid'], email)

    def test_feed(self):
        email = 'barbara@petpsychic.com'

        result = self.user_post('/api/lists', json={
            "name": "test_feed"
        })

        assert result['name'].startswith('test_feed')

        lid = result['id']
        cid = result['cid']

        self.user_post(f'/api/lists/{lid}/feed', json={
            'email': email,
            'tags': ['buyer', 'shopper'],
            'data': {
                'First Name': 'Barbara',
                'Last Name': 'Test'
            }
        })

        result = self.user_post(f'/api/lists/{lid}/find', json={
            'operator': 'and',
            'parts': [{
                "type": "Info",
                "prop": "",
                "operator": "contains",
                "value": "",
            }],
            'sort': {
                'id': 'Email',
                'desc': False,
            }
        })

        assert result.get('complete')
        assert {
            k: result['result']['rows'][0][k]
            for k in ('Email', '!!tags', 'First Name', 'Last Name')
        } == {
            'Email': email,
            '!!tags': 'buyer,shopper',
            'First Name': 'Barbara',
            'Last Name': 'Test'
        }

        lst = self.db.lists.get(lid)

        assert lst['count'] == 1
        assert lst['used_properties'] == ['Email', 'First Name', 'Last Name']

        self.user_post(f'/api/lists/{lid}/feed', json={
            'email': email,
            'removetags': ['buyer'],
        })

        result = self.user_post(f'/api/lists/{lid}/find', json={
            'operator': 'and',
            'parts': [{
                "type": "Info",
                "prop": "",
                "operator": "contains",
                "value": "",
            }],
            'sort': {
                'id': 'Email',
                'desc': False,
            }
        })
        assert {
            k: result['result']['rows'][0][k]
            for k in ('Email', '!!tags', 'First Name', 'Last Name')
        } == {
            'Email': email,
            '!!tags': 'shopper',
            'First Name': 'Barbara',
            'Last Name': 'Test'
        }

        self.user_post(f'/api/lists/{lid}/feed', json={
            'email': email,
            'unsubscribe': True
        })

        assert self.db.single("select unsubscribed from unsublogs where cid = %s and email = %s", cid, email) == True
        result = self.user_post(f'/api/lists/{lid}/find', json={
            'operator': 'and',
            'parts': [{
                "type": "Info",
                "prop": "",
                "operator": "contains",
                "value": "",
            }],
            'sort': {
                'id': 'Email',
                'desc': False,
            }
        })
        assert result['result']['rows'][0]['Unsubscribed'] == 'true'

        lst = self.db.lists.get(lid)
        assert lst['unsubscribed'] == 1

        self.user_post(f'/api/lists/{lid}/feed', json={
            'email': email,
            'resubscribe': True
        })

        assert self.db.single("select unsubscribed from unsublogs where cid = %s and email = %s", cid, email) == True
        result = self.user_post(f'/api/lists/{lid}/find', json={
            'operator': 'and',
            'parts': [{
                "type": "Info",
                "prop": "",
                "operator": "contains",
                "value": "",
            }],
            'sort': {
                'id': 'Email',
                'desc': False,
            }
        })
        assert result['result']['rows'][0]['Unsubscribed'] == 'true'

        lst = self.db.lists.get(lid)
        assert lst['unsubscribed'] == 1

        self.db.execute(
            "insert into unsublogs (cid, email, rawhash, unsubscribed, complained, bounced) values (%s, %s, %s, false, false, true) on conflict (cid,email) do update set bounced=true",
            cid,
            email,
            999999999,
        )
        other_cid = "othercustomer"
        self.db.execute(
            "insert into unsublogs (cid, email, rawhash, unsubscribed, complained, bounced) values (%s, %s, %s, true, false, false)",
            other_cid,
            email,
            999999999,
        )

        self.user_post(f'/api/lists/{lid}/feed', json={
            'email': email,
            'resubscribe': True
        })

        assert self.db.single("select bounced from unsublogs where cid = %s and email = %s", cid, email) == True
        assert self.db.single('select props from contacts."contacts_'+cid+'" where email=%s',email)['Bounced']==['true']
        assert self.db.lists.get(lid)['bounced']==1
        assert self.db.single("select unsubscribed from unsublogs where cid = %s and email = %s", other_cid, email) == True
