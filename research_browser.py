"""A09 bounded, inert local catalogue research browser. No external navigation."""
import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import stat

ROOT=Path(__file__).resolve().parent
FILE=re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}\.(?:html|json)",re.ASCII)
ID=re.compile(r"[a-z][a-z0-9-]{0,23}",re.ASCII)
LABEL=re.compile(r"[A-Za-z0-9][A-Za-z0-9 &().,'/-]{0,35}",re.ASCII)
INTEGER=re.compile(r"[1-9][0-9]{0,5}",re.ASCII)
CAP=16384
MAX_PAGES=6
MAX_RECORDS=12
KEYS=("id","vendor","item","unit-cents","pack-count")
BLOCK={"script","style","iframe","frame","frameset","object","embed","link","base","form","input",
       "button","img","video","audio","source","picture","canvas","math","svg","template"}


def digest(raw):
    return sha256(raw).hexdigest()


def read_local(name,suffix):
    if not isinstance(name,str) or not FILE.fullmatch(name) or not name.endswith(suffix):
        raise ValueError("Use an exact local file basename; paths and URLs are not allowed.")
    fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:
            raise ValueError("Only unlinked regular files may be captured.")
        raw=f.read(CAP+1)
    if not 1<=len(raw)<=CAP:
        raise ValueError("Local file size outside 1–16384 bytes.")
    return raw


def unique(items):
    out={}
    for key,val in items:
        if key in out:
            raise ValueError("Duplicate plan field.")
        out[key]=val
    return out


class InertMarkup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows=[]
        self.seen=set()

    def handle_starttag(self,tag,attrs):
        mapping=dict(attrs)
        if (tag in BLOCK or len(attrs)!=len(mapping) or "http-equiv" in mapping
                or any(k.startswith("on") or k in ("href","src","srcset","action","formaction")
                       for k in mapping)):
            raise ValueError("Active or navigable markup is not accepted.")
        if tag!="article" or "data-a09-id" not in mapping:
            return
        names={f"data-a09-{key}" for key in KEYS}
        if set(mapping)!=names:
            raise ValueError("Use the exact fictional observation attributes.")
        row={key:mapping[f"data-a09-{key}"] for key in KEYS}
        if (not isinstance(row["id"],str) or not ID.fullmatch(row["id"]) or row["id"] in self.seen
                or any(not isinstance(row[k],str) or not LABEL.fullmatch(row[k]) for k in ("vendor","item"))
                or not isinstance(row["unit-cents"],str) or not INTEGER.fullmatch(row["unit-cents"])
                or not isinstance(row["pack-count"],str) or not INTEGER.fullmatch(row["pack-count"])
                or int(row["pack-count"])>100):
            raise ValueError("Malformed or duplicate observation.")
        self.seen.add(row["id"])
        self.rows.append({**row,"source-line":str(self.getpos()[0])})
        if len(self.rows)>MAX_RECORDS:
            raise ValueError("Too many records on one page.")

    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)


def stage(plan_file):
    raw_plan=read_local(plan_file,".json")
    doc=json.loads(raw_plan.decode("utf-8"),object_pairs_hook=unique)
    if (type(doc) is not dict or set(doc)!={"schema","fictional","currency","pages"}
            or doc["schema"]!="a09-fictional-catalogue-capture-v1" or doc["fictional"] is not True
            or doc["currency"]!="USD"):
        raise ValueError("An explicit fictional USD plan with no destination is required.")
    pages=doc["pages"]
    if type(pages) is not list or not 2<=len(pages)<=MAX_PAGES:
        raise ValueError("Plan must explicitly list two to six local pages.")
    capture=[]
    ids=set()
    names=set()
    for page in pages:
        if type(page) is not dict or set(page)!={"id","file"}:
            raise ValueError("Each page takes an ID and a local file basename only.")
        ident,name=page["id"],page["file"]
        if (not isinstance(ident,str) or not ID.fullmatch(ident) or ident in ids
                or not isinstance(name,str) or name.casefold() in names):
            raise ValueError("Use distinct valid page IDs and filenames.")
        ids.add(ident)
        names.add(name.casefold())
        raw=read_local(name,".html")
        parser=InertMarkup()
        parser.feed(raw.decode("utf-8"))
        parser.close()
        if not parser.rows:
            raise ValueError("Every page needs one or more fictional observations.")
        source_hash=digest(raw)
        # Rebuild only typed fields. No raw HTML, comments, scripts, href or body instruction travels to the browser.
        markup=['<!doctype html><html><meta charset="utf-8"><title>A09 sanitized evidence</title><main>']
        for obs in parser.rows:
            safe={**obs,"source-file":name,"source-sha256":source_hash}
            attrs=" ".join(f'data-{key}="{escape(value,quote=True)}"' for key,value in safe.items())
            markup.append(f'<article {attrs}><h2>{escape(obs["item"])}</h2><p>{escape(obs["vendor"])}</p></article>')
        markup.append("</main></html>")
        payload="\n".join(markup).encode("utf-8")
        capture.append({"id":ident,"url":"/evidence/"+ident,"sha256":digest(payload),
                        "source_sha256":source_hash,"payload":payload})
    return digest(raw_plan),capture


class LocalHandler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        return

    def do_GET(self):
        origin=f"127.0.0.1:{self.server.server_port}"
        valid=self.headers.get_all("Host")==[origin]
        if not valid:
            reply,status=b"Open the exact loopback address.",400
        else:
            reply=self.server.routes.get(self.path)
            status=200 if reply is not None else 404
        payload=reply if reply is not None else b"Unknown reviewed route."
        self.send_response(status)
        self.send_header("Content-Type","text/html; charset=utf-8" if status==200 else "text/plain; charset=utf-8")
        self.send_header("Content-Length",str(len(payload)))
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cache-Control","no-store")
        self.send_header("Permissions-Policy","geolocation=(), camera=(), microphone=(), payment=()")
        policy="default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'"
        if status==200 and self.path=="/":
            policy+="; "+self.server.client_policy
        self.send_header("Content-Security-Policy",policy)
        self.end_headers()
        self.wfile.write(payload)


def make_server(plan_file):
    plan_sha,pages=stage(plan_file)
    listener=HTTPServer(("127.0.0.1",0),LocalHandler)
    try:
        routes={row["url"]:row["payload"] for row in pages}
        public=[{k:v for k,v in row.items() if k!="payload"} for row in pages]
        js=(ROOT/"research_browser.js").read_bytes()
        js=js.replace(b"__A09_PLAN__",json.dumps({"sha256":plan_sha,"pages":public},
                                                   ensure_ascii=True,sort_keys=True).encode("ascii"))
        if b"</script" in js.lower():
            raise ValueError("Unexpected client script.")
        html=(ROOT/"research_browser.html").read_bytes()
        routes["/"]=html.replace(b"__A09_SCRIPT__",js)
        listener.routes=routes
        hashed=b64encode(sha256(js).digest()).decode("ascii")
        port=listener.server_port
        allowed=" ".join(f"http://127.0.0.1:{port}{row['url']}" for row in pages)
        listener.client_policy=f"script-src 'sha256-{hashed}'; connect-src {allowed}"
        return listener
    except Exception:
        listener.server_close()
        raise


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument("--plan",required=True)
    args=p.parse_args(argv)
    try:
        with make_server(args.plan) as server:
            print(f"http://127.0.0.1:{server.server_port}/",flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    except (OSError,ValueError,RecursionError) as error:
        p.exit(2,f"A09 refused: {error}\n")


if __name__=="__main__":
    main()
