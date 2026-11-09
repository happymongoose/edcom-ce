from test_base import TestBase
from api.shared.public_pages import public_page


def test_public_copy_is_escaped_and_has_no_external_dependencies():
    page=public_page('<script>unsafe</script>','<img src=x onerror=alert(1)>',True)
    assert '&lt;script&gt;' in page and '&lt;img' in page
    for forbidden in ('<script','<img','http://','https://','allow-scripts'):
        assert forbidden not in page
    assert 'name="viewport"' in page and 'method="post"' in page and 'name="confirm" value="1"' in page
    assert '<form' not in public_page('Complete','Saved')


class TestPublicPreferencePages(TestBase):
    def test_scanner_safe_confirmation_is_responsive_and_head_has_no_body(self):
        path='/l?t=unsub&c=ui-public-visual-control&u=ui-public-owned-control'
        get=self.simulate_get(path)
        self.assertEqual(get.status_code,200,get.text)
        self.assertIn('Unsubscribe from email',get.text)
        self.assertIn('name="viewport"',get.text)
        self.assertIn('method="post"',get.text)
        self.assertNotIn('https://',get.text)
        self.assertIn('no-store',get.headers['cache-control'])
        head=self.simulate_head(path)
        self.assertEqual(head.status_code,200);self.assertEqual(head.content,b'')
