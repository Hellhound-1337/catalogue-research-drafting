import unittest
from unittest.mock import patch
from hashlib import sha256
from workbench import local, official, official_rows, page, search, FEED


class Workbench(unittest.TestCase):
    def test_fields_lines_attributes_and_script(self):
        text = '<h2>Materials</h2>\n<p>Reused &amp; renewable <a href="https://invalid.example">paper</a><script>SECRET</script></p>\n<p>Steel</p>'
        receipt, rows = local(text, 'Operator draft', 'p')
        self.assertEqual(receipt['sha256'], sha256(text.encode()).hexdigest())
        self.assertEqual(receipt['external_requests'], 0)
        self.assertEqual(search(rows, 'RENEWABLE paper'), [
            dict(field='p', location='HTML start line 2', text='Reused & renewable paper')])
        self.assertEqual(search(rows, 'SECRET'), [])
        self.assertEqual(search(rows, 'invalid.example'), [])

    def test_evidence_is_escaped_and_input_is_bounded(self):
        receipt, rows = local('<p>&lt;img src=x onerror=alert(1)&gt;</p>', '<label-canary>', 'all')
        rendered = page('nonce', (receipt, rows, 1))
        self.assertNotIn('<img src=x', rendered)
        self.assertNotIn('<label-canary>', rendered)
        with self.assertRaises(ValueError):
            local('<p>⛵</p>' * 6000, 'Label', 'all')
        with self.assertRaises(ValueError):
            search(rows, 'lorem ' * 9)

    def test_official_schema_labels_and_no_followup_fields(self):
        raw = b'time,mag,id,place,status,type,updated,url\n2025-01-01T00:00:00Z,4.7,us1234,Pacific,reviewed,earthquake,t0,https://invalid.example\n'
        receipt, rows = official_rows(raw, 'test time')
        self.assertEqual(receipt['sha256'], sha256(raw).hexdigest())
        self.assertEqual(receipt['source'], FEED)
        self.assertIn('us1234 / CSV line 2', rows[0]['location'])
        self.assertEqual(search(rows, 'pacific 4.7'), rows)
        self.assertNotIn('invalid.example', rows[0]['text'])
        with self.assertRaises(ValueError):
            official_rows(raw+raw.splitlines(keepends=True)[1], 'test time')

    @patch('workbench.build_opener')
    def test_one_exact_get_without_redirect(self, build):
        response = build.return_value.open.return_value.__enter__.return_value
        response.status = 200
        response.geturl.return_value = FEED
        response.read.return_value = b'time,mag,id,place,status,type,updated\n'
        receipt, rows = official()
        self.assertEqual(rows, [])
        self.assertEqual(receipt['external_requests'], 1)
        build.return_value.open.assert_called_once()
        req = build.return_value.open.call_args.args[0]
        self.assertEqual((req.full_url, req.get_method()), (FEED, 'GET'))
        self.assertIsNone(req.data)
        response.geturl.return_value = 'https://invalid.example'
        with self.assertRaises(ValueError):
            official()

    def test_visible_origin_and_coverage_distinguish_empty_from_no_hit(self):
        receipt,rows=local('<p>Local canary</p>', 'Attended excerpt', 'p')
        empty=page('nonce',(receipt,[],0))
        missed=page('nonce',(receipt,[],len(rows)))
        self.assertIn('Operator-supplied excerpt · zero provider requests',empty)
        self.assertIn('No searchable blocks matched',empty)
        self.assertIn('No records matched these words',missed)
        self.assertNotIn('Official USGS metadata · one',missed)
        feed_receipt,feed_rows=official_rows(b'time,mag,id,place,status,type,updated\n','test time')
        view=page('nonce',(feed_receipt,feed_rows,0))
        self.assertIn('Official USGS metadata · one fixed provider response',view)
        self.assertIn('not evidence that no earthquake occurred',view)
        self.assertIn('evidence_scope',view)

    def test_explicit_hidden_inert_and_void_subtrees_do_not_become_evidence(self):
        raw=('<p>Start<span hidden>CANARY 1</span> remains</p>\n'
             '<div hidden="false"><p>CANARY 2</p><img hidden><div><p>CANARY 3</p></div></div>\n'
             '<div INERT><p>CANARY 4</p></div>\n'
             '<br hidden><p>Closing visible label</p>\n')
        receipt, rows=local(raw,'Authored fixture','p')
        self.assertEqual([x['text'] for x in rows],['Start remains','Closing visible label'])
        self.assertEqual(search(rows,'canary'),[])
        self.assertEqual(rows[-1]['location'],'HTML start line 4')
        self.assertIn('not evaluated against CSS or a rendered page',page('nonce',(receipt,rows,len(rows))))
        _, malformed=local('<div hidden/><p>NO EVIDENCE</p></div><p>After</p>','Authored fixture','p')
        self.assertEqual([x['text'] for x in malformed],['After'])
