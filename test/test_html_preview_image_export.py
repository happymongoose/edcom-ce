import unittest
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlencode
from unittest.mock import Mock

from api.shared.html_sanitizer import sanitize_email_html
from api.shared.utils import generate_html


class Images(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.sources = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == 'img':
            self.sources.append(dict(attrs).get('src'))


class TestHTMLPreviewImageExport(unittest.TestCase):
    source = 'https://images.example.invalid/footer.png?v=2&color=blue'

    def preview(self, source=None, prefix=''):
        return prefix + '/api/htmlpreviewimage?' + urlencode({
            'url': self.source if source is None else source,
            'uid': 'fixture-user', 'cookieid': 'fixture-session', 'impersonate': 'fixture-customer',
        })

    def test_recovers_original_urls_from_relative_and_absolute_preview_urls(self):
        for prefix in ['', 'https://esp.example.invalid', '//esp.example.invalid']:
            with self.subTest(prefix=prefix):
                html = sanitize_email_html('<img alt="footer" src="' + escape(self.preview(prefix=prefix)) + '">')
                self.assertEqual(Images(html).sources, [self.source])
                self.assertNotIn('htmlpreviewimage', html)
                self.assertNotIn('fixture-', html)
                self.assertNotIn('cookieid', html)

    def test_regular_public_and_data_images_and_native_links_remain_unchanged(self):
        for source in [self.source, '/i/owned.png', 'data:image/png;base64,AA==']:
            with self.subTest(source=source):
                html = sanitize_email_html('<img src="' + escape(source) + '"><a href="{{!!unsublink}}">Leave</a>')
                self.assertEqual(Images(html).sources, [source])
                self.assertIn('href="{{!!unsublink}}"', html)

    def test_invalid_preview_targets_do_not_leak_session_urls_or_enable_active_content(self):
        for source in ['', 'javascript:alert(1)', 'data:text/html,owned', '//host.invalid/img.png',
                       'https://user:password@host.invalid/image.png', self.preview(), 'https://[invalid']:
            with self.subTest(case=source[:20]):
                html = sanitize_email_html('<img src="' + escape(self.preview(source)) + '" onerror="alert(1)"><script>alert(1)</script>')
                self.assertEqual(Images(html).sources, [''])
                self.assertNotIn('fixture-', html)
                self.assertNotIn('onerror', html)
                self.assertNotIn('<script', html)
        for query in ['uid=fixture-user&cookieid=fixture-session', 'url=https%3A%2F%2Fa.invalid&url=https%3A%2F%2Fb.invalid']:
            html = sanitize_email_html('<img src="/api/htmlpreviewimage?' + escape(query) + '">')
            self.assertEqual(Images(html).sources, [''])

    def test_shared_send_renderer_repairs_already_saved_top_level_and_nested_html_without_mutating_it(self):
        from copy import deepcopy
        saved = '<table><tr><td><img alt="footer" src="' + escape(self.preview()) + '"></td></tr></table>'
        for part in [
            {'type': 'HTML', 'html': saved},
            {'type': 'Columns', 'html': saved, 'parts': [[{'type': 'HTML', 'html': saved}], []]},
        ]:
            with self.subTest(type=part['type']):
                obj = {'cid': 'owned-fixture', 'type': '', 'parts': [part], 'bodyStyle': {'version': 3}}
                before = deepcopy(obj)
                html, _ = generate_html(Mock(), obj, 'test', 'unused', noopens=True, nolinks=True)
                self.assertEqual(Images(html).sources, [self.source])
                self.assertNotIn('htmlpreviewimage', html)
                self.assertNotIn('fixture-session', html)
                self.assertEqual(obj, before)
