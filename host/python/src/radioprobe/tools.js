"use strict";
const el = id => document.getElementById(id);
const op = el("operation"), statusLine = el("status"), details = document.querySelector("details");
let capture = null;
function reset(message) {
    capture = null;
    el("result").replaceChildren();
    document.querySelector("pre").textContent = "";
    details.hidden = true;
    details.open = false;
    el("save").disabled = true;
    statusLine.dataset.error = "false";
    statusLine.textContent = message;
}
function selectTool() {
    reset("Ready");
    const read = op.value === "gatt.read";
    for (const key of ["tag","profile"]) el(key).parentElement.hidden = !read;
    el("tag").required = read;
    el("tag").disabled = !read;
    el("hint").textContent = read ? "Use a recent connectable tag for your own device. This opens a read-only connection." :
        op.value === "sensor.start" ? "Broadcast the demo until you run sensor.stop." :
        op.value === "rf.compare" ? "Compare two consecutive 32-sweep energy measurements." :
        "Run one check on the connected board.";
}
function render(data) {
    const rows = data.frames.filter(f => !["accepted","done"].includes(f.type));
    if (data.operation === "ble.scan") rows.sort((a,b) => b.rssi_dbm - a.rssi_dbm);
    const last = data.frames.at(-1);
    const count = rows.length ? rows.length+(rows.length === 1 ? " row" : " rows") : last.status === "complete" ? "No sample rows" : "No data";
    const loss = last.dropped == null ? "" : " / "+last.dropped+" dropped";
    statusLine.textContent = data.operation+" complete / "+count+loss;
    if (rows.length) {
        const table = document.createElement("table");
        const fields = [...new Set(rows.flatMap(Object.keys))].filter(k => !["type","id"].includes(k));
        const priority = ["name","value","devices","channel","rssi_dbm","tag","seq"];
        const keys = [...priority.filter(k => fields.includes(k)), ...fields.filter(k => !priority.includes(k))];
        const properties = data.operation === "system.info";
        const labels = properties ? ["Board property", "Value"] : keys;
        const values = properties ? keys.map(k => [k,rows[0][k]]) : rows.map(row => keys.map(k => row[k]));
        if (properties) table.className = "properties";
        const header = table.createTHead().insertRow();
        for (const label of labels) header.appendChild(document.createElement("th")).textContent = label;
        const body = table.createTBody();
        for (const cells of values) {
            const line = body.insertRow();
            for (const val of cells) {
                line.insertCell().textContent = val == null ? "-" : typeof val === "object" ? JSON.stringify(val) : String(val);
            }
        }
        el("result").append(table);
    }
    document.querySelector("pre").textContent = JSON.stringify(data.frames,null,2);
    details.hidden = false;
    capture = data;
    el("save").disabled = false;
}
op.onchange = selectTool;
el("controls").onsubmit = async event => {
    event.preventDefault();
    if (el("run").disabled) return;
    const request = {operation:op.value};
    if (op.value === "gatt.read") Object.assign(request,{tag:el("tag").value,profile:el("profile").value});
    reset("Running "+op.value);
    const controls = [op,el("run"),el("profile"),el("tag")];
    controls.forEach(c => c.disabled = true);
    try {
        const response = await fetch("/tools",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(request)});
        const data = await response.json();
        if (!response.ok) throw Error(data.error || "Check the port and retry.");
        render(data);
    } catch (e) {
        reset("Failed / "+e.message);
        statusLine.dataset.error = "true";
    } finally {
        controls.forEach(c => c.disabled = false);
        el("tag").disabled = op.value !== "gatt.read";
    }
};
el("save").onclick = () => {
    if (!capture) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(capture,null,2)],{type:"application/json"}));
    a.download = capture.operation+".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href),1000);
};
fetch("/tools/catalog").then(r => r.json()).then(groups => {
    for (const [label,items] of Object.entries(groups)) {
        const group = document.createElement("optgroup");
        group.label = label;
        for (const item of items) group.append(new Option(item,item));
        op.append(group);
    }
    selectTool();
    el("run").disabled = false;
}).catch(() => reset("Unable to load tools. Reload to retry."));
