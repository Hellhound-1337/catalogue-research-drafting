from contextlib import closing
from html.parser import HTMLParser
from http.client import HTTPConnection
import base64
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest
from urllib.parse import urlencode

ROOT=Path(__file__).resolve().parent


class Fields(HTMLParser):
    def __init__(self,raw):
        super().__init__()
        self.hidden={}
        self.feed(raw.decode())
    def handle_starttag(self,tag,attrs):
        args=dict(attrs)
        if tag=='input' and args.get('type')=='hidden':self.hidden[args['name']]=args['value']


class ColdLocalReview(unittest.TestCase):
    def test_one_actual_loopback_preview_confirm_export_and_close(self):
        with subprocess.Popen([sys.executable,'-B',str(ROOT/'local_review.py'),'--port','0'],cwd=ROOT,
                               stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as app:
            try:
                origin=app.stdout.readline().strip().rstrip('/')
                port=int(re.fullmatch(r'http://127\.0\.0\.1:([0-9]{1,5})',origin)[1])
                def req(path,values=None,host=origin):
                    h={'Origin':host,'Content-Type':'application/x-www-form-urlencoded'}
                    with closing(HTTPConnection('127.0.0.1',port,timeout=3)) as c:
                        c.request('GET' if values is None else 'POST',path,urlencode(values) if values is not None else '',h)
                        response=c.getresponse()
                        return response.status,dict(response.getheaders()),response.read()
                status,headers,body=req('/')
                self.assertEqual(status,200)
                self.assertIn(b'<mark>USD 7.65</mark>',body)
                self.assertIn(b'two different currency or pack-size observations are excluded',body)
                self.assertNotIn(b'<iframe',body)
                self.assertIn("default-src 'none'",headers['Content-Security-Policy'])
                self.assertEqual(headers['Referrer-Policy'],'same-origin')
                params=Fields(body).hidden | dict(purpose='Check custody in a fictional example',**{
                    'choose-0':'yes','note-0':'Consider the displayed ask only.','note-1':''})
                self.assertEqual(req('/preview',params,'https://other.invalid')[0],403)
                self.assertEqual(req('/preview',params,'null')[0],403)
                status,_,body=req('/preview',params)
                self.assertEqual(status,200)
                self.assertIn(b'Consider the displayed ask only.',body)
                self.assertIn(b'not an order',body)
                export=Fields(body).hidden
                self.assertEqual(req('/export',export)[0],400)
                raw=base64.urlsafe_b64decode(export['plan']).replace(b'displayed',b'updated')
                wrong=export | {'plan':base64.urlsafe_b64encode(raw).decode(),'confirmed':'yes'}
                self.assertEqual(req('/export',wrong)[0],409)
                status,headers,report=req('/export',export|{'confirmed':'yes'})
                self.assertEqual(status,200)
                self.assertIn('attachment;',headers['Content-Disposition'])
                actual=json.loads(report)
                self.assertEqual(actual['observed_range_cents'],[640,765])
                self.assertEqual(actual['excluded_incompatible_offers'],2)
                self.assertEqual(len(actual['notes']),1)
                note=actual['notes'][0]
                self.assertEqual(note['note'],'Consider the displayed ask only.')
                self.assertEqual(note['citation']['offer_id'],'binder-a')
                self.assertEqual(note['citation']['exact_catalogue_quote'],'Four folded binders, display ask USD 6.40.')
                self.assertEqual(actual['external_actions'],0)
                self.assertFalse(actual['submitted'])
                self.assertEqual(req('/order',export|{'confirmed':'yes'})[0],404)
            finally:
                app.terminate()
                app.wait(timeout=3)
        self.assertIsNotNone(app.poll())
