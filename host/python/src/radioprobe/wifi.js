"use strict";
const byId = id => document.getElementById(id);
let busy = false, report = null;
async function request(data) {
    const response = await fetch("/wifi", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
    const result = await response.json();
    if (!response.ok) throw Error(result.error || "Check the device and retry.");
    return result;
}
const channels = new Map();
function selectChannel() {
    const field = byId("channel");
    field.replaceChildren(new Option("Strongest match",""));
    for (const [number,level] of channels.get(byId("ap").value) || [])
        field.add(new Option("Ch "+number+" · "+level+" dBm",String(number)));
    controls();
}
function controls() {
    byId("scan").disabled = busy;
    byId("stop").disabled = !busy;
    byId("ap").disabled = busy || byId("ap").options.length < 2;
    byId("samples").disabled = busy;
    byId("gateway").disabled = busy;
    byId("channel").disabled = busy || !byId("gateway").checked || !byId("ap").value;
    byId("start").disabled = busy || !byId("ap").value;
    byId("link").disabled = busy || byId("link").options.length < 2;
    byId("sense").disabled = busy || !byId("link").value;
    byId("save").disabled = busy || !report;
}
function measurements(title, headings, rows, target="rows") {
    const table = document.createElement("table");
    table.createCaption().textContent = title;
    const head = table.createTHead().insertRow();
    for (const name of headings) {
        const cell = document.createElement("th");
        cell.scope = "col";
        cell.textContent = name;
        head.append(cell);
    }
    const body = table.createTBody();
    for (const values of rows) {
        const row = body.insertRow();
        for (const value of values) row.insertCell().textContent = value ?? "—";
    }
    byId(target).append(table);
}
function show(result) {
    const counts = result.summary.counts;
    byId("summary").textContent = result.summary.rounds+" rounds · "+
        Object.entries(counts).map(([k,v])=>k.replaceAll("_"," ")+" "+v).join(" · ");
    const runs = result.summary.recovered_runs || [];
    if (counts.both_failed) byId("summary").textContent +=
        " · Shared failure runs with recovery and prior success "+runs.length;
    for (const run of runs) {
        const line = document.createElement("p");
        line.textContent = run.first_utc.slice(11,19)+" UTC · "+run.rounds+
            " shared failure rounds · "+run.partial_edges+" partial edge rounds · both paths back by "+
            run.recovery_utc.slice(11,19)+" UTC";
        byId("rows").append(line);
    }
    const gateway = result.summary.gateway;
    if (gateway) byId("summary").textContent += " · Gateway replies "+gateway.reply+
        " · No reply "+gateway.no_reply+" · Unavailable "+gateway.unavailable;
    const stats = result.summary.comparison;
    if (stats) {
        byId("summary").textContent += " · Paired "+stats.paired+" / "+result.summary.rounds;
        if (stats.paired) {
            byId("summary").textContent += " · Largest host offset "+stats.max_abs_offset_ms+" ms";
            const rows = [];
            for (const [name,path] of [["Probe",stats.probe],["Host",stats.host]]) {
                path.forEach((entry,i) => rows.push([name+" "+(i+1),entry.success,entry.failed,
                    entry.p50_ms,entry.p95_ms]));
            }
            measurements("Paired TCP checks · successful times in ms",
                ["Path","OK","Failed","P50","P95"],rows);
        }
    }
    const groups = result.summary.gateway_by_outcome;
    if (groups) {
        measurements("Probe gateway by TCP outcome",
            ["Outcome","Reply","Silent","N/A"],Object.entries(groups).map(([name,g])=>
                [name.replaceAll("_"," "),g.reply,g.no_reply,g.unavailable]));
    }
    const times = pair => pair ? pair.map(v=>v<0?"—":v).join(" / ") : "unpaired";
    for (const r of result.rounds) {
        const p = document.createElement("p");
        p.textContent = r.utc.slice(11,19)+" UTC · "+r.rssi_dbm+" dBm · Probe "+times(r.probe_ms)+
            " · Ch "+r.channel+" · Host "+times(r.host_ms);
        if (r.host_ms) p.textContent += " · "+r.outcome.replaceAll("_"," ");
        if (r.host_offsets_ms) p.textContent += " · Host starts "+r.host_offsets_ms.join(" / ")+" ms";
        if (r.tcp2_offset_ms != null) p.textContent += " · Probe 2 at +"+r.tcp2_offset_ms+" ms";
        if (gateway) {
            const ms = r.gateway_ms;
            p.textContent += " · Gateway "+(ms == null ? "unavailable" : ms < 0 ? "no reply" : ms+" ms");
        }
        byId("rows").append(p);
    }
}
function showSense(s) {
    const rate = s.breathing_bpm == null ? "No reliable estimate" :
        s.breathing_bpm + " cycles/min · breathing candidate only";
    byId("summary").textContent = s.motion.replaceAll("_"," ")+" · "+rate;
    const lines = [
        "Signal check · "+s.reason.replaceAll("_"," "),
        "Channel "+s.channel+" · "+s.usable+" / "+s.windows+" usable windows",
        s.frames+" accepted frames · "+s.rejected+" excluded · "+(s.duration_ms/1000).toFixed(1)+" s",
        "Longest sampling gap · "+s.max_gap_ms+" ms"
    ];
    if (s.coverage_by_sixth) lines.push("Usable samples in six equal time intervals · "+
        s.coverage_by_sixth.join(" / "));
    if (s.tested_groups) lines.push("Peak agreement · "+s.supporting_groups+" of "+s.tested_groups+" groups");
    if (s.half_rates) lines.push("First and second half · "+s.half_rates.join(" / ")+" cycles/min");
    if (s.motion_intervals?.length) {
        const seconds = ms => (ms/1000).toFixed(1);
        lines.push("Possible motion from capture start · "+s.motion_intervals.map(
            run=>seconds(run.start_ms)+"–"+seconds(run.end_ms)+" s").join(", "));
    }
    lines.push("Quiet does not establish that the room is empty. Periodicity cannot identify a person.");
    for (const text of lines) {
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
    if (scan) {
        ap.replaceChildren(new Option("Choose an open network",""));
        channels.clear();
        selectChannel();
    }
    controls();
    try {
        const result = await request(sense ? {action:"sense",ssid_hex:link.value} : scan ? {action:"list"} :
            {action:"compare",ssid_hex:ap.value,samples:Number(samples.value),gateway:byId("gateway").checked,
             channel:byId("gateway").checked ? Number(byId("channel").value)||null : null});
        if (result.cancelled) {
            byId("status").textContent = "Stopped";
            byId("summary").textContent = "Cancelled. No complete report.";
            return;
        }
        if (scan) {
            const seen = new Set();
            for (const net of result.networks.sort((a,b)=>b.rssi_dbm-a.rssi_dbm)) {
                const key = net.ssid_hex+"/"+net.auth_mode;
                if (net.open && net.ssid_hex) {
                    if (!channels.has(net.ssid_hex)) channels.set(net.ssid_hex,new Map());
                    const levels = channels.get(net.ssid_hex);
                    if (!levels.has(net.channel)) levels.set(net.channel,net.rssi_dbm);
                }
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
byId("ap").onchange = selectChannel;
byId("gateway").onchange = controls;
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

// Keep the local file out of the USB request and report export.
async function replayPath(file) {
    const stats=byId("pathStats"), target=byId("pathEvents");
    target.replaceChildren();
    if(!file)return;
    byId("pathLog").disabled=true;
    try {
        if(file.size>64*1024*1024)throw Error("Choose a file up to 64 MiB.");
        let total=0, skipped=0, missing=0, previous=null, run=null;
        const events=[];
        for(const line of (await file.text()).split("\n")){
            if(!line.trim())continue;
            const r=JSON.parse(line);
            if(r?.type!=="sample"){previous=null;run=null;continue;}
            if(![r.seq,r.boot].every(Number.isInteger)||!Number.isFinite(r.epoch)||
                !Number.isFinite(new Date(r.epoch*1000).getTime())||!("arp_ms" in r))
                throw Error("Expected pathwatch JSONL with timestamps.");
            total++;
            const pair=r.host_ms;
            const usable=Array.isArray(pair)&&pair.length===2&&pair.every(Number.isFinite);
            if(r.tcp_skipped===true)skipped++;
            else if(!usable)missing++;
            let kind=null;
            if(r.arp_ms===-1)kind="Gateway ARP timeout";
            else if(r.tcp_skipped!==true&&usable&&pair.every(v=>v===-1)&&
                [r.tcp1_ms,r.tcp2_ms].every(v=>Number.isFinite(v)&&v>=0))
                kind="Host TCP failed · probe reached both";
            const continuous=previous&&previous.boot===r.boot&&previous.seq+1===r.seq&&
                r.epoch>previous.epoch&&r.epoch-previous.epoch<1.5;
            if(!kind)run=null;
            else {
                if(!continuous||run?.kind!==kind){
                    run={kind,time:new Date(r.epoch*1000).toLocaleString(),n:0,echo:0};
                    events.push(run);
                }
                run.n++;
                if(r.gateway_ms===-1)run.echo++;
            }
            previous=r;
        }
        if(!total)throw Error("No path samples found.");
        stats.textContent=total+" rounds · "+skipped+" scheduled TCP skips · "+missing+
            " unpaired · "+events.length+(events.length===1?" event":" events")+" · latest 100 shown";
        if(events.length)measurements("Observed events",["Local start","Observation","Rounds","ICMP timeouts"],
            events.slice(-100).reverse().map(e=>[e.time,e.kind,e.n,e.echo]),"pathEvents");
    } catch(e) {
        stats.textContent=e instanceof SyntaxError?"Invalid JSONL. Check for a partial line.":e.message;
    } finally {byId("pathLog").disabled=false;}
}
byId("pathLog").onchange=e=>replayPath(e.target.files[0]);
