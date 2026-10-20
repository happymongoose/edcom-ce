from unittest.mock import patch

import test_base


class TestBackupHealthRoutes(test_base.TestBase):
    def headers(self,cookie,**extra):
        return dict({'X-Auth-UID':cookie['uid'],'X-Auth-Cookie':cookie['id']},**extra)

    def test_admin_can_read_sanitised_health_but_customer_cannot(self):
        with patch('api.backup_health.health',return_value={'configured':True,'level':'danger','message':'Backup failed.'}) as read:
            customer=self.simulate_get('/api/admin/backup-health',headers=self.headers(self.user_cookie))
            self.assertEqual(customer.status_code,403);read.assert_not_called()
            admin=self.simulate_get('/api/admin/backup-health',headers=self.headers(self.admin_cookie))
            self.assertEqual(admin.status_code,200);self.assertEqual(admin.json['level'],'danger')
            self.assertIn('no-store',admin.headers['cache-control'])

    def test_impersonated_admin_cannot_read_backup_status(self):
        with patch('api.backup_health.health') as read:
            response=self.simulate_get('/api/admin/backup-health',headers=self.headers(self.admin_cookie,
                **{'X-Auth-Impersonate':self.user_cookie['cid']}))
            self.assertIn(response.status_code,(401,403));read.assert_not_called()
