"""Attended, closed-scope evidence extraction. No browser automation runtime."""
import argparse
import csv
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from http.server import HTTPServer
import io
import json
import secrets
from urllib.parse import parse_qs
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request

from local_review import Handler as CatalogueHandler
import approved_browser

FEED = 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.csv'
DOCS = 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/csv.php'
TAGS = {'title', 'h1', 'h2', 'h3', 'p', 'li', 'dt', 'dd', 'td', 'th'}
SKIP = {'script', 'style', 'iframe', 'object', 'template', 'svg', 'math', 'form', 'noscript'}
VOID = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
EXCLUDED_ATTRIBUTES = {'hidden','inert'}
LIMIT = 24000


def printable(value):
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in value).split())


class Extract(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self.hidden, self.current = [], [], None

    def complete(self):
        if self.current:
            tag, line, fragments = self.current
            value = printable(''.join(fragments))
            if value:
                if len(self.rows) >= 250 or len(value) > 1500:
                    raise ValueError('Too many or too long evidence blocks. Trim the authorized excerpt.')
                self.rows.append(dict(field=tag, location=f'HTML start line {line}', text=value))
            self.current = None

    def handle_starttag(self, tag, attrs):
        if self.hidden or tag in SKIP or any(k in EXCLUDED_ATTRIBUTES for k,_ in attrs):
            # Track actual subtree boundaries; hidden or inert void elements
            # must not consume following visible source.
            if tag not in VOID:
                self.hidden.append(tag)
            return
        if tag in TAGS:
            self.complete()
            self.current = tag, self.getpos()[0], []
        elif tag == 'br' and self.current:
            self.current[2].append(' ')

    def handle_startendtag(self, tag, attrs):
        blocked=self.hidden or tag in SKIP or any(k in EXCLUDED_ATTRIBUTES for k,_ in attrs)
        self.handle_starttag(tag, attrs)
        # HTML's self-close marker is not meaningful for its non-void
        # containers. Do not open a blocked container to its following text.
        if not blocked and tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.hidden:
            if tag in self.hidden:
                relative=self.hidden[::-1].index(tag)
                del self.hidden[len(self.hidden)-relative-1:]
        elif self.current and tag == self.current[0]:
            self.complete()

    def handle_data(self, value):
        if self.current and not self.hidden:
            self.current[2].append(value)


def local(html, label, field):
    raw = html.encode('utf-8')
    if not raw.strip() or len(raw) > LIMIT or field not in TAGS | {'all'}:
        raise ValueError('Paste up to 24,000 UTF-8 bytes and select a listed HTML field.')
    label = printable(label)
    if not label or len(label) > 90:
        raise ValueError('Give this authorized excerpt a local label of 1–90 characters.')
    parser = Extract()
    parser.feed(html)
    parser.close()
    parser.complete()
    receipt = dict(kind='operator-submitted HTML form text', source=label, sha256=sha256(raw).hexdigest(),
                   scope='Browser-submitted UTF-8 text, not original file or independently verified site.',
                   external_requests=0)
    return receipt, [r for r in parser.rows if field in {'all', r['field']}]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def official_rows(raw, received):
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
    required = {'time', 'mag', 'id', 'place', 'status', 'type', 'updated'}
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames) or not required <= set(reader.fieldnames):
        raise ValueError('USGS returned an unrecognized CSV schema.')
    rows = []
    ids = set()
    for row in reader:
        if len(rows) >= 120 or None in row or any(row[k] is None for k in required):
            raise ValueError('USGS response exceeded the row limit or contained an invalid record.')
        identity = row['id']
        if not identity.isascii() or not identity.isalnum() or len(identity) > 30 or identity in ids:
            raise ValueError('USGS returned an invalid or duplicate event identity.')
        ids.add(identity)
        value = ' | '.join(printable(row[k]) for k in ('place', 'time', 'mag', 'type', 'status', 'updated'))
        if len(value) > 550:
            raise ValueError('USGS returned an oversized metadata field.')
        rows.append(dict(field='event metadata', location=f'USGS event {identity} / CSV line {reader.line_num}', text=value))
    return dict(kind='USGS public summary metadata', source=FEED, documentation=DOCS, sha256=sha256(raw).hexdigest(),
                retrieved_utc=received, scope='Rolling, preliminary catalogue. Not a warning or safety tool; report and revisions may lag.',
                external_requests=1), rows


def official():
    # Fixed public GET; no ambient proxy, cookies, credentials, query, redirect, or retry.
    client = build_opener(ProxyHandler({}), NoRedirect)
    with client.open(Request(FEED, headers={'Accept': 'text/csv', 'User-Agent': 'A09ResearchWorkbench/1.0'}),
                     timeout=6) as response:
        if response.status != 200 or response.geturl() != FEED:
            raise ValueError('USGS did not return an exact successful feed response.')
        content = response.read(64001)
        if len(content) > 64000:
            raise ValueError('USGS response exceeded 64,000 bytes.')
    return official_rows(content, datetime.now(timezone.utc).isoformat(timespec='seconds'))


def search(rows, query):
    tokens = printable(query).casefold().split()
    if len(query) > 100 or len(tokens) > 8:
        raise ValueError('Use up to eight search words and 100 characters.')
    return [r for r in rows if all(q in r['text'].casefold() for q in tokens)]


def compare_local(left, right, field, query):
    return compare_records([local(html,label,field) for label,html in (left,right)],field,query)


def compare_records(pair, field, query):
    if field not in TAGS|{'all'}:
        raise ValueError('Select a listed HTML field.')
    sources = []
    keys = []
    for receipt, records in pair:
        rows = [r for r in records if field in {'all',r['field']}]
        hits = search(rows, query)
        sources.append(dict(source=receipt, searchable_rows=len(rows), matching_rows=len(hits),
                            shown=hits[:30]))
        keys.append({(r['field'], r['text']) for r in hits})
    if sources[0]['source']['sha256'] == sources[1]['source']['sha256']:
        status = 'Same submitted text bytes. These are not independent excerpts.'
    elif not all(keys):
        status = 'Insufficient matched evidence. An empty side does not establish absence.'
    elif keys[0] == keys[1]:
        status = 'Matching normalized wording. This does not verify the claim or independence.'
    else:
        status = 'Different matched wording. Review both excerpts; difference alone is not a contradiction.'
    return dict(status=status, field=field, query=query, sources=sources,
                count_basis='Distinct field and exact normalized text; counts include rows beyond the 30 shown per side.',
                shared_wording=len(keys[0] & keys[1]),
                left_only_wording=len(keys[0] - keys[1]), right_only_wording=len(keys[1] - keys[0]),
                external_requests=0)


def page(token, result=None, error=None, comparison=None, *, browser_enabled=False, review_action=""):
    e = escape
    fields = ''.join(f'<option>{e(t)}</option>' for t in sorted(TAGS))
    hidden = f'<input type="hidden" name="token" value="{e(token)}">'
    # Forms are local even in the USGS path. The search text never leaves this server.
    forms = f"""<div class="grid"><section><h2>1 · Authorized HTML</h2>
    <p>Paste only material you are allowed to inspect. Source HTML is never loaded as a page.</p>
    <form method="post" action="/inspect">{hidden}
    <label>Source label <input name="label" required maxlength="90"></label>
    <label>HTML excerpt <textarea name="html" rows="7" required maxlength="24000"></textarea></label>
    <label>Extract <select name="field"><option>all</option>{fields}</select></label>
    <label>Contains all words <input name="query" maxlength="100"></label>
    <button>Inspect local excerpt</button></form></section>
    <section><h2>2 · Official public metadata</h2><p>USGS M4.5+ past-day events, fixed public CSV feed.
    Event metadata only. The source excerpt and search words are never sent. Until you explicitly consent and submit this separate form, no feed request is made.</p>
    <p class="url">{FEED}</p>
    <form method="post" action="/official">{hidden}
    <label>Contains all words <input name="query" maxlength="100"></label>
    <label><input type="checkbox" name="consent" value="yes" required> I authorize one read-only request to the displayed USGS feed.</label>
    <button>Read USGS feed once</button></form></section></div>"""
    forms += f"""<section><h2>3 · Compare two authorized HTML excerpts</h2>
    <p>Use the same field and query for both texts. Compare cited wording, not publishers or truth.</p>
    <form method="post" action="/compare-local">{hidden}<div class="grid">
    <div><label>Left source label <input name="left_label" required maxlength="90"></label>
    <label>Left HTML excerpt <textarea name="left_html" required rows="6" maxlength="24000"></textarea></label></div>
    <div><label>Right source label <input name="right_label" required maxlength="90"></label>
    <label>Right HTML excerpt <textarea name="right_html" required rows="6" maxlength="24000"></textarea></label></div></div>
    <label>Comparison field <select name="field"><option>all</option>{fields}</select></label>
    <label>Comparison words <input name="query" maxlength="100"></label>
    <button>Compare local evidence</button></form></section>"""
    forms += '''<section><h2>4 · Review a fictional catalogue draft</h2>
    <p>Compare compatible four-packs, attach source-specific notes and preview the draft before downloading local evidence.</p>
    <a href="/catalogue/">Open the offline catalogue review</a></section>'''
    browser_setup = ('The separate approved Playwright runtime is available.' if browser_enabled else
                     'The optional approved Playwright runtime was not enabled at this launch.')
    browser_button = '' if browser_enabled else ' disabled'
    forms += f'''<section><h2>5 · Capture approved local excerpts in Playwright</h2>
    <p>{browser_setup} This mode never visits source websites. In a fresh browser, it navigates two intercepted local read-only views of benign HTML you supply.</p>
    <form method="post" action="/compare-browser">{hidden}<div class="grid">
    <div><label>Left capture label <input name="left_label" required maxlength="90"></label>
    <label>Left benign HTML <textarea name="left_html" required rows="5" maxlength="24000"></textarea></label></div>
    <div><label>Right capture label <input name="right_label" required maxlength="90"></label>
    <label>Right benign HTML <textarea name="right_html" required rows="5" maxlength="24000"></textarea></label></div></div>
    <label>Browser capture field <select name="field"><option>all</option>{fields}</select></label>
    <label>Browser search words <input name="query" maxlength="100"></label>
    <label><input type="checkbox" name="consent" value="yes" required> I authorize one local browser capture of these two benign excerpts only.</label>
    <button{browser_button}>Capture and compare two local excerpts</button></form></section>'''
    report = ''
    if result is not None:
        receipt, hits, total = result
        remote = receipt['kind'] == 'USGS public summary metadata'
        provenance = ('Official USGS metadata · one fixed provider response' if remote else
                      'Operator-supplied excerpt · zero provider requests')
        if not total:
            coverage = ('This returned feed had no searchable event rows within its fixed scope. It is not evidence that no earthquake occurred.'
                        if remote else 'No searchable blocks matched the selected HTML fields. The excerpt does not establish absence from its original source.')
        elif not hits:
            coverage = 'No records matched these words in this limited input. That is not evidence of absence elsewhere.'
        else:
            coverage = ('Only the event records captured by this feed are shown; no pages or additional providers were checked.'
                        if remote else 'Only submitted excerpt text was inspected. Explicit hidden or inert content was excluded, but text was not evaluated against CSS or a rendered page. Original page and publisher were not independently checked.')
        cards = ''.join(f'<li><strong>{e(r["location"])}</strong> · {e(r["field"])}<p>{e(r["text"])}</p></li>'
                        for r in hits[:30])
        audit = e(json.dumps(dict(source=receipt, matching_rows=len(hits), searchable_rows=total,
                                  evidence_scope=coverage, shown=hits[:30]), ensure_ascii=False, indent=2))
        report = f"""<section id="result"><h2>Evidence viewport</h2>
        <p><strong>{e(provenance)}</strong></p>
        <p>{len(hits)} matching of {total} searchable records. At most 30 shown.</p>
        <p id="evidence-coverage">{e(coverage)}</p>
        <p><strong>{e(receipt['source'])}</strong> · {e(receipt['scope'])}</p>
        <p class="url">Source SHA-256: {e(receipt['sha256'])}</p>
        <ol>{cards}</ol><details><summary>Copy citation receipt and visible evidence (JSON)</summary><pre>{audit}</pre></details></section>"""
    if comparison is not None:
        cards = []
        for title, side in zip(('Left excerpt', 'Right excerpt'), comparison['sources']):
            source = side['source']
            rows = ''.join(f'<li><strong>{e(r["location"])}</strong> · {e(r["field"])}<p>{e(r["text"])}</p></li>'
                           for r in side['shown'])
            cards.append(f'<div><h3>{title}: {e(source["source"])}</h3>'
                         f'<p>{side["matching_rows"]} matching of {side["searchable_rows"]} searchable records.</p>'
                         f'<p class="url">Submitted text SHA-256: {e(source["sha256"])}</p><ol>{rows}</ol></div>')
        audit = e(json.dumps(comparison, ensure_ascii=False, indent=2))
        capture = comparison.get('browser_capture')
        channel = ('<p>Playwright extracted two sanitized local DOM views, not live websites.</p>'
                   if capture else '')
        report = f"""<section id="comparison"><h2>Local evidence comparison</h2>
        <p><strong>{e(comparison['status'])}</strong></p>
        <p>Shared wording: {comparison['shared_wording']} · Left only: {comparison['left_only_wording']} · Right only: {comparison['right_only_wording']}</p>
        <p>{e(comparison['count_basis'])} Zero provider requests.</p>{channel}
        <div class="grid">{''.join(cards)}</div><details><summary>Copy comparison receipt and citations (JSON)</summary>
        <pre>{audit}</pre></details></section>{review_action}"""
    failure = f'<p class="failure" role="alert">{e(error)}</p>' if error else ''
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>A09 · Research workbench</title><style>
    *{{box-sizing:border-box}}body{{background:#101b27;color:#e8f1f5;font:16px/1.5 system-ui;margin:0}}
    main{{max-width:1120px;margin:auto;padding:1.8rem 1rem}}h1{{font-size:clamp(2rem,5vw,3.6rem);line-height:1.1;margin:.2em 0}}
    h2{{margin:.25em 0}}small,strong{{color:#8de9d4}}.grid{{display:grid;gap:1rem;grid-template-columns:repeat(2,minmax(0,1fr))}}
    section{{background:#192a39;border:1px solid #426276;border-radius:13px;padding:1.25rem;margin:1rem 0}}
    label{{display:block;margin:.65rem 0}}input:not([type=checkbox]),textarea,select{{width:100%;font:inherit;padding:.45em;background:#0e1b26;color:#fff;border:1px solid #6e9db2;border-radius:5px}}
    button{{background:#8de9d4;color:#102323;font:bold 1rem system-ui;padding:.65rem 1rem;border:0;border-radius:7px}}
    a,summary{{color:#8de9d4}}.url,pre{{overflow-wrap:anywhere;white-space:pre-wrap}}.failure{{color:#ffd0b8}}
    ol{{padding-left:1.25rem}}li p{{margin-top:0}}@media(max-width:680px){{.grid{{grid-template-columns:1fr}}}}
    </style><main><small>A09 · ATTENDED RESEARCH</small><h1>Source evidence workbench</h1>
    <p>Inspect selected fields and capture traceable quotes. No general website navigation or automation.</p>
    {failure}{report}{forms}</main></html>"""


class Handler(CatalogueHandler):
    timeout = 5
    route_prefix = '/catalogue'

    def log_message(self, *args):
        pass

    def reply(self, status, result=None, error=None, comparison=None, review_action=''):
        body = page(self.server.token,result,error,comparison,
                    browser_enabled=self.server.browser_engine is not None,review_action=review_action).encode()
        self.send_response(status)
        for key, value in {'Content-Type': 'text/html; charset=utf-8', 'Content-Length': str(len(body)),
            'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
            'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store', 'Referrer-Policy': 'same-origin'}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith(self.route_prefix+'/'):
            return super().do_GET()
        if self.headers.get('Host') != self.server.host or self.path != '/':
            self.send_error(404)
            return
        self.reply(200)

    def do_POST(self):
        if self.path.startswith(self.route_prefix+'/'):
            return super().do_POST()
        browser_route = self.path in {'/compare-browser','/browser-draft'}
        if browser_route and (not self.allowed(True) or len(self.headers.get_all('Content-Length') or [])!=1 or
                              self.headers.get('Transfer-Encoding')):
            self.send_error(403)
            return
        if (self.path not in {'/inspect', '/official', '/compare-local','/compare-browser','/browser-draft'} or self.headers.get('Host') != self.server.host or
                self.headers.get('Origin') != 'http://' + self.server.host or
                self.headers.get_content_type() != 'application/x-www-form-urlencoded'):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= (148000 if self.path in {'/compare-local','/compare-browser'} else 74000):
                raise ValueError('Invalid or oversized form.')
            fields = parse_qs(self.rfile.read(size).decode('ascii'), keep_blank_values=True,
                              strict_parsing=True, errors='strict', max_num_fields=8 if browser_route else 7 if self.path == '/compare-local' else 6)
            official_route = self.path == '/official'
            allowed = {'token', 'query', 'consent'} if official_route else {'token', 'query', 'field', 'label', 'html'}
            if self.path in {'/compare-local','/compare-browser'}:
                allowed = {'token','query','field','left_label','left_html','right_label','right_html'}
                if self.path=='/compare-browser':allowed.add('consent')
            if self.path=='/browser-draft':
                allowed={'reviewed','signature','confirmed'}
            if set(fields) != allowed or any(len(vals) != 1 for vals in fields.values()):
                raise ValueError('Complete the expected fields, including any required consent.')
            val = {k: items[0] for k, items in fields.items()}
            if self.path=='/browser-draft':
                raw=approved_browser.validated_draft(val,self.server.key)
                self.send_response(200)
                for k,v in {'Content-Type':'application/json; charset=utf-8','Content-Length':str(len(raw)),
                    'Content-Disposition':'attachment; filename="a09-reviewed-browser-evidence.json"',
                    'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'same-origin'}.items():
                    self.send_header(k,v)
                self.end_headers()
                self.wfile.write(raw)
                return
            if not secrets.compare_digest(val['token'].encode(), self.server.token.encode()):
                self.send_error(403)
                return
            search([], val['query'])
            if self.path=='/compare-browser':
                if val['consent']!='yes' or val['field'] not in TAGS|{'all'}:
                    raise ValueError('Explicit local capture consent and a listed field are required.')
                pair, capture=approved_browser.capture(self.server.browser_engine,
                    (val['left_label'],val['left_html']),(val['right_label'],val['right_html']))
                comparison=compare_records(pair,val['field'],val['query'])
                comparison['browser_capture']=capture
                self.reply(200,comparison=comparison,review_action=approved_browser.signed_draft(comparison,self.server.key))
                return
            if self.path == '/compare-local':
                result = compare_local((val['left_label'], val['left_html']), (val['right_label'], val['right_html']),
                                       val['field'], val['query'])
                self.reply(200, comparison=result)
                return
            if official_route:
                if val['consent'] != 'yes':
                    raise ValueError('Explicit consent is required for the single fixed feed request.')
                receipt, rows = official()
            else:
                receipt, rows = local(val['html'], val['label'], val['field'])
            self.reply(200, (receipt, search(rows, val['query']), len(rows)))
        except (ValueError, csv.Error) as err:
            message = str(err) if type(err) is ValueError else 'Unreadable input or provider CSV.'
            self.reply(400, error=message)
        except approved_browser.Unavailable as err:
            self.reply(503,error=str(err))
        except OSError:
            self.reply(502,error=('The local browser worker was unavailable. No fallback or external request was made.'
                                 if browser_route else 'The fixed USGS feed is unavailable. Nothing was retried or substituted.'))


def server(port, browser_engine=None):
    http = HTTPServer(('127.0.0.1', port), Handler)
    http.host = f'127.0.0.1:{http.server_port}'
    http.token = secrets.token_hex(32)
    http.key = secrets.token_bytes(32)
    http.browser_engine = browser_engine
    return http


def serve(port, browser_engine=None):
    with server(port,browser_engine) as app:
        print('http://' + app.host, flush=True)
        try:
            app.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--port', type=int, default=0)
    serve(cli.parse_args().port)
