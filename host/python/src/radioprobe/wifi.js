"use strict";
const byId = id => document.getElementById(id);
let busy = false, report = null;
async function request(data) {
    const response = await fetch("/wifi", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
    const result = await response.json();
    if (!response.ok) throw Error(result.error || "Check the device and retry.");
    return result;
}
function controls() {
    byId("scan").disabled = busy;
    byId("stop").disabled = !busy;
    byId("ap").disabled = busy || byId("ap").options.length < 2;
    byId("samples").disabled = busy;
    byId("start").disabled = busy || !byId("ap").value;
    byId("link").disabled = busy || byId("link").options.length < 2;
    byId("sense").disabled = busy || !byId("link").value;
    byId("save").disabled = busy || !report;
}
function show(result) {
    const counts = result.summary.counts;
    byId("summary").textContent = result.summary.rounds+" rounds · "+
        Object.entries(counts).map(([k,v])=>k.replaceAll("_"," ")+" "+v).join(" · ");
    const times = pair => pair ? pair.map(v=>v<0?"—":v).join(" / ") : "unpaired";
    for (const r of result.rounds) {
        const p = document.createElement("p");
        p.textContent = r.utc.slice(11,19)+" UTC · "+r.rssi_dbm+" dBm · Probe "+times(r.probe_ms)+
            " · Host "+times(r.host_ms)+" · "+r.outcome.replaceAll("_"," ");
        byId("rows").append(p);
    }
}
function showSense(s) {
    const rate = s.breathing_bpm == null ? "No reliable estimate" :
        s.breathing_bpm + " cycles/min · breathing candidate only";
    byId("summary").textContent = s.motion.replaceAll("_"," ")+" · "+rate;
    for (const text of [
        "Signal check · "+s.reason.replaceAll("_"," "),
        "Channel "+s.channel+" · "+s.usable+" / "+s.windows+" usable windows",
        s.frames+" accepted frames · "+s.rejected+" excluded · "+(s.duration_ms/1000).toFixed(1)+" s",
        "Quiet does not establish that the room is empty. Periodicity cannot identify a person."
    ]) {
        const p = document.createElement("p");
        p.textContent = text;
        byId("rows").append(p);
    }
}
async function run(scan, sense=false) {
    const ap = byId("ap"), samples = byId("samples");
    const link = byId("link");
    if (sense && !link.value) return;
    if (busy || (!scan && !sense && (!ap.value || !samples.reportValidity() || !samples.value))) return;
    busy = true;
    report = null;
    byId("legend").hidden = scan || sense;
    byId("rows").replaceChildren();
    byId("summary").textContent = "Waiting for results";
    byId("notice").textContent = "";
    byId("status").textContent = scan ? "Listening" : sense ? "Measuring CSI" : "Comparing";
    if (scan) link.replaceChildren(new Option("Choose your access point",""));
    if (scan) ap.replaceChildren(new Option("Choose an open network",""));
    controls();
    try {
        const result = await request(sense ? {action:"sense",ssid_hex:link.value} : scan ? {action:"list"} :
            {action:"compare",ssid_hex:ap.value,samples:Number(samples.value)});
        if (result.cancelled) {
            byId("status").textContent = "Stopped";
            byId("summary").textContent = "Cancelled. No complete report.";
            return;
        }
        if (scan) {
            const seen = new Set();
            for (const net of result.networks.sort((a,b)=>b.rssi_dbm-a.rssi_dbm)) {
                const key = net.ssid_hex+"/"+net.auth_mode;
                if (seen.has(key)) continue;
                seen.add(key);
                const label = (net.ssid || "Hidden")+" · "+(net.open?"open":"protected")+
                    " · ch "+net.channel+" · "+net.rssi_dbm+" dBm";
                const option = new Option(label,net.ssid_hex);
                option.disabled = !net.open || !net.ssid_hex;
                ap.add(option);
                if (net.ssid_hex) link.add(new Option(label,net.ssid_hex));
            }
            byId("summary").textContent = seen.size+" network entries. Choose an open network for TCP or your own link for CSI.";
        } else {
            report = result;
            if (sense) showSense(result.sensing); else show(result);
        }
        byId("status").textContent = "Complete";
    } catch (e) {
        byId("status").textContent = "Failed";
        byId("summary").textContent = "No complete report.";
        byId("notice").textContent = e.message;
    } finally { busy = false; controls(); }
}
byId("sense").onclick = ()=>run(false,true);
byId("link").onchange = controls;
byId("scan").onclick = ()=>run(true);
byId("start").onclick = ()=>run(false);
byId("ap").onchange = controls;
byId("stop").onclick = async ()=>{
    try {
        const result = await request({action:"stop"});
        if (busy && result.requested) byId("status").textContent="Stopping";
    } catch (e) { byId("notice").textContent=e.message; }
};
byId("save").onclick = ()=>{
    if (!report) return;
    const link=document.createElement("a");
    link.href=URL.createObjectURL(new Blob([JSON.stringify(report)],{type:"application/json"}));
    link.download="wifi-check.json";
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
