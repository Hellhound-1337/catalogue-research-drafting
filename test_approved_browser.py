"""Tests without launching Chrome: projection, no-engine, and receipt integrity."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

import approved_browser as browser
import workbench


class BrowserScope(unittest.TestCase):
    def test_projection_excludes_destination_attributes_and_hidden_scope(self):
        html='<img src="https://not-a-source.invalid/asset"><p hidden>Not cited</p>\n<p>Paper &amp; <a href="https://not-a-source.invalid/">fiber</a></p>'
        receipt, markup=browser.prepare(html,'Fictional scope')
        self.assertEqual(receipt['sha256'],sha256(html.encode()).hexdigest())
        self.assertEqual(receipt['projection_sha256'],sha256(markup.encode()).hexdigest())
        self.assertIn('data-a09-field="p" data-a09-line="2"',markup)
        self.assertIn('Paper &amp; fiber',markup)
        self.assertNotIn('http',markup)
        self.assertNotIn('Not cited',markup)

    def test_active_or_redirecting_markup_stops_before_browser_starts(self):
        clean=('Right','<h2>Fictional note</h2>')
        for source in ('<form><p>Not supported</p></form>','<meta http-equiv="refresh" content="0">',
                       '<iframe title="Not approved"></iframe>'):
            with self.subTest(source=source),patch('approved_browser.subprocess.Popen') as spawn:
                with self.assertRaisesRegex(ValueError,'no browser was opened'):
                    browser.capture(object(),('Left',source),clean)
                spawn.assert_not_called()

    def test_missing_expected_runtime_has_no_server_fallback(self):
        with patch('approved_browser.subprocess.Popen') as spawn:
            with self.assertRaisesRegex(browser.Unavailable,'no approved Playwright'):
                browser.capture(None,('Left','<p>Left sample</p>'),('Right','<p>Right sample</p>'))
            spawn.assert_not_called()
        markup=workbench.page('test')
        self.assertIn('was not enabled',markup)
        self.assertIn('<button disabled>Capture and compare two local excerpts',markup)
        self.assertNotIn('<button>Capture and compare two local excerpts',markup)
        with self.assertRaises(ValueError):
            workbench.compare_local(('Left','<p>x</p>'),('Right','<p>y</p>'),'unknown','')

    def test_local_draft_cites_first_each_and_rejects_amended_bytes(self):
        key=b'a09-test-only'
        source=dict(source='Left fixture',sha256='a'*64,projection_sha256='b'*64,
                    captured_url='http://127.0.0.1/a09-approved-excerpt/left')
        report=dict(sources=[dict(source=source,shown=[dict(field='p',location='HTML start line 2',text='One'),
                    dict(field='p',location='HTML start line 3',text='Two')])], status='Overlap only',
                    query='fiber',field='p',browser_capture={'external_requests':0})
        from test_workspace_catalogue import LocalForm
        form=LocalForm(browser.signed_draft(report,key).encode()).hidden
        with self.assertRaisesRegex(ValueError,'explicitly confirm'):
            browser.validated_draft(form,key)
        signed=form|{'confirmed':'yes'}
        parsed=json.loads(browser.validated_draft(signed,key))
        self.assertEqual(parsed['selected_visible_evidence'][0]['quotation']['text'],'One')
        self.assertFalse(parsed['submitted'])
        raw=urlsafe_b64decode(signed['reviewed']).replace(b'One',b'Two')
        with self.assertRaisesRegex(ValueError,'no longer matches'):
            browser.validated_draft(signed|{'reviewed':urlsafe_b64encode(raw).decode()},key)
        with self.assertRaises(ValueError):
            browser.validated_draft(signed,b'another-running-server')
