"use strict";
// Approval-scoped Playwright QA for this app only. Uses an already-installed Chrome executable.
const { chromium } = require(process.env.A09_PLAYWRIGHT_CORE || "playwright-core");
const { strict: check } = require("node:assert");
const { createHash } = require("node:crypto");
const { readFileSync, writeFileSync, mkdirSync } = require("node:fs");
const { performance } = require("node:perf_hooks");
const path = require("node:path");

async function main() {
  const [origin,folder]=process.argv.slice(2);
  if (!/^http:\/\/127\.0\.0\.1:[1-9][0-9]{0,4}\/$/.test(origin || "") || !folder)
    throw new Error("Pass the approved loopback app URL and a new evidence output directory.");
  const executablePath=process.env.A09_CHROME_EXECUTABLE;
  if (!executablePath) throw new Error("Provide the already-installed Chrome executable.");
  mkdirSync(folder,{recursive:false});
  const browser=await chromium.launch({executablePath,headless:true,chromiumSandbox:true,
    args:["--disable-background-networking","--disable-component-update","--no-pings"]});
  try {
    const originAllowed=new Set([origin,origin+"evidence/cedar",origin+"evidence/maple"]);
    const runs=[];
    for (const viewport of [{width:1280,height:830},{width:390,height:844}]) {
      const requests=[];
      const denied=[];
      const open=await browser.newContext({viewport,serviceWorkers:"block"});
      await open.route("**/*",route=>{
        const request=route.request();
        if (request.method()==="GET"&&originAllowed.has(request.url())) {
          requests.push(new URL(request.url()).pathname);
          return route.continue();
        }
        denied.push(request.method());
        return route.abort();
      });
      const page=await open.newPage();
      const start=performance.now();
      await page.goto(origin,{waitUntil:"domcontentloaded"});
      await page.getByRole("button",{name:"Read approved pages"}).click({timeout:3000});
      await page.getByRole("combobox",{name:"Compare equivalent packs"}).selectOption("Graphite set | 3");
      const table=page.getByRole("table");
      check.equal(await table.getByRole("row").count(),3);
      check.match(await table.getByRole("row").nth(1).innerText(),/Cedar\s+Graphite set × 3\s+\$7\.25/);
      check.match(await table.getByRole("row").nth(2).innerText(),/Maple\s+Graphite set × 3\s+\$8\.10/);
      await page.getByRole("button",{name:"Prepare local evidence memo"}).click({timeout:3000});
      check.match(await page.locator("#summary").innerText(),/\$0\.85 difference/);
      const memo=JSON.parse(await page.locator("#memo").textContent());
      check.deepEqual(memo.read_pages,["cedar","maple"]);
      check.equal(memo.difference_cents,85);
      check.equal(memo.external_actions,0);
      check.equal(memo.submitted,false);
      for (const [i,row] of memo.observations.entries()) {
        check.equal(row.sha256,createHash("sha256").update(readFileSync(
          path.join(__dirname,"research_fixtures",["cedar.html","maple.html"][i]))).digest("hex"));
        check.equal(row.line,4);
        check.equal(row.pack,3);
      }
      check.deepEqual(requests,["/","/evidence/cedar","/evidence/maple"]);
      check.deepEqual(denied,[]);
      const filename=viewport.width===390?"narrow.png":"desktop.png";
      await page.screenshot({path:path.join(folder,filename),fullPage:true});
      runs.push({viewport,visible_prices:[725,810],difference_cents:85,requests,denied,
                 observed_render_and_screenshot_ms:Math.round(performance.now()-start),filename});
      await open.close();
    }
    const evidence={engine:"installed Chrome, actual Playwright UI",version:browser.version(),runs};
    writeFileSync(path.join(folder,"browser-run.json"),JSON.stringify(evidence,null,2)+"\n",{flag:"wx"});
    console.log(JSON.stringify(evidence,null,2));
  } finally {
    await browser.close();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
