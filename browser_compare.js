"use strict";
const pins = Object.freeze(__PINS__);
const sources = Object.freeze([["cairn", "/cairn"], ["rook", "/rook"]]);
const keys = Object.freeze(["vendor","sku","label","currency","unit-cents","pack-count"]);
const names = Object.freeze({cairn:"Cairn",rook:"Rook"});
const el = id => document.getElementById(id);
const inputs = [el("qty"),el("budget")];
const status = el("status");
let current = null;
let generation = 0;
function integer(raw, min, max) {
    if (!/^[1-9][0-9]{0,6}$/.test(raw)) throw new Error("invalid integer");
    const n = Number(raw);
    if (!Number.isSafeInteger(n) || n < min || n > max) throw new Error("out of range");
    return n;
}
function money(cents) {
    return "$" + Math.floor(cents / 100) + "." + String(cents % 100).padStart(2,"0");
}
function clear(message) {
    current = null;
    el("rows").replaceChildren();
    el("table-wrap").hidden = true;
    el("vendor").value = "";
    el("vendor").disabled = true;
    el("draft").disabled = true;
    el("draft-output").textContent = "";
    status.textContent = message;
}
async function readFixture([vendor,path]) {
    if (location.protocol !== "http:" || location.hostname !== "127.0.0.1" ||
        location.pathname !== "/browser-compare" || location.search ||
        !window.isSecureContext || !crypto.subtle) throw new Error("unsupported local context");
    const url = location.origin + path;
    const res = await fetch(url,{mode:"same-origin",redirect:"error",credentials:"omit",cache:"no-store",referrerPolicy:"no-referrer"});
    if (!res.ok || res.url !== url || res.redirected ||
        !/^text\/html(?:;|$)/i.test(res.headers.get("content-type") || "")) throw new Error("unexpected fixture");
    const bytes = await res.arrayBuffer();
    if (bytes.byteLength > 16384) throw new Error("oversize fixture");
    const digest = [...new Uint8Array(await crypto.subtle.digest("SHA-256",bytes))]
        .map(x => x.toString(16).padStart(2,"0")).join("");
    if (digest !== pins[vendor]) throw new Error("fixture pin mismatch");
    const parsed = new DOMParser().parseFromString(new TextDecoder("utf-8",{fatal:true}).decode(bytes),"text/html");
    const meta = [...parsed.head.querySelectorAll("meta[name]")];
    if (meta.length !== keys.length) throw new Error("unexpected typed fields");
    const fields = Object.create(null);
    for (const key of keys) {
        const matching = meta.filter(n => n.getAttribute("name") === "fixture." + key);
        if (matching.length !== 1 || !matching[0].hasAttribute("content")) throw new Error("missing or duplicate field");
        fields[key] = matching[0].getAttribute("content");
    }
    if (fields.vendor !== vendor || fields.sku !== "A5-LINED" || fields.label !== "A5 lined notebook" ||
        fields.currency !== "USD" || integer(fields["pack-count"],1,1) !== 1) throw new Error("nonmatching fictional pack");
    return {vendor,unit:integer(fields["unit-cents"],1,9999999),digest};
}
for (const input of inputs) input.addEventListener("input",() => {
    generation += 1;
    clear("Inputs changed. Compare again to create a new review.");
});
el("vendor").addEventListener("change",() => {el("draft-output").textContent = "";});
el("compare").addEventListener("click",async () => {
    const ready = ++generation;
    clear("Checking the two pinned fictional catalogues.");
    let qty,budget;
    try {qty = integer(inputs[0].value,1,50); budget = integer(inputs[1].value,1,9999999);}
    catch (_) {clear("Use whole packs from 1 to 50 and a whole positive pretax cap in cents.");return;}
    try {
        const offers = (await Promise.all(sources.map(readFixture))).map(x => ({...x, subtotal:x.unit*qty}));
        if (ready !== generation) return;
        for (const x of offers) {
            const row = document.createElement("tr");
            for (const [i,value] of [names[x.vendor],money(x.unit),String(qty),money(x.subtotal),x.subtotal <= budget ? "Yes" : "No"].entries()) {
                const cell = document.createElement(i===0?"th":"td");
                if (i===0) cell.scope = "row";
                cell.textContent = value;
                row.append(cell);
            }
            el("rows").append(row);
        }
        current = {offers,qty,budget};
        el("table-wrap").hidden = false;
        el("vendor").disabled = false;
        el("draft").disabled = false;
        status.textContent = "Two pinned fictional catalogues verified. Pretax cap " + money(budget) + ".";
    } catch (_) {
        if (ready === generation) clear("Comparison unavailable: both pinned fictional documents must verify. No draft was generated.");
    }
});
el("draft").addEventListener("click",() => {
    el("draft-output").textContent = "";
    const item = current?.offers.find(x => x.vendor === el("vendor").value);
    if (!item) {status.textContent = "Choose a fictional vendor after a verified comparison.";return;}
    if (item.subtotal > current.budget) {status.textContent = "Draft withheld: the selected fictional subtotal exceeds the pretax cap.";return;}
    el("draft-output").textContent = JSON.stringify({
        scope:"Local fictional review only", vendor:names[item.vendor], sku:"A5-LINED",
        packs:current.qty,unit_cents:item.unit,subtotal_cents:item.subtotal,
        pretax_cap_cents:current.budget,fixture_sha256:item.digest,external_actions:0
    },null,2);
    status.textContent = "Local fictional review draft generated. Nothing was sent.";
});
