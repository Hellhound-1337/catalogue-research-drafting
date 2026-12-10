"""A09 fixed-fixture comparison and human-review export. Offline only."""
import argparse,hashlib,html,json,re,sys
import a09
POLICY="5a3e82bbc7597445949699f173bffec6cdc2860fb2faf91db23fbc94547fa2a2"
SCOPE="Fictional catalogue records only. Human review, not approval, not a purchase and never submitted."
ATTRS={"vendor":"fixture.vendor","sku":"fixture.sku","item":"fixture.label","currency":"fixture.currency",
       "unit_price_cents":"fixture.unit-cents","pack_count":"fixture.pack-count"}
GAPS=("availability","delivery/shipping","tax","return terms")
def integer(s,low,high,label):
    if not re.fullmatch(r"[0-9]{1,7}",s,re.ASCII) or not low<=int(s)<=high:
        raise ValueError(f"{label} must be an integer from {low} through {high}.")
    return int(s)
def replay(a):
    p=a09.HOME/"policy.json"
    if not p.is_file() or p.is_symlink() or p.stat().st_size>1024 or hashlib.sha256(p.read_bytes()).hexdigest()!=POLICY:
        raise ValueError("Exact original fixture policy is required.")
    if (a09.HOME/"catalogue").is_symlink():raise ValueError("Fixed catalogue directory may not be a symlink.")
    qty=integer(a.quantity,1,50,"Packs")
    budget=None if a.budget_cents is None else integer(a.budget_cents,1,9999999,"Pretax budget cents")
    chosen=a.vendor or list(a09.ALLOWED)
    if len(set(chosen))!=len(chosen):raise ValueError("Select each fixture only once.")
    if a.draft_vendor and a.draft_vendor not in chosen:raise ValueError("The draft vendor must be included in the comparison.")
    rows=[a09.verify_catalogue(v) for v in sorted(chosen)]
    if any(r["sku"]!=a.sku for r in rows) or len({(r["sku"],r["currency"],r["pack_count"]) for r in rows})!=1:
        raise ValueError("Comparison must match exact SKU, currency and pack size.")
    offers=[]
    for r in rows:
        total=qty*r["unit_price_cents"]
        offers.append({"record":r,"packs":qty,"individual_items":qty*r["pack_count"],"subtotal_cents":total,
          "fits_pretax_budget":None if budget is None else total<=budget,"pretax_headroom_cents":None if budget is None else budget-total})
    offers.sort(key=lambda x:(x["subtotal_cents"],x["record"]["vendor"]) if a.sort=="subtotal" else x["record"]["vendor"])
    totals=[r["subtotal_cents"] for r in offers]
    out={"schema":"a09-fictional-review-v1","scope":SCOPE,"submitted":False,"approval":False,
      "selection":{"sku":a.sku,"packs":qty,"pretax_budget_cents":budget,"sort":a.sort},"offers":offers,
      "observed_pretax_difference_cents":max(totals)-min(totals) if len(totals)>1 else None,
      "traceability":{"fixture_policy_sha256":POLICY,"structured_header_fields":ATTRS,
        "derived":"subtotal = curated cents per pack × operator packs; total items = pack-count × packs; headroom = pretax cap − subtotal. Body prose is ignored."},
      "not_verified":GAPS,"draft":None}
    if a.draft_vendor:
        offer=next(r for r in offers if r["record"]["vendor"]==a.draft_vendor)
        if offer["fits_pretax_budget"] is False:raise ValueError("Explicit draft choice exceeds pretax budget; no draft generated.")
        r=offer["record"];v=a09.execute("draft",a.draft_vendor,a.sku,qty)
        if v["submitted"] or v["record"]!=r or v["subtotal_cents"]!=offer["subtotal_cents"]:raise ValueError("Original primitive disagrees.")
        out["draft"]={"status":"human_review_only","operator_selected_vendor":a.draft_vendor,"sku":a.sku,"packs":qty,
          "individual_items":offer["individual_items"],"currency":r["currency"],"observed_subtotal_cents":offer["subtotal_cents"],
          "source_file":r["source_file"],"source_sha256":r["source_sha256"],"open_review_questions":GAPS,"recipient":None,"submitted":False}
    return out
def money(n):
    return "not set" if n is None else ("-" if n<0 else "")+"$"+f"{abs(n)//100}.{abs(n)%100:02d}"
def render(d):
    e=lambda x:html.escape(str(x),quote=True)
    rows=[]
    for x in d["offers"]:
        r=x["record"]; fit=x["fits_pretax_budget"]
        cells=[r["item"],r["sku"],money(r["unit_price_cents"]),x["packs"],money(x["subtotal_cents"]),"not set" if fit is None else "yes" if fit else "no"]
        rows.append("<tr><th scope='row'>"+e(r["vendor"])+"</th>"+"".join("<td>"+e(k)+"</td>" for k in cells)+"</tr>")
    sources="".join(f'<li>{e(x["record"]["source_file"])}: <code>{e(x["record"]["source_sha256"])}</code></li>' for x in d["offers"])
    q=d["draft"]
    draft=f'<h2>Draft for human review</h2><p>Operator-selected fixture: {e(q["operator_selected_vendor"])}. {q["packs"]} packs, {q["individual_items"]} items, observed fictional subtotal {money(q["observed_subtotal_cents"])}. No recipient or approval.</p>' if q else "<p>No draft vendor selected.</p>"
    difference=money(d["observed_pretax_difference_cents"]) if len(d["offers"])>1 else "not applicable"
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'"><title>A09 fictional review packet</title><style>body{font:16px/1.5 system-ui;max-width:70rem;margin:1.5rem auto;padding:0 1rem}.scroll{overflow:auto}td,th{padding:.4rem;text-align:left;border-bottom:1px solid #888}code{overflow-wrap:anywhere}</style></head><body><main>"""+f'<h1>A09 · Fictional catalogue review</h1><p>{e(d["scope"])}</p><p>Pretax cap: {money(d["selection"]["pretax_budget_cents"])}; observed subtotal difference: {difference}.</p><div class="scroll" role="region" tabindex="0" aria-label="Fictional offer comparison"><table><caption>Selected like-for-like fictional offers (USD)</caption><thead><tr>'+''.join(f'<th scope="col">{k}</th>' for k in ("Vendor","Item","SKU","Price per pack","Packs","Observed subtotal","Fits pretax cap"))+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'+draft+f'<h2>Traceability</h2><ul>{sources}</ul><p>{e(d["traceability"]["derived"])}</p><p>Unknown: {e(", ".join(GAPS))}. Nothing was sent.</p></main></body></html>\n'
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sku",choices=("A5-LINED",),default="A5-LINED")
    p.add_argument("--quantity",default="1",help="packs, 1–50")
    p.add_argument("--budget-cents",help="optional budget before hypothetical tax and shipping")
    p.add_argument("--vendor",action="append",choices=a09.ALLOWED)
    p.add_argument("--sort",choices=("subtotal","vendor"),default="subtotal")
    p.add_argument("--draft-vendor",choices=a09.ALLOWED,help="explicit selection; never automatically selected")
    p.add_argument("--format",choices=("json","html"),default="json")
    a=p.parse_args()
    try:r=replay(a)
    except (ValueError,OSError) as e:p.exit(2,f"A09: {e}\n")
    sys.stdout.write(render(r) if a.format=="html" else json.dumps(r,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n")
if __name__=="__main__":main()
