"""Attend a fixed-fiction catalogue review through a loopback-only HTML UI."""
import argparse
import base64
from hashlib import sha256
from hmac import compare_digest, digest as sign
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
import secrets
from urllib.parse import parse_qs

import catalogue_draft as core

FIXTURES = Path(__file__).resolve().parent/'fixtures'
PATHS = tuple(FIXTURES/name for name in ('ochre.json','mallow.json'))
PINNED = (
    'b7b80f34dbc0b3ba54b1c0176e90ffdf6e4bc2daad4bad07a94fbe2e38326256',
    'c58035e19597a47c919dd6330b65c237b60085d0fc57353afe521997030e60f9',
)
STYLE = """body{background:#eff4f7;color:#142834;font:1rem/1.55 system-ui;margin:auto;max-width:62rem;padding:1rem}
section,header,form{background:white;border:1px solid #9db0bb;border-radius:.45rem;padding:1rem;margin:.8rem 0}
h1,h2,h3,p{margin:.25em 0 .65em}fieldset{margin:.75rem 0;border:1px solid #9db0bb}
cite,code{overflow-wrap:anywhere}label{display:block;font-weight:600}textarea,input,button{font:inherit;max-width:100%;box-sizing:border-box}
textarea,input[type=text]{display:block;width:min(100%,44rem)}button{padding:.4rem;min-height:2.5rem}:focus-visible{outline:3px solid #145481;outline-offset:3px}
q,mark{background:#fff1b9;color:#26303d}"""
CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"


def json_bytes(payload):
    return (json.dumps(payload,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n').encode()


def checked_plan(purpose, notes=()):
    return dict(schema='a09-local-review-plan-v1',item='paper-binder',unit='pack',
                pack_count=4,currency='USD',purpose=purpose,notes=list(notes))


def report_for(plan):
    for path, sha in zip(PATHS,PINNED,strict=True):
        if core.catalog(path)[0]!=sha:
            raise ValueError('An authored snapshot no longer matches its pinned hash. No review exported.')
    raw = json_bytes(plan)
    report = core.compare_plan(PATHS,raw,plan)
    if tuple(sorted(s['snapshot_sha256'] for s in report['source_receipts']))!=tuple(sorted(PINNED)):
        raise ValueError('Catalogue changed during review. No draft exported.')
    return raw,report


def authentication(secret,plan_raw,report):
    return sign(secret,plan_raw+sha256(json_bytes(report)).digest(),'sha256').hex()


def page(title, body):
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><style>{STYLE}</style><main>{body}</main></html>'''


def evidence_cards(report, editing=False):
    cards=[]
    for index,o in enumerate(report['observations']):
        e=lambda s:escape(str(s),quote=True)
        body=(f'<h3>{e(o["vendor"])} · {e(o["offer_id"])}</h3>'
              f'<p><mark>{e(report["currency"])} {core.money(o["ask_cents"])}</mark> per four-pack · observed {e(o["observation_date"])}.</p>'
              f'<p>Exact fixture quote: <q>{e(o["exact_catalogue_quote"])}</q></p><p>Snapshot SHA-256 <code>{e(o["catalogue_sha256"])}</code></p>')
        if editing:
            body+=(f'<label><input type="checkbox" name="choose-{index}" value="yes"> Include a note anchored to this offer</label>'
                   f'<label for="note-{index}">Note for {e(o["offer_id"])}</label>'
                   f'<textarea id="note-{index}" name="note-{index}" rows="2" maxlength="250"></textarea>')
            cards.append('<fieldset><legend>Eligible fictional offer</legend>'+body+'</fieldset>')
        else:
            cards.append('<section>'+body+'</section>')
    return ''.join(cards)


def workbench_link(prefix):
    return '<nav aria-label="Research workbench"><a href="/">Back to source evidence workbench</a></nav>' if prefix else ''


def start(report, token, prefix=''):
    return page('Offline catalogue review',f'''{workbench_link(prefix)}<header><h1>Offline catalogue review</h1>
<p>Review verified-byte fictional fixtures only. No external browsing, submitting or buying. Include only invented note data.</p></header>
<form method="post" action="{prefix}/preview"><h2>Draft evidence for one comparable pack</h2>
<input type="hidden" name="token" value="{escape(token)}">
<label for="purpose">Review purpose</label><input id="purpose" name="purpose" type="text" required maxlength="180" value="Fictional classroom inventory review">
<p>Comparing exact USD four-packs only; two different currency or pack-size observations are excluded. A table entry is a displayed fictional ask, not availability.</p>
{evidence_cards(report,True)}
<button>Preview the evidence draft</button></form>''')


def preview(report, raw, sig, prefix=''):
    e=lambda s:escape(str(s),quote=True)
    notes=''.join(f'<li>{e(n["note"])} · {e(n["citation"]["offer_id"])} / <code>{e(n["citation"]["catalogue_sha256"])}</code></li>' for n in report['notes'])
    lo,hi=report['observed_range_cents']
    return page('Review draft before export',f'''{workbench_link(prefix)}<header><h1>Review draft before export</h1>
<p>{e(report["purpose"])}</p><p><strong>USD {core.money(lo)} to {core.money(hi)}</strong> per imaginary four-pack, two distinct fictional sources with the same observation date.</p>
<p>{report["excluded_incompatible_offers"]} incompatible offers excluded. No external actions; not an order.</p></header>
{evidence_cards(report)}
<section><h2>Selected source-pinned notes</h2>{f'<ol>{notes}</ol>' if notes else '<p>No notes selected.</p>'}</section>
<form method="post" action="{prefix}/export"><input type="hidden" name="plan" value="{base64.urlsafe_b64encode(raw).decode()}">
<input type="hidden" name="review" value="{e(sig)}">
<label><input name="confirmed" type="checkbox" value="yes" required> I reviewed this local evidence draft.</label>
<button>Download reviewed evidence JSON</button></form><p><a href="{prefix}/">Start a new draft</a></p>''')


class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    route_prefix=''

    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def log_message(self,*args):
        pass

    def output(self,status,body,download=False):
        data=body if type(body) is bytes else body.encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8' if download else 'text/html; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',CSP)
        self.send_header('X-Content-Type-Options','nosniff')
        # Preserve a literal same-origin Origin for native form POSTs. The
        # policy, exact Origin guard and CSP never refer to other origins.
        self.send_header('Referrer-Policy','same-origin')
        if download:self.send_header('Content-Disposition','attachment; filename="a09-reviewed-fictional-evidence.json"')
        self.end_headers()
        self.wfile.write(data)

    def refuse(self,status,message):
        self.output(status,page('Review not processed',f'<h1>Review not processed</h1><p role="alert">{escape(message)}</p><p><a href="{self.route_prefix}/">Return to review</a></p>'))

    def allowed(self,post=False):
        origin='http://'+self.server.host
        return (self.headers.get_all('Host')==[self.server.host]
                and self.headers.get('Sec-Fetch-Site')!='cross-site'
                and (not post or self.headers.get_all('Origin')==[origin]))

    def do_GET(self):
        if not self.allowed():
            self.refuse(403,'Use the shown loopback address.');return
        if self.path!=self.route_prefix+'/':
            self.refuse(404,'No such local view.');return
        try:
            _,report=report_for(checked_plan('Fictional classroom inventory review'))
            self.output(200,start(report,self.server.token,self.route_prefix))
        except (ValueError,OSError):
            self.refuse(409,'The pinned fictional catalogue could not be verified.')

    def do_POST(self):
        if not self.allowed(True):
            self.refuse(403,'Use the exact same-origin local form.');return
        if self.path not in (self.route_prefix+'/preview',self.route_prefix+'/export'):
            self.refuse(404,'No such local review action.');return
        lengths=self.headers.get_all('Content-Length') or []
        if (len(lengths)!=1 or re.fullmatch(r'[0-9]{1,4}',lengths[0]) is None or not 1<=int(lengths[0])<=8192
            or self.headers.get_content_type()!='application/x-www-form-urlencoded' or self.headers.get('Transfer-Encoding')):
            self.refuse(400,'Only bounded local form data is accepted.');return
        try:
            size=int(lengths[0]); data=self.rfile.read(size)
            if len(data)!=size:raise ValueError('Incomplete local review form.')
            fields=parse_qs(data.decode('ascii'),keep_blank_values=True,strict_parsing=True,max_num_fields=6,errors='strict')
            if any(len(v)!=1 for v in fields.values()):raise ValueError('Duplicate form values are not accepted.')
            form={k:v[0] for k,v in fields.items()}
            if self.path==self.route_prefix+'/preview':
                if not {'purpose','token','note-0','note-1'}<=form.keys()<={'purpose','token','note-0','note-1','choose-0','choose-1'}:
                    raise ValueError('Use the two shown offers and the supplied note controls.')
                if not compare_digest(form['token'].encode(),self.server.token.encode()):
                    self.refuse(403,'This form does not belong to the running local review.');return
                _, report=report_for(checked_plan(form['purpose']))
                notes=[]
                for i,obs in enumerate(report['observations']):
                    flag=form.get(f'choose-{i}')
                    text=form[f'note-{i}']
                    if flag is not None and flag!='yes':raise ValueError('Use the shown note selection checkboxes.')
                    if flag is None:
                        if text.strip():raise ValueError('Select the offer checkbox before including its note.')
                        continue
                    notes.append(dict(source_sha256=obs['catalogue_sha256'],offer_id=obs['offer_id'],text=text))
                raw,review=report_for(checked_plan(form['purpose'],notes))
                self.output(200,preview(review,raw,authentication(self.server.key,raw,review),self.route_prefix))
            else:
                if form.keys()!={'plan','review','confirmed'} or form['confirmed']!='yes':
                    raise ValueError('Review and explicitly confirm the local evidence draft first.')
                raw=base64.b64decode(form['plan'],altchars=b'-_',validate=True)
                plan=json.loads(raw.decode('utf-8'),object_pairs_hook=core.no_duplicates)
                rebuilt,report=report_for(plan)
                if raw!=rebuilt or not compare_digest(form['review'].encode(),authentication(self.server.key,rebuilt,report).encode()):
                    self.refuse(409,'The reviewed draft is unavailable or has changed. Preview it again.');return
                self.output(200,json_bytes(report),download=True)
        except (ValueError,TypeError,KeyError,IndexError,RecursionError,OSError):
            self.refuse(400,'The local review could not be verified. Select source notes and preview the original pinned fixtures again.')


def server(port=0):
    app=HTTPServer(('127.0.0.1',port),Handler)
    app.host=f'127.0.0.1:{app.server_port}'
    app.key=secrets.token_bytes(32)
    app.token=secrets.token_hex(16)
    return app


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--port',type=int,default=0)
    a=p.parse_args()
    if not 0<=a.port<=65535:p.error('Port outside range.')
    try:
        with server(a.port) as app:
            print(f'http://{app.host}/',flush=True)
            try:app.serve_forever()
            except KeyboardInterrupt:pass
    except OSError as err:p.exit(2,f'Cannot open the local review: {err}\n')


if __name__=='__main__':
    main()
