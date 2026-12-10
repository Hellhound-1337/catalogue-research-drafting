"""Offline operator review of explicitly selected fictional catalogue evidence."""
import argparse
from datetime import date
import hashlib
import html
import json
from pathlib import Path
import re

ID = re.compile(r'[a-z][a-z0-9-]{0,23}')
SHA = re.compile(r'[0-9a-f]{64}')
MAX_BYTES = 32 * 1024
UNITS = {'each', 'pair', 'pack'}
CURRENCIES = {'USD', 'CAD'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def no_duplicates(items):
    result = {}
    for k, v in items:
        if k in result:
            raise ValueError('Duplicate JSON key.')
        result[k] = v
    return result


def read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Use a plain local JSON file.')
    with path.open('rb') as f:
        raw = f.read(MAX_BYTES+1)
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError('Use a document within 32 KiB.')
    return raw, json.loads(raw.decode('utf-8'), object_pairs_hook=no_duplicates)


def shape(obj, keys):
    if type(obj) is not dict or set(obj) != keys:
        raise ValueError('Unrecognized fields.')


def identifier(value):
    if type(value) is not str or not ID.fullmatch(value):
        raise ValueError('Use short lowercase identifiers.')
    return value


def wording(value, limit):
    if (type(value) is not str or not value.strip() or len(value) > limit
        or not all(c.isprintable() for c in value)):
        raise ValueError('Use bounded single-line wording.')
    return value


def money(cents):
    return f'{cents//100}.{cents%100:02d}'


def catalog(path):
    raw, obj = read(path)
    shape(obj, {'schema','vendor','as_of','offers'})
    if obj['schema'] != 'fictional-catalogue-v1':
        raise ValueError('Only explicitly fictional local catalogue data is supported.')
    vendor = identifier(obj['vendor'])
    stamp = date.fromisoformat(obj['as_of'])
    if stamp.isoformat() != obj['as_of']:
        raise ValueError('Use canonical observation date YYYY-MM-DD.')
    offers = obj['offers']
    if type(offers) is not list or not 1 <= len(offers) <= 24:
        raise ValueError('Use 1–24 offers.')
    rows = {}
    for offer in offers:
        shape(offer, {'id','item','unit','pack_count','currency','price_cents','quote'})
        key = identifier(offer['id'])
        identifier(offer['item'])
        if key in rows or offer['unit'] not in UNITS or offer['currency'] not in CURRENCIES:
            raise ValueError('Offer ID, unit, or currency is invalid.')
        if type(offer['pack_count']) is not int or not 1 <= offer['pack_count'] <= 100:
            raise ValueError('Pack size is outside the local bound.')
        if type(offer['price_cents']) is not int or not 1 <= offer['price_cents'] <= 1_000_000:
            raise ValueError('Use bounded integer package cents.')
        wording(offer['quote'],180)
        rows[key] = offer
    return digest(raw), vendor, stamp.isoformat(), rows


def compare(paths, plan_path):
    plan_bytes, plan = read(plan_path)
    return compare_plan(paths, plan_bytes, plan)


def compare_plan(paths, plan_bytes, plan):
    if not 2 <= len(paths) <= 6:
        raise ValueError('Supply two to six local fiction snapshots.')
    snapshots = {}
    for path in paths:
        key,vendor,stamp,offers = catalog(path)
        if key in snapshots:
            raise ValueError('Duplicate snapshot bytes are not independent.')
        snapshots[key] = (vendor,stamp,offers)
    shape(plan, {'schema','purpose','item','unit','pack_count','currency','notes'})
    if plan['schema'] != 'a09-local-review-plan-v1':
        raise ValueError('Unknown review plan schema.')
    purpose = wording(plan['purpose'], 180)
    item = identifier(plan['item'])
    unit,pack,currency = (plan[k] for k in ('unit','pack_count','currency'))
    if unit not in UNITS or currency not in CURRENCIES or type(pack) is not int or not 1 <= pack <= 100:
        raise ValueError('Choose an explicit unit, pack size and currency.')
    selected, excluded = {}, 0
    lookup = {}
    for sha,(vendor,stamp,offers) in sorted(snapshots.items()):
        for key,o in sorted(offers.items()):
            if o['item'] != item:
                continue
            if (o['unit'],o['pack_count'],o['currency']) != (unit,pack,currency):
                excluded += 1
                continue
            entry=dict(catalogue_sha256=sha,vendor=vendor,observation_date=stamp,offer_id=key,
                       ask_cents=o['price_cents'],exact_catalogue_quote=o['quote'])
            lookup[(sha,key)] = entry
            selected.setdefault(vendor,[]).append(entry)
    notes = plan['notes']
    if type(notes) is not list or len(notes)>24:
        raise ValueError('Use at most 24 source-pinned notes.')
    notes_out=[]
    for note in notes:
        shape(note, {'source_sha256','offer_id','text'})
        src,key = note['source_sha256'],identifier(note['offer_id'])
        if type(src) is not str or not SHA.fullmatch(src) or (src,key) not in lookup:
            raise ValueError('A note does not match exact eligible source bytes and offer identity.')
        notes_out.append(dict(note=wording(note['text'],250),citation=lookup[(src,key)]))
    receipts=[dict(snapshot_sha256=k,vendor=v,observation_date=d) for k,(v,d,_) in sorted(snapshots.items())]
    conflicts=sorted(v for v,entries in selected.items() if len({e['ask_cents'] for e in entries})>1)
    dates={e['observation_date'] for e in lookup.values()}
    comparable=len(selected)>=2 and not conflicts and len(dates)==1
    values=[e['ask_cents'] for e in lookup.values()]
    return dict(schema='a09-offline-catalogue-review-v1',scope='Operator-supplied fictional snapshots; no authenticity, freshness, purchasing, or delivery claim.',
                purpose=purpose,item=item,unit=unit,pack_count=pack,currency=currency,plan_sha256=digest(plan_bytes),
                source_receipts=receipts,observations=list(lookup.values()),notes=notes_out,
                comparable_vendors=len(selected),excluded_incompatible_offers=excluded,
                same_vendor_conflicts=conflicts,cross_date_hold=len(dates)>1,
                status='reviewable-range' if comparable else 'hold-no-range',
                observed_range_cents=[min(values),max(values)] if comparable else None,
                external_actions=0,submitted=False)


def render(report):
    esc=lambda s:html.escape(str(s))
    entries=''.join(f'<li>{esc(o["vendor"])} · {esc(o["offer_id"])} · {money(o["ask_cents"])} · {esc(o["observation_date"])}<br><q>{esc(o["exact_catalogue_quote"])}</q><br><code>{o["catalogue_sha256"]}</code></li>' for o in report['observations'])
    notes=''.join(f'<li>{esc(n["note"])} · <code>{n["citation"]["catalogue_sha256"]}</code> / {esc(n["citation"]["offer_id"])}</li>' for n in report['notes'])
    band=report['observed_range_cents']
    result=(f'{report["currency"]} {money(band[0])} to {money(band[1])}' if band is not None else 'Range withheld: review source conflicts, dates and coverage.')
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>Fictional catalogue evidence draft</title><style>body{{font:1rem/1.6 system-ui;max-width:58rem;margin:auto;padding:1rem;overflow-wrap:anywhere}}code{{font-size:.85rem}}li{{margin:0 0 1rem}}</style>
<main><h1>Fictional catalogue evidence draft</h1><p>{esc(report["purpose"])}</p><p>{esc(report["scope"])}</p>
<h2>Comparable observed asks</h2><p>{esc(report["item"])} · {esc(report["pack_count"])} {esc(report["unit"])} · {esc(result)}</p>
<p>{report["excluded_incompatible_offers"]} incompatible offers excluded. External actions: 0.</p><ul>{entries}</ul><h2>Source-pinned notes</h2><ol>{notes}</ol></main></html>
'''


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--catalogue',type=Path,action='append',required=True)
    p.add_argument('--plan',type=Path,required=True)
    p.add_argument('--format',choices=('json','html'),default='json')
    args=p.parse_args(argv)
    try:
        report=compare(args.catalogue,args.plan)
        print(render(report) if args.format=='html' else json.dumps(report,sort_keys=True,indent=2,ensure_ascii=False))
    except (ValueError,TypeError,OSError,OverflowError,RecursionError) as err:
        p.exit(2,f'Local review unavailable: {err}\n')


if __name__=='__main__':
    main()
