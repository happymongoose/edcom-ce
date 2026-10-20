from unittest.mock import patch
import test_base


class TestBackupAdminRoutes(test_base.TestBase):
    def headers(self,cookie=None,**extra):
        cookie=cookie or self.admin_cookie
        return dict({'X-Auth-UID':cookie['uid'],'X-Auth-Cookie':cookie['id'],'X-Backup-Action':'1'},**extra)
    def test_overview_admin_only_and_impersonation_denied(self):
        with patch('api.backup_admin.bridge',return_value={'eligible':True}) as bridge:
            self.assertEqual(self.simulate_get('/api/admin/backups',headers=self.headers(self.user_cookie)).status_code,403)
            self.assertIn(self.simulate_get('/api/admin/backups',headers=self.headers(**{'X-Auth-Impersonate':self.user_cookie['cid']})).status_code,(401,403))
            bridge.assert_not_called()
            result=self.simulate_get('/api/admin/backups',headers=self.headers())
            self.assertEqual(result.status_code,200);self.assertIn('no-store',result.headers['cache-control'])
    def test_mutation_requires_explicit_header_and_matching_origin(self):
        with patch('api.backup_admin.bridge') as bridge:
            headers=self.headers();del headers['X-Backup-Action']
            self.assertEqual(self.simulate_post('/api/admin/backups/actions/backup',json={},headers=headers).status_code,403)
            self.assertEqual(self.simulate_post('/api/admin/backups/actions/backup',json={},headers=self.headers(Origin='https://attacker.test')).status_code,403)
            bridge.assert_not_called()
    def test_mutation_binds_actor_to_cookie_without_forwarding_cookie(self):
        with patch('api.backup_admin.bridge',return_value={'id':'job'}) as bridge:
            result=self.simulate_post('/api/admin/backups/actions/backup',json={'grant':'grant'},headers=self.headers())
            self.assertEqual(result.status_code,200)
            actor=bridge.call_args[0][2];self.assertEqual(len(actor['session']),64)
            self.assertNotEqual(actor['session'],self.admin_cookie['id'])
    def test_reauth_password_never_sent_to_host(self):
        with patch('api.backup_admin.bridge',side_effect=[{'ticket':'ticket'},{'grant':'ok'}]) as bridge,patch('api.backup_admin.bcrypt.checkpw',return_value=True):
            result=self.simulate_post('/api/admin/backups/actions/reauth',json={'password':'private-password'},headers=self.headers())
            self.assertEqual(result.status_code,200)
            self.assertNotIn('private-password',str(bridge.call_args_list))
            self.assertTrue(bridge.call_args_list[1][0][1]['valid'])
    def test_malformed_and_oversized_secret_body_not_logged(self):
        with patch('api.app.log') as log,patch('api.backup_admin.bridge') as bridge:
            for body in ('{"client_secret":"never-log-this"', '{"password":"'+'x'*131072+'"}'):
                result=self.simulate_post('/api/admin/backups/actions/reauth',body=body,
                    headers=self.headers(**{'Content-Type':'application/json'}))
                self.assertEqual(result.status_code,400)
            self.assertNotIn('never-log-this',str(log.mock_calls));bridge.assert_not_called()
    def test_public_oauth_callback_cannot_activate_connection(self):
        with patch('api.backup_admin.bridge',return_value={}) as bridge:
            result=self.simulate_get('/api/admin/backups/oauth/callback?state=state&code=code&hostname=eapi.pcloud.com')
            self.assertEqual(result.status_code,303)
            self.assertEqual(bridge.call_args[0][0],'oauth-callback')
            self.assertEqual(result.headers['referrer-policy'],'no-referrer')
