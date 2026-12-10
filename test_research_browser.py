import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent
APP=ROOT/"research_browser.py"
PLAN={"schema":"a09-fictional-catalogue-capture-v1","fictional":True,"currency":"USD",
      "pages":[{"id":"alpha","file":"alpha.html"},{"id":"beta","file":"beta.html"}]}


def html(label, price):
    return (f'<!doctype html><html><body><h1>Fictional tools</h1>\n'
            f'<article data-a09-id="pack" data-a09-vendor="{label}" data-a09-item="Pencil" '
            f'data-a09-unit-cents="{price}" data-a09-pack-count="3">Untrusted prose does not set price.</article>'
            '</body></html>')


class SafeBrowserBoundary(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir=Path(tmp.name)
        self.plan= self.dir/"research.json"
        self.write(PLAN)
        (self.dir/"alpha.html").write_text(html("Alpha",450))
        (self.dir/"beta.html").write_text(html("Beta",680))

    def write(self, p):
        self.plan.write_text(json.dumps(p))

    def start(self):
        proc=subprocess.Popen([sys.executable,"-B",str(APP),"--plan","research.json"],
                    cwd=self.dir,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        self.addCleanup(self.stop,proc)
        return proc

    @staticmethod
    def stop(proc):
        if proc.poll() is None:
            proc.terminate()
            proc.communicate(timeout=5)

    def bad(self):
        proc=self.start()
        out,stderr=proc.communicate(timeout=5)
        self.assertEqual(proc.returncode,2)
        self.assertEqual(out,"")
        return stderr

    def test_equal_pack_and_inert_only_captures(self):
        proc=self.start()
        url=proc.stdout.readline().strip()
        port=int(url.split(":")[-1].rstrip("/"))
        def local(path,method="GET",host=f"127.0.0.1:{port}"):
            conn=http.client.HTTPConnection("127.0.0.1",port,timeout=3)
            try:
                conn.request(method,path,headers={"Host":host})
                answer=conn.getresponse()
                return answer.status,answer.headers,answer.read().decode()
            finally:
                conn.close()
        code,headers,body=local("/")
        self.assertEqual(code,200)
        self.assertIn("Catalogue evidence notebook",body)
        self.assertIn(f"connect-src http://127.0.0.1:{port}/evidence/alpha http://127.0.0.1:{port}/evidence/beta",
                      headers["Content-Security-Policy"])
        code,headers,body=local("/evidence/alpha")
        self.assertEqual(code,200)
        self.assertIn("data-unit-cents=\"450\"",body)
        self.assertIn("data-source-line=\"2\"",body)
        self.assertNotIn("Untrusted prose",body)
        self.assertNotIn("<script",body)
        self.assertNotIn("connect-src",headers["Content-Security-Policy"])
        self.assertEqual(local("/evidence/unknown")[0],404)
        self.assertEqual(local("/evidence/alpha?x=1")[0],404)
        self.assertEqual(local("/evidence/alpha",host=f"localhost:{port}")[0],400)
        self.assertEqual(local("/evidence/alpha","POST")[0],501)

    def test_blocks_active_markup_and_navigable_inputs(self):
        for extra in ("<script></script>", "<form></form>", "<img>", '<p onclick="">Text</p>',
                      '<meta http-equiv="refresh" content="0">', '<a href="https://example.invalid">Read</a>'):
            (self.dir/"alpha.html").write_text(html("Alpha",450)+extra)
            self.assertIn("Active or navigable",self.bad())

    def test_denies_url_path_and_duplicate_page_bindings(self):
        for filename in ("https://example.invalid", "../alpha.html", "alpha.html"):
            self.write({**PLAN,"pages":[PLAN["pages"][0],{"id":"beta","file":filename}]})
            self.bad()
        self.write(PLAN)
        (self.dir/"alpha.html").unlink()
        (self.dir/"alpha.html").symlink_to(self.dir/"beta.html")
        self.bad()

    def test_false_scope_and_wrong_money_row_refused(self):
        self.write({**PLAN,"fictional":False})
        self.assertIn("fictional",self.bad())
        self.write(PLAN)
        (self.dir/"alpha.html").write_text(html("Alpha",-450))
        self.assertIn("Malformed",self.bad())
