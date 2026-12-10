"""Opt-in A09 actual-browser DOM worksheet for two pinned fictional catalogues."""
from base64 import b64encode
from hashlib import sha256
from http.server import HTTPServer
from pathlib import Path
import json
import fixed_browser_preview as fixed

PATH = "/browser-compare"
JS = Path(__file__).with_name("browser_compare.js")
HTML = b"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>A09 fictional browser comparison</title>
<style>body{font:1rem/1.5 system-ui;max-width:62rem;margin:1.2rem auto;padding:0 1rem;color:#172033;background:#fff}fieldset{display:grid;gap:.8rem}label,small{display:block}input{max-width:12rem}button,select,input{font:inherit}button{margin:.5rem 0;padding:.45rem}td,th{text-align:left;padding:.45rem;border-bottom:1px solid #778290}pre{white-space:pre-wrap;overflow-wrap:anywhere}#table-wrap{overflow:auto}:focus-visible{outline:3px solid #1856a3}</style>
<main><h1>Compare fixed fictional catalogues</h1>
<p>No checkout, account, or message. This page reads only two pinned fictional catalogue documents on this loopback service. Taxes, shipping, stock and actual prices are unknown.</p>
<fieldset><legend>Pretax comparison</legend>
<div><label for="qty">Packs (1 to 50)</label><input id="qty" type="number" inputmode="numeric" min="1" max="50" step="1" value="3"></div>
<div><label for="budget">Pretax cap in USD cents (1 to 9,999,999)</label><input id="budget" type="number" inputmode="numeric" min="1" max="9999999" step="1" value="1800"></div>
</fieldset><button type="button" id="compare">Compare fictional catalogues</button>
<p id="status" role="status">No comparison yet.</p>
<div id="table-wrap" role="region" aria-label="Fictional offer comparison" tabindex="0" hidden><table>
<caption>Verified fictional offers in USD</caption><thead><tr><th scope="col">Vendor</th><th scope="col">Price per pack</th><th scope="col">Packs</th><th scope="col">Pretax subtotal</th><th scope="col">Fits cap</th></tr></thead><tbody id="rows"></tbody></table></div>
<div><label for="vendor">Fictional vendor for a local draft</label><select id="vendor" disabled><option value="">Choose a vendor</option><option value="cairn">Cairn</option><option value="rook">Rook</option></select></div>
<button type="button" id="draft" disabled>Generate local draft</button>
<section aria-labelledby="draft-title"><h2 id="draft-title">Local review draft, never sent</h2><pre id="draft-output"></pre></section>
<noscript><p>This opt-in comparison needs browser scripting. No actions are available.</p></noscript>
</main><script>__SCRIPT__</script></html>"""

class Handler(fixed.Static):
    def do_GET(self):
        if self.path != PATH:
            return super().do_GET()
        port = self.server.server_port
        if self.headers.get_all("Host") != [f"127.0.0.1:{port}"]:
            return self._reply(400, b"Use the exact loopback address.")
        body, policy = self.server.worksheet
        self.send_response(200)
        for name, value in (
            ("Content-Type","text/html; charset=utf-8"),("Content-Security-Policy",policy),
            ("X-Content-Type-Options","nosniff"),("Referrer-Policy","no-referrer"),
            ("Cache-Control","no-store"),("Content-Length",str(len(body)))):
            self.send_header(name,value)
        self.end_headers()
        self.wfile.write(body)

def worksheet(port):
    script = JS.read_bytes().replace(b"__PINS__",json.dumps(fixed.PIN,sort_keys=True).encode("ascii"))
    if b"</script" in script.lower():
        raise ValueError("Invalid worksheet script.")
    digest = b64encode(sha256(script).digest()).decode("ascii")
    origin = f"http://127.0.0.1:{port}"
    policy = fixed.CSP + f"; script-src 'sha256-{digest}'; connect-src {origin}/cairn {origin}/rook"
    return HTML.replace(b"__SCRIPT__",script), policy

def server():
    pages = fixed.build()  # validates both catalogue byte pins before opening the socket
    listener = HTTPServer(("127.0.0.1",0),Handler)
    try:
        listener.pages = pages
        listener.worksheet = worksheet(listener.server_port)
        return listener
    except Exception:
        listener.server_close()
        raise

if __name__=="__main__":
    with server() as listener:
        print(f"http://127.0.0.1:{listener.server_port}{PATH}",flush=True)
        try:listener.serve_forever()
        except KeyboardInterrupt:pass
