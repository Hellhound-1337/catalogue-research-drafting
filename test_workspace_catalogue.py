"""Exercise the integrated catalogue through the actual primary launch."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
from contextlib import closing
from hashlib import sha256
from html.parser import HTMLParser
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent


class LocalForm(HTMLParser):
    def __init__(self, raw):
        super().__init__()
        self.hidden = {}
        self.feed(raw.decode())

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'input' and attrs.get('type') == 'hidden':
            self.hidden[attrs['name']] = attrs['value']


class MountedCatalogue(unittest.TestCase):
    def test_primary_workspace_navigation_draft_and_download(self):
        with subprocess.Popen(
            [sys.executable, '-B', str(ROOT/'a09.py'), 'workspace', '--port', '0'],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        ) as app:
            try:
                origin = app.stdout.readline().strip()
                port = int(re.fullmatch(r'http://127.0.0.1:([0-9]{1,5})', origin)[1])

                def request(path, form=None):
                    h = {'Origin': origin, 'Content-Type': 'application/x-www-form-urlencoded'}
                    with closing(HTTPConnection('127.0.0.1', port, timeout=5)) as c:
                        c.request('GET' if form is None else 'POST', path,
                                  urlencode(form) if form is not None else '', h)
                        res = c.getresponse()
                        return res.status, dict(res.getheaders()), res.read()

                status, headers, home = request('/')
                self.assertEqual(status, 200)
                self.assertIn(b'href="/catalogue/"', home)
                self.assertIn("form-action 'self'", headers['Content-Security-Policy'])
                token = LocalForm(home).hidden['token']
                self.assertEqual(request('/official', {'token':token, 'query':''})[0], 400)

                fresh = '<h2>Archive shelf</h2>\n<p>Reused fiber board</p>\n<p>New metal bracket</p>'
                status, _, excerpt = request('/inspect', {
                    'token': token, 'label': 'Fictional shelf sheet', 'html': fresh,
                    'query': 'fiber board', 'field': 'p'
                })
                self.assertEqual(status, 200)
                self.assertIn(sha256(fresh.encode()).hexdigest().encode(), excerpt)
                self.assertIn(b'HTML start line 2', excerpt)

                status, _, review = request('/catalogue/')
                self.assertEqual(status, 200)
                self.assertIn(b'href="/"', review)
                self.assertIn(b'action="/catalogue/preview"', review)
                self.assertNotIn(b'action="/official"', review)
                fields = LocalForm(review).hidden | {
                    'purpose': 'Fictional asset custody review', 'choose-1': 'yes',
                    'note-0': '', 'note-1': 'Leave this comparable offer in the evidence draft.'
                }
                status, _, draft = request('/catalogue/preview', fields)
                self.assertEqual(status, 200)
                self.assertIn(b'USD 6.40 to 7.65', draft)
                self.assertIn(b'action="/catalogue/export"', draft)
                self.assertIn(b'not an order', draft)
                self.assertIn(b'Leave this comparable offer in the evidence draft.', draft)
                payload = LocalForm(draft).hidden
                self.assertEqual(request('/catalogue/export', payload)[0], 400)
                wrong = urlsafe_b64decode(payload['plan']).replace(b'custody', b'changed')
                self.assertEqual(request('/catalogue/export', payload | {
                    'plan': urlsafe_b64encode(wrong).decode(), 'confirmed': 'yes'
                })[0], 409)
                status, headers, raw = request('/catalogue/export', payload | {'confirmed':'yes'})
                self.assertEqual(status, 200)
                self.assertIn('attachment;', headers['Content-Disposition'])
                report = json.loads(raw)
                self.assertEqual(report['observed_range_cents'], [640,765])
                self.assertEqual(report['excluded_incompatible_offers'], 2)
                self.assertEqual(len(report['notes']), 1)
                note = report['notes'][0]
                matching = [o for o in report['observations'] if o['offer_id']==note['citation']['offer_id']]
                self.assertEqual(len(matching), 1)
                self.assertEqual(matching[0]['catalogue_sha256'], note['citation']['catalogue_sha256'])
                self.assertEqual(matching[0]['exact_catalogue_quote'], note['citation']['exact_catalogue_quote'])
                self.assertEqual(report['external_actions'], 0)
                self.assertIs(report['submitted'], False)
                self.assertEqual(request('/catalogue/order', payload | {'confirmed':'yes'})[0], 404)
                self.assertEqual(request('/export', payload | {'confirmed':'yes'})[0], 403)
            finally:
                app.terminate()
                app.wait(timeout=4)
        self.assertIsNotNone(app.poll())
