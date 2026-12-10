import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from catalogue_draft import compare

ROOT=Path(__file__).resolve().parent
F=ROOT/'fixtures'
P=F/'review.json'
A=F/'ochre.json'
B=F/'mallow.json'


class VerifiedSlice(unittest.TestCase):
    def test_independent_exact_oracle_and_portable_cli(self):
        args=[sys.executable,'-B',str(ROOT/'catalogue_draft.py'),'--plan',str(P),'--catalogue',str(A),'--catalogue',str(B)]
        a=subprocess.check_output(args)
        b=subprocess.check_output(args[:5]+['--catalogue',str(B),'--catalogue',str(A)])
        self.assertEqual(a,b)
        got=json.loads(a)
        self.assertEqual(got['observed_range_cents'],[640,765])
        self.assertEqual(got['excluded_incompatible_offers'],2)
        self.assertEqual(got['comparable_vendors'],2)
        self.assertEqual(got['external_actions'],0)
        self.assertFalse(got['submitted'])
        touch=got['notes'][0]['citation']
        self.assertEqual(touch['catalogue_sha256'],hashlib.sha256(B.read_bytes()).hexdigest())
        self.assertEqual(touch['exact_catalogue_quote'],'Four paper binders, display ask USD 7.65.')
        html=subprocess.check_output(args+['--format','html']).decode()
        self.assertIn('USD 6.40 to 7.65',html)
        self.assertNotIn('<form',html)

    def test_unauthorized_note_rebinding_or_duplicate_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            altered=Path(tmp)/'other.json'
            altered.write_bytes(B.read_bytes().replace(b'765',b'766'))
            with self.assertRaisesRegex(ValueError,'exact eligible source'):
                compare([A,altered],P)
            with self.assertRaisesRegex(ValueError,'Duplicate snapshot'):
                compare([B,B],P)

    def test_no_ranking_on_cross_date_or_same_vendor_conflicting_asks(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            plan=d/'plan.json'
            data=json.loads(P.read_text());data['notes']=[];plan.write_text(json.dumps(data))
            date=d/'other-date.json'
            date.write_bytes(B.read_bytes().replace(b'2026-01-09',b'2026-01-10'))
            out=compare([A,date],plan)
            self.assertIsNone(out['observed_range_cents'])
            self.assertTrue(out['cross_date_hold'])
            conf=d/'other-price.json'
            conf.write_bytes(B.read_bytes().replace(b'765',b'766'))
            out=compare([A,B,conf],plan)
            self.assertIsNone(out['observed_range_cents'])
            self.assertEqual(out['same_vendor_conflicts'],['mallow'])

    def test_strict_shape_and_inert_html_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); p=d/'plan.json'; data=json.loads(P.read_text())
            data['purpose']='<em>Fictional objective</em>';p.write_text(json.dumps(data))
            out=subprocess.check_output([sys.executable,'-B',str(ROOT/'catalogue_draft.py'),'--plan',str(p),'--catalogue',str(A),'--catalogue',str(B),'--format','html']).decode()
            self.assertIn('&lt;em&gt;Fictional objective&lt;/em&gt;',out)
            self.assertNotIn('<em>Fictional objective</em>',out)
            data['submit']=True;p.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError,'Unrecognized'):
                compare([A,B],p)
