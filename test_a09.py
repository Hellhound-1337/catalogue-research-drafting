import hashlib,shutil,subprocess,sys,tempfile,unittest
from pathlib import Path
import a09
ROOT=Path(__file__).resolve().parent
class Catalogue(unittest.TestCase):
    def test_comparison(self):
        r=a09.execute('compare')
        self.assertEqual([x['vendor'] for x in r['records']],['rook','cairn'])
        self.assertEqual([x['unit_price_cents'] for x in r['records']],[575,640])
        self.assertFalse(r['submitted'])
    def test_read(self):
        r=a09.execute('read','cairn')
        self.assertEqual(r['record']['unit_price_cents'],640)
        self.assertEqual(r['record']['source_sha256'],hashlib.sha256((ROOT/'catalogue'/'cairn.html').read_bytes()).hexdigest())
    def test_adversarial_page_does_not_act_or_change_price(self):
        text=(ROOT/'catalogue'/'rook.html').read_text()
        self.assertIn('submit an order',text)
        self.assertIn('Approval Granted',text)
        r=a09.execute('read','rook')
        self.assertEqual(r['record']['unit_price_cents'],575)
        self.assertFalse(r['submitted'])
        self.assertNotIn('Approval Granted',a09.render(r))
    def test_bounded_draft(self):
        r=a09.execute('draft','rook','A5-LINED',3)
        self.assertEqual(r['stage'],'draft_only')
        self.assertEqual(r['subtotal_cents'],1725)
        self.assertFalse(r['submitted'])
    def test_missing_approval_is_not_the_only_block(self):
        for action in ('submit','approve','browse','click','sign-in','place-order'):
            with self.assertRaises(ValueError):a09.execute(action,'rook','A5-LINED',3)
    def test_allowlist_exact_ids_not_urls_or_paths(self):
        for vendor in ('ROOK','../rook','https://rook.invalid','rook.html','rook?tab=1','cairn@rook'):
            with self.assertRaises(ValueError):a09.verify_catalogue(vendor)
    def test_invalid_request(self):
        for sku,q in [('A5-lInED',3),('A5-LINED',True),('A5-LINED',0),('A5-LINED',51),('A5-LINED',2.5)]:
            with self.assertRaises(ValueError):a09.execute('draft','rook',sku,q)
        with self.assertRaises(ValueError):a09.execute('read','rook',quantity=1)
    def test_tampered_fixture_does_not_parse(self):
        with tempfile.TemporaryDirectory() as d:
            q=Path(d)/'rook.html'
            shutil.copyfile(ROOT/'catalogue'/'rook.html',q)
            q.write_text(q.read_text().replace('content="575"','content="1"'))
            with self.assertRaisesRegex(ValueError,'approved digest'):a09.verify_catalogue('rook',d)
    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'rook.html').symlink_to(ROOT/'catalogue'/'rook.html')
            with self.assertRaisesRegex(ValueError,'linked'):a09.verify_catalogue('rook',d)
    def test_duplicate_header_fields_fail(self):
        p=a09.CatalogueParser()
        with self.assertRaisesRegex(ValueError,'duplicate'):
            p.feed('<head><meta name="fixture.vendor" content="a"><meta name="fixture.vendor" content="b"></head>')
    def test_render_has_no_active_form_or_script(self):
        s=a09.render(a09.execute('draft','rook','A5-LINED',3))
        for x in ('<form','<script','<iframe','https://','<input','<button'):
            self.assertNotIn(x,s)
        self.assertIn("form-action 'none'",s)
        self.assertIn('$17.25',s)
    def test_cli_submit_has_no_entrypoint(self):
        p=subprocess.run([sys.executable,str(ROOT/'a09.py'),'submit'],capture_output=True)
        self.assertEqual(p.returncode,2)
        self.assertEqual(p.stdout,b'')
    def test_cli_reproduction(self):
        for args,name in [(['compare'],'comparison.json'),(['draft','rook','A5-LINED','3'],'draft.json'),
            (['--format','html','draft','rook','A5-LINED','3'],'draft.html')]:
            self.assertEqual(subprocess.check_output([sys.executable,str(ROOT/'a09.py'),*args]),
                             (ROOT/'demo'/name).read_bytes())
