"use strict";
const el = s => document.querySelector(s);
const date = t => new Date(t*1000).toLocaleString();
function node(tag, value) {
  const n = document.createElement(tag);
  n.textContent = value;
  return n;
}
let generation = 0;
async function refresh() {
  const id = ++generation;
  try {
    const d = await (await fetch("/network/data?hours="+el("#hours").value)).json();
    if(id !== generation) return;
    if(d.installed === false) {
      el("#sync").textContent = "Monitor not installed";
      return;
    }
    const c = d.counts;
    el("#workers").replaceChildren();
    for(const [key,label] of [["host","Computer"],["probe","ESP32"],["alerts","Bark"]]) {
      const s = d.status[key] || {};
      const age = Math.round(d.end-s.updated);
      const card = node("article",label);
      const stale = age > (key==="host" ? (d.settings.interval||30)+25 : key==="probe"?15:65);
      card.append(node("strong",stale?"Stale":s.state||"Waiting"));
      if(s.updated) card.append(age+" s ago · "+(key==="host"?"WAN "+(s.link||"unknown"):
        key==="alerts"?(s.pending??0)+" queued":"ARP "+(s.arp===-1?"timeout":(s.arp??"—")+" ms")));
      el("#workers").append(card);
    }
    el("#total").textContent = c.failed+" of "+c.attempted+" HTTP checks failed";
    el("#detail").textContent = c.skipped+" skipped · "+c.dns_failed+" router DNS failures during checks · "+
      c.arp_failed+" ARP timeouts across "+c.probe+" probe samples · "+d.files+" archived files";
    el("#start").textContent = date(d.start);
    const peak = Math.max(1,...d.buckets.map(b=>b[1]));
    el("#chart").replaceChildren(...d.buckets.map(([total,bad,skip,arp],i)=>{
      const b = document.createElement("div");
      b.className = "bar "+(!total?"empty":bad?"":"ok");
      b.style.height = bad*100/peak+"%";
      b.title = date(d.start+i*(d.end-d.start)/48)+" · "+bad+"/"+total+" failed · "+skip+" skipped · "+arp+" ARP timeouts";
      return b;
    }));
    el("tbody").replaceChildren(...d.events.map(([t,...values])=>{
      const tr = document.createElement("tr");
      tr.append(...[date(t),...values].map(x=>node("td",x==null||x===""?"—":x)));
      return tr;
    }));
    if(el("form").hidden) {
      for(const k of ["probe","alerts"]) el("#"+k).checked = d.settings[k]!==false;
      el("#interval").value = d.settings.interval||30;
      el("form").hidden = false;
    }
    el("#sync").textContent = date(d.end);
  } catch { el("#sync").textContent = "Refresh failed · readings may be stale"; }
}
el("form").onsubmit = async e=>{
  e.preventDefault();
  try {
    const body = JSON.stringify({probe:el("#probe").checked,alerts:el("#alerts").checked,interval:+el("#interval").value});
    const r = await fetch("/network/options",{method:"POST",headers:{"Content-Type":"application/json"},body});
    if(!r.ok) throw Error();
    el("#result").textContent = "Saved";
    refresh();
  } catch { el("#result").textContent = "Save failed"; }
};
el("#hours").onchange = refresh;
refresh();
setInterval(refresh,30000);
