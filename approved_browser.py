"""Actual optional local Playwright capture of explicitly approved benign excerpts."""
import base64
from dataclasses import dataclass
from hashlib import sha256
from hmac import digest as sign, compare_digest
from html import escape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess

VERSION='1.65.2'
FIELDS=frozenset({'title','h1','h2','h3','p','li','dt','dd','td','th'})
DENY=frozenset({'script','style','form','iframe','frame','frameset','object','embed','base','link',
                'input','button','audio','video','canvas','svg','math','template','noscript'})
VOID=frozenset({'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'})
MAX_SOURCE=24000
RECEIPT_LIMIT=24512


class Unavailable(RuntimeError):
    pass


def digest(data):
    return sha256(data).hexdigest()


class Projection(HTMLParser):
    """Strip all input attributes and preserve only inert ASCII-named shape and escaped text."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=['<!doctype html><html lang="en"><meta charset="utf-8"><main>']
        self.stack=[]
        self.hidden=[]
        self.count=0

    def handle_starttag(self,tag,attrs):
        if self.hidden or any(name in {'hidden','inert'} for name,_ in attrs):
            if tag not in VOID:
                self.hidden.append(tag)
            return
        if tag in DENY or (tag=='meta' and any(k=='http-equiv' for k,_ in attrs)):
            raise ValueError('Use a benign HTML excerpt without active elements; no browser was opened.')
        if tag in FIELDS:
            self.count+=1
            if self.count>250:
                raise ValueError('The excerpt contains too many evidence blocks.')
            self.stack.append(tag)
            self.parts.append(f'<section data-a09-field="{tag}" data-a09-line="{self.getpos()[0]}">')
        elif tag=='br':
            self.parts.append(' ')

    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID and not self.hidden:
            self.handle_endtag(tag)

    def handle_endtag(self,tag):
        if self.hidden:
            if tag in self.hidden:
                n=self.hidden[::-1].index(tag)
                del self.hidden[len(self.hidden)-n-1:]
            return
        if tag in self.stack:
            n=self.stack[::-1].index(tag)+1
            self.parts.extend(['</section>']*n)
            del self.stack[-n:]

    def handle_data(self,data):
        if self.stack and not self.hidden:
            self.parts.append(escape(data,quote=False))

    def output(self):
        return ''.join([*self.parts,*['</section>']*len(self.stack),'</main></html>'])


def prepare(html,label):
    raw=html.encode('utf-8')
    label=' '.join(label.split())
    if not (0<len(raw)<=MAX_SOURCE and raw.strip() and 0<len(label)<=90 and label.isprintable()):
        raise ValueError('Supply two named, benign HTML excerpts of up to 24,000 UTF-8 bytes each.')
    parser=Projection()
    parser.feed(html);parser.close()
    projected=parser.output()
    if len(projected.encode())>150000:
        raise ValueError('The projected source exceeds the local browser limit.')
    return dict(kind='Operator HTML, Playwright-captured inert projection',source=label,sha256=digest(raw),
       scope='Hash covers submitted UTF-8 text, not original website bytes. The captured URL is a synthetic intercepted localhost route, not a source website.',
       projection_sha256=digest(projected.encode()),external_requests=0),projected


@dataclass(frozen=True)
class Engine:
    node: str
    module: Path
    chrome: Path


def configured_engine(module,chrome):
    node=shutil.which('node')
    package=Path(module).expanduser().resolve(strict=True)
    metadata=json.loads((package/'package.json').read_text(encoding='utf-8'))
    browser=Path(chrome).expanduser().resolve(strict=True)
    if not node or (metadata.get('name'),metadata.get('version'),metadata.get('license'))!=(
        'playwright-core',VERSION,'Apache-2.0') or not browser.is_file() or not os.access(browser,os.X_OK):
        raise ValueError(f'Require Node, separately approved Playwright Core {VERSION}, and an installed Chrome executable.')
    return Engine(node,package,browser)


def normalize(value):
    return ' '.join(''.join(x if x.isprintable() else ' ' for x in value).split())


def capture(engine,left,right):
    prepared=[prepare(html,label) for label,html in (left,right)]
    if engine is None:
        raise Unavailable('This server has no approved Playwright runtime enabled. No browser was opened.')
    cli=[engine.node,str(Path(__file__).with_name('playwright_capture.mjs')),str(engine.module),str(engine.chrome)]
    with subprocess.Popen(cli,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True) as child:
        try:raw,_=child.communicate(json.dumps([p for _,p in prepared]).encode(),timeout=15)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid,signal.SIGTERM)
            try:child.communicate(timeout=4)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid,signal.SIGKILL)
                child.communicate()
            raise Unavailable('The bounded isolated browser timed out. No browser result was retained.') from None
        if child.returncode or len(raw)>400000:
            raise Unavailable('The approved isolated browser was unavailable or refused its evidence. No result was retained.')
    try:
        blob=json.loads(raw)
        if blob['engine']!=f'Playwright Core {VERSION}' or blob['bounded_navigation_count']!=2 or blob['external_requests']!=0 or len(blob['captures'])!=2:
            raise ValueError('browser receipt mismatch')
        result=[]
        for side,(provenance,_),item in zip(('left','right'),prepared,blob['captures'],strict=True):
            target='http://127.0.0.1/a09-approved-excerpt/'+side
            if item['url']!=target or item['projection_sha256']!=provenance['projection_sha256'] or len(item['rows'])>250:
                raise ValueError('browser source mismatch')
            rows=[]
            for block in item['rows']:
                tag, line, text=block['tag'],block['line'],normalize(block['text'])
                if tag not in FIELDS or type(line) is not int or not 1<=line<=MAX_SOURCE or len(text)>1500:
                    raise ValueError('browser row mismatch')
                if text:
                    rows.append(dict(field=tag,location=f'HTML start line {line}',text=text))
            result.append((dict(provenance,captured_url=target), rows))
        return result,{k:blob[k] for k in ('engine','browser','bounded_navigation_count','denied_browser_requests','external_requests')}
    except (ValueError,KeyError,TypeError) as err:
        raise Unavailable('The browser returned mismatched evidence. No browser result was retained.') from err


def signed_draft(report,key):
    shortlist=[]
    for side in report['sources']:
        match=side['shown'][:1]
        if match:
            s=side['source'];shortlist.append(dict(source=s['source'],sha256=s['sha256'],
              projection_sha256=s['projection_sha256'],captured_url=s['captured_url'],quotation=match[0]))
    if not shortlist:
        return ''
    draft=dict(schema='a09-local-browser-evidence-draft-v1',review_scope=report['status'],
      query=report['query'],field=report['field'],selected_visible_evidence=shortlist,
      capture=report['browser_capture'],external_actions=0,submitted=False)
    raw=canonical(draft)
    body=base64.urlsafe_b64encode(raw).decode()
    signature=sign(key,raw,'sha256').hex()
    return f'''<section><h2>Review local evidence draft</h2>
<p>Optional draft includes the first visible match from each displayed source, not all results, and cannot submit anything elsewhere.</p>
<form method="post" action="/browser-draft"><input type="hidden" name="reviewed" value="{body}">
<input type="hidden" name="signature" value="{signature}">
<label><input type="checkbox" name="confirmed" value="yes" required> I reviewed these source excerpts and authorize only a local JSON download.</label>
<button>Download reviewed browser evidence</button></form></section>'''


def canonical(draft):
    return (json.dumps(draft,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n').encode()


def validated_draft(form,key):
    if set(form)!={'reviewed','signature','confirmed'} or form['confirmed']!='yes':
        raise ValueError('Review the visible capture and explicitly confirm local export.')
    if len(form['reviewed'])>RECEIPT_LIMIT or not re.fullmatch('[0-9a-f]{64}',form['signature']):
        raise ValueError('Invalid or oversized local browser draft.')
    raw=base64.b64decode(form['reviewed'],altchars=b'-_',validate=True)
    if not compare_digest(form['signature'],sign(key,raw,'sha256').hex()):
        raise ValueError('The local evidence draft no longer matches; capture and review it again.')
    return raw
