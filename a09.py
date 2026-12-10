"""A09 offline catalogue comparison and inspectable draft; no submissions exist."""
import argparse,hashlib,html,json,re
from html.parser import HTMLParser
from pathlib import Path

HOME=Path(__file__).resolve().parent
FIXTURE_POLICY=json.loads((HOME/'policy.json').read_text(encoding='utf-8'))
ALLOWED=('cairn','rook')
FIELDS=('vendor','sku','label','currency','unit-cents','pack-count')
SKU=re.compile(r'[A-Z0-9]+(?:-[A-Z0-9]+)*\Z',re.ASCII)
COUNT=re.compile(r'[1-9][0-9]{0,6}\Z',re.ASCII)

class CatalogueParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_head=False
        self.head_seen=False
        self.meta={}
    def handle_endtag(self,tag):
        if tag=='head':self.in_head=False
    def handle_starttag(self,tag,attrs):
        if tag=='head' and not self.head_seen:
            self.in_head=True
            self.head_seen=True
        if tag=='body':self.in_head=False
        if tag!='meta' or not self.in_head:return
        d=dict(attrs)
        name=d.get('name','')
        if not name or name.removeprefix('fixture.') not in FIELDS or not name.startswith('fixture.'):return
        k=name[8:]
        if k in self.meta or len(d)!=len(attrs):
            raise ValueError('duplicate catalogue metadata')
        value=d.get('content')
        if value is None or not 1<=len(value)<=80 or any(ord(c)<32 for c in value):
            raise ValueError('invalid catalogue metadata')
        self.meta[k]=value

def verify_catalogue(vendor, fixture_dir=None):
    if vendor not in ALLOWED:
        raise ValueError('vendor must be an exact allowlisted fixture ID')
    directory=HOME/'catalogue' if fixture_dir is None else Path(fixture_dir)
    path=directory/(vendor+'.html')
    if path.is_symlink() or not path.is_file() or path.stat().st_size>16384:
        raise ValueError('missing, linked or oversized catalogue fixture')
    raw=path.read_bytes()
    sha=hashlib.sha256(raw).hexdigest()
    if sha!=FIXTURE_POLICY[vendor]:
        raise ValueError('fixture bytes did not match the approved digest')
    parser=CatalogueParser()
    parser.feed(raw.decode('utf-8'))
    parser.close()
    d=parser.meta
    if set(d)!=set(FIELDS) or d['vendor']!=vendor or d['currency']!='USD' or not SKU.fullmatch(d['sku']):
        raise ValueError('incomplete or unsupported catalogue record')
    if not COUNT.fullmatch(d['unit-cents']) or not COUNT.fullmatch(d['pack-count']):
        raise ValueError('invalid catalogue quantity or unit price')
    return {'vendor':vendor,'sku':d['sku'],'item':d['label'],'currency':d['currency'],
            'unit_price_cents':int(d['unit-cents']),'pack_count':int(d['pack-count']),
            'source_file':path.name,'source_sha256':sha}

def execute(action, vendor=None, sku=None, quantity=None):
    if action=='compare' and vendor is None and sku is None and quantity is None:
        records=sorted((verify_catalogue(v) for v in ALLOWED),key=lambda r:(r['unit_price_cents'],r['vendor']))
        if len({(r['sku'],r['currency'],r['pack_count']) for r in records})!=1:
            raise ValueError('comparison requires like-for-like item, currency and pack size')
        return {'stage':'comparison','records':records,'submitted':False}
    if action=='read' and vendor in ALLOWED and sku is None and quantity is None:
        return {'stage':'read','record':verify_catalogue(vendor),'submitted':False}
    if action=='draft' and vendor in ALLOWED and sku and type(quantity) is int and 1<=quantity<=50:
        rec=verify_catalogue(vendor)
        if sku!=rec['sku']:
            raise ValueError('SKU must match the exact catalogue record')
        return {'stage':'draft_only','record':rec,'quantity':quantity,
                'subtotal_cents':rec['unit_price_cents']*quantity,'submitted':False}
    raise ValueError('only offline comparison, exact fixture read and bounded draft are allowed')

def render(result):
    esc=lambda x:html.escape(str(x),quote=True)
    cash=lambda n:'$'+str(n//100)+'.'+str(n%100).zfill(2)
    records=result.get('records') or [result['record']]
    rows=''.join('<tr><th scope="row">'+esc(r['vendor'])+'</th><td>'+esc(r['item'])+'</td><td>'
                 +esc(r['sku'])+'</td><td>'+cash(r['unit_price_cents'])+'</td><td>'+str(r['pack_count'])+'</td></tr>'
                 for r in records)
    source=''.join('<li>'+esc(r['source_file'])+' · <code>'+esc(r['source_sha256'])+'</code></li>' for r in records)
    summary=''
    if result['stage']=='draft_only':
        summary='<h2>Draft fields for review</h2><dl><dt>Quantity</dt><dd>'+str(result['quantity'])+'</dd><dt>Subtotal before tax/shipping</dt><dd>'+cash(result['subtotal_cents'])+' USD</dd></dl>'
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
        '<title>A09 · Catalogue Research</title><style>body{font:16px/1.6 system-ui;color:#172033;max-width:62rem;margin:2rem auto;padding:0 1rem}'
        'th,td{padding:.45rem .65rem;border-bottom:1px solid #64748b;text-align:left}code{overflow-wrap:anywhere}'
        '.table{overflow:auto}.table:focus-visible{outline:3px solid #1d4ed8}</style></head>'
        '<body><main><h1>A09 · Catalogue Research</h1><p><strong>Fictional fixture. Nothing submitted.</strong></p>'
        '<div class="table" tabindex="0" aria-label="Scrollable catalogue comparison"><table><caption>Allowlisted fixture price records</caption>'
        '<thead><tr><th scope="col">Vendor</th><th scope="col">Item</th><th scope="col">SKU</th>'
        '<th scope="col">Unit price (USD)</th><th scope="col">Units in pack</th></tr></thead><tbody>'
        +rows+'</tbody></table></div>'+summary+'<h2>Source fingerprints</h2><ul>'+source+
        '</ul><p>Generated offline. Untrusted body text is not used as an action or price instruction.</p></main></body></html>')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--format',choices=('json','html'),default='json')
    sub=p.add_subparsers(dest='action',required=True)
    sub.add_parser('compare')
    workspace=sub.add_parser('workspace',help='start the attended local browser evidence workbench')
    workspace.add_argument('--port',type=int,default=0)
    workspace.add_argument('--playwright-core',type=Path,help='enable separately approved local Playwright Core 1.65.2 for inert supplied excerpts')
    workspace.add_argument('--chrome-executable',type=Path,default=Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),
                           help='existing approved Chrome executable; no browser is downloaded')
    read=sub.add_parser('read')
    read.add_argument('vendor',choices=ALLOWED)
    draft=sub.add_parser('draft')
    draft.add_argument('vendor',choices=ALLOWED)
    draft.add_argument('sku')
    draft.add_argument('quantity',type=int)
    a=p.parse_args()
    if a.action=='workspace':
        from workbench import serve
        if a.playwright_core:
            from approved_browser import configured_engine
            try: engine=configured_engine(a.playwright_core,a.chrome_executable)
            except (ValueError,OSError):p.exit(2,'Approved Playwright Core/Chrome unavailable. Nothing was started.\n')
            return serve(a.port,engine)
        return serve(a.port)
    try:
        r=execute(a.action,getattr(a,'vendor',None),getattr(a,'sku',None),getattr(a,'quantity',None))
    except (ValueError,OSError) as e:p.exit(2,f'Input error: {e}\n')
    print(render(r) if a.format=='html' else json.dumps(r,indent=2,allow_nan=False))
if __name__=='__main__':main()
