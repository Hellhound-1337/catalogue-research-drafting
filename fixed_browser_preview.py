"""Read-only bounded localhost preview of two fixed fictional A09 fixture pages."""
from argparse import Namespace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
import re
import a09,review_packet
HOME=Path(__file__).resolve().parent
PIN={"cairn":"db8fabcb1f74f2dc2f414d3da2196a7c1330355ac483746010d9f4e5ef7f4d35",
     "rook":"253b6cff0f583af39d2b9be5b3ca6de4486b7c7da2f103dcc9bd929272cb6e54"}
CSP="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'"
def build():
    out={}
    for key,digest in PIN.items():
        record=a09.verify_catalogue(key)
        p=HOME/"catalogue"/f"{key}.html"
        blob=p.read_bytes()
        if record["source_sha256"]!=digest or sha256(blob).hexdigest()!=digest:
            raise ValueError("Exact fictional fixture hash mismatch.")
        out[f"/{key}"]=blob
    def packet(q,v=None):
        result=review_packet.replay(Namespace(quantity=str(q),budget_cents="1800",vendor=None,draft_vendor=v,sku="A5-LINED",sort="subtotal"))
        return review_packet.render(result).encode()
    out["/comparison-1"]=packet(1)
    out["/comparison-3"]=packet(3)
    out["/review-rook-3"]=packet(3,"rook")
    out["/"]=b"""<!doctype html><html lang="en"><meta charset="utf-8"><title>A09 fixed fictional catalogue browser</title>
<main><h1>A09 fixed fictional catalogue browser</h1><p>Offline research only. All catalogue pages are fixed fictional fixtures. No submission action exists.</p><h2>Read fictional sources</h2>
<ul><li><a href="/cairn">Read Cairn fictional catalogue</a></li><li><a href="/rook">Read Rook fictional catalogue</a></li></ul><h2>Review static reports</h2>
<ul><li><a href="/comparison-1">Compare one pack</a></li><li><a href="/comparison-3">Compare three packs</a></li><li><a href="/review-rook-3">View fictional Rook review packet (three packs)</a></li></ul>
<p>The report pages are generated in memory with the unchanged existing offline comparator. Selecting a link only views a precomputed document.</p></main></html>"""
    return out
class Static(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def _reply(self,status,body):
        self.send_response(status)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Security-Policy",CSP)
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers();self.wfile.write(body)
    def do_GET(self):
        if self.headers.get_all("Host")!=[f"127.0.0.1:{self.server.server_port}"]:
            self._reply(400,b"Use the exact local address.");return
        doc=self.server.pages.get(self.path)
        self._reply(200,doc) if doc is not None else self._reply(404,b"Not a fixed fixture.")
def main():
    pages=build()
    with HTTPServer(("127.0.0.1",0),Static) as s:
        s.pages=pages
        print(f"http://127.0.0.1:{s.server_port}/",flush=True)
        try:s.serve_forever()
        except KeyboardInterrupt:pass
if __name__=="__main__":main()
