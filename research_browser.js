"use strict";
const plan=Object.freeze(__A09_PLAN__);
const el=id=>document.getElementById(id);
let read=[];
let active=[];
const amount = cents => "$"+Math.floor(cents/100)+"."+String(cents%100).padStart(2,"0");
const rule=/^[a-z][a-z0-9-]{0,23}$/;
const text=/^[A-Za-z0-9][A-Za-z0-9 &().,'/-]{0,35}$/;
const num=/^[1-9][0-9]{0,5}$/;
el("inventory").textContent=plan.pages.map(x=>x.id).join(" → ");
function empty(message) {
  active=[];
  el("results").replaceChildren();
  el("memo").textContent="";
  el("summary").textContent="No memo prepared.";
  el("machine").hidden=true;
  el("machine").open=false;
  el("draft").disabled=true;
  el("status").textContent=message;
}
async function capture(page) {
  if (location.hostname!=="127.0.0.1"||location.protocol!=="http:"||location.pathname!=="/"||location.search||
      !crypto.subtle||!rule.test(page.id)||page.url!=="/evidence/"+page.id) throw new Error("invalid context");
  const url=location.origin+page.url;
  const reply=await fetch(url,{mode:"same-origin",redirect:"error",credentials:"omit",cache:"no-store",
          referrerPolicy:"no-referrer",signal:AbortSignal.timeout(3000)});
  if (!reply.ok||reply.url!==url||reply.redirected||!/^text\/html(?:;|$)/i.test(reply.headers.get("content-type")||""))
    throw new Error("unexpected page response");
  const buffer=await reply.arrayBuffer();
  if (buffer.byteLength>32768) throw new Error("oversize");
  const hash=[...new Uint8Array(await crypto.subtle.digest("SHA-256",buffer))]
    .map(c=>c.toString(16).padStart(2,"0")).join("");
  if (hash!==page.sha256) throw new Error("capture digest mismatch");
  const doc=new DOMParser().parseFromString(new TextDecoder("utf-8",{fatal:true}).decode(buffer),"text/html");
  const rows=[...doc.querySelectorAll("main>article")];
  if (!rows.length||rows.length>12) throw new Error("row count");
  const ids=new Set();
  return rows.map(node=>{
    const d=node.dataset;
    if (["id","item","vendor","unitCents","packCount","sourceLine","sourceFile","sourceSha256"].some(k=>typeof d[k]!=="string"))
      throw new Error("missing typed field");
    if (!rule.test(d.id)||ids.has(d.id)||!text.test(d.item)||!text.test(d.vendor)||
        !num.test(d.unitCents)||!num.test(d.packCount)||Number(d.packCount)>100||
        !num.test(d.sourceLine)||d.sourceSha256!==page.source_sha256||
        !/^[A-Za-z0-9][A-Za-z0-9_-]{0,39}\.html$/.test(d.sourceFile)) throw new Error("typed field mismatch");
    ids.add(d.id);
    return {id:d.id,vendor:d.vendor,item:d.item,pack:Number(d.packCount),cents:Number(d.unitCents),
            page:page.id,source:d.sourceFile,line:Number(d.sourceLine),sha256:d.sourceSha256,capture_sha256:hash};
  });
}
const key=row=>row.item+" | "+row.pack;
const comparable=rows=>new Set(rows.map(r=>r.sha256)).size>=2;
function compare() {
  empty("Choose a captured pack.");
  const wanted=el("item").value;
  if (!wanted) return;
  active=read.filter(r=>key(r)===wanted).sort((a,b)=>a.cents-b.cents||a.page.localeCompare(b.page));
  for (const row of active) {
    const tr=document.createElement("tr");
    for (const [i,label] of [row.vendor,row.item+" × "+row.pack,amount(row.cents),row.source+" · line "+row.line].entries()) {
      const cell=document.createElement(i===0?"th":"td");
      if (i===0) cell.scope="row";
      cell.textContent=label;
      tr.append(cell);
    }
    el("results").append(tr);
  }
  el("draft").disabled=!comparable(active);
  el("status").textContent=!comparable(active) ? "Fewer than two distinct sources; no comparison memo."
       : active.length+" equivalent pack observations, sorted by price. Source hashes verified in browser.";
}
el("item").addEventListener("change",compare);
el("run").addEventListener("click",async ()=>{
  el("run").disabled=true;
  el("item").disabled=true;
  el("item").replaceChildren();
  read=[];
  empty("Reading and verifying local pages.");
  try {
    for (const page of plan.pages) read.push(...await capture(page));
    for (const k of [...new Set(read.map(key))].sort()) {
      const opt=document.createElement("option");
      opt.value=k;
      opt.textContent=k.replace(" | "," × ");
      el("item").append(opt);
    }
    el("item").disabled=false;
    compare();
  } catch (_) {
    read=[];
    empty("Capture refused. Check the plan and restart using authorized local inputs. Nothing was sent.");
  } finally {
    el("run").disabled=false;
  }
});
el("draft").addEventListener("click",()=>{
  if (!comparable(active)) return;
  const spread=active.at(-1).cents-active[0].cents;
  el("summary").textContent=active[0].item+" × "+active[0].pack+" spans "+amount(active[0].cents)+" to "+amount(active.at(-1).cents)+" across the reviewed fictional pages, a "+amount(spread)+" difference. This is a local memo, not an order.";
  el("machine").hidden=false;
  el("memo").textContent=JSON.stringify({scope:"Fictional local evidence only",currency:"USD",
    plan_sha256:plan.sha256,read_pages:plan.pages.map(x=>x.id),observations:active,
    difference_cents:spread,external_actions:0,submitted:false},null,2);
  el("status").textContent="Local research memo prepared. Nothing was sent.";
});
