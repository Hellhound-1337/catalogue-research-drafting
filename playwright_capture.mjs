/* A09 product runtime, not a screenshot harness. Never continues a browser request. */
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';

const [modulePath, chromePath] = process.argv.slice(2);
const require = createRequire(import.meta.url);
const { chromium } = require(modulePath);
const names = ['left','right'];
const urls = names.map(k=>'http://127.0.0.1/a09-approved-excerpt/'+k);
const sha = value => createHash('sha256').update(value).digest('hex');
let b;
try {
  let raw = '';
  for await (const chunk of process.stdin.setEncoding('utf8')) {
    raw += chunk;
    if (Buffer.byteLength(raw)>330000) throw Error('input limit');
  }
  const pages=JSON.parse(raw);
  if (!Array.isArray(pages)||pages.length!==2||pages.some(p=>typeof p!=='string'||Buffer.byteLength(p)>150000))
    throw Error('invalid explicit source pair');
  b=await chromium.launch({executablePath:chromePath,headless:true,chromiumSandbox:true,timeout:6000,
    handleSIGTERM:false,handleSIGINT:false,handleSIGHUP:false,
    args:['--disable-extensions','--disable-background-networking','--disable-default-apps',
      '--disable-sync','--disable-component-update','--no-first-run','--no-pings','--no-proxy-server',
      '--host-resolver-rules=MAP * ~NOTFOUND']});
  const terminate=()=>{void b.close().finally(()=>process.exit(2));};
  process.once('SIGTERM',terminate);
  process.once('SIGINT',terminate);
  const context=await b.newContext({serviceWorkers:'block',acceptDownloads:false});
  const page=await context.newPage();
  let expected=0;
  let permits=0;
  let denied=0;
  await context.route('**/*',async route=>{
    const req=route.request(), valid=req.method()==='GET' && req.isNavigationRequest()
      && req.url()===urls[expected] && req.frame()===page.mainFrame() && !req.redirectedFrom()
      && permits===expected;
    if(!valid){denied++;return route.abort('blockedbyclient');}
    permits++;
    return route.fulfill({status:200,headers:{
      'content-type':'text/html; charset=utf-8','cache-control':'no-store',
      'content-security-policy':"default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
      'referrer-policy':'no-referrer'
    },body:pages[expected]});
  });
  const captures=[];
  for(;expected<2;expected++){
    const res=await page.goto(urls[expected],{timeout:3000,waitUntil:'domcontentloaded'});
    if(!res||res.status()!==200||page.url()!==urls[expected]||res.request().redirectedFrom()||permits!==expected+1)
      throw Error('not the exact allowed browser navigation');
    const rows=await page.locator('[data-a09-field]').evaluateAll(nodes=>nodes.map(el=>({
      tag:el.dataset.a09Field, line:Number(el.dataset.a09Line), text:el.textContent,
    })));
    if(rows.length>250||rows.some(row=>typeof row.text!=='string'||row.text.length>4800))
      throw Error('DOM evidence row limit');
    captures.push({url:page.url(),projection_sha256:sha(pages[expected]),rows});
  }
  console.log(JSON.stringify({engine:'Playwright Core 1.65.2',browser:b.version(),
    bounded_navigation_count:permits,denied_browser_requests:denied,external_requests:0,captures}));
} catch {
  process.stderr.write('A09 isolated Playwright capture failed or exceeded the bounded review policy.\n');
  process.exitCode=2;
} finally {
  if(b)await b.close();
}
