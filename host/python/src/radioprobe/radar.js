"use strict";
const $ = id => document.getElementById(id);
const put = (id, value) => { $(id).textContent = value; };
const clock = t => new Date(t*1000).toLocaleTimeString([], {hour12:false});
const date = t => new Date(t*1000).toLocaleString([], {month:"short",day:"numeric",hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:false});
const colors = {known:"#58e8c5",regular:"#98aeff",repeat:"#ff93bb",new:"#ffbd73"};
const kinds = {first:"First seen",lost:"Signal lost",return:"Returned",resume:"Resumed"};
const category = r => r.label ? "known" : r.hits>=60 && r.last-r.first>=900 ? "regular" : r.visits>1 ? "repeat" : "new";
const nameOf = r => (r.num ? "#"+String(r.num).padStart(2,"0") : "#"+r.id.slice(-6).toUpperCase())+(r.label?" "+r.label:"");
const range = r => r.reference==null ? (r.level>=-55?"Near":r.level>=-72?"Mid":"Weak") :
    "~"+Math.pow(10,(r.reference-r.level)/25).toFixed(1)+" m";
function hint(r){
    if(r.category==="?"||r.brand==="?")return "Conflicting evidence";
    const brand = r.brand==="?"?"":r.brand||"";
    const model = r.category==="?"?"":r.category||"";
    if(model && (model.startsWith("AirPods")||model==="Apple Watch"||model==="iPhone"))return model;
    return [brand,model].filter(Boolean).join(" ")||"Unknown";
}
const basis={protocol:"Broadcast family",apple_gap:"Company + device class",pairing:"Audio product code",product_name:"Advertised product name",
    appearance:"Device class",service:"Service",name:"Name prefix",conflict:"Conflicting claims"};
let data, key="", page=0, revision=0, editing="", points=[], pending=false, timer;
function node(tag,text,style=""){
    const n=document.createElement(tag);
    n.textContent=text; n.className=style;
    return n;
}
function pair(label,value){
    const row=node("div","","pair");
    row.append(node("span",label),node("b",value));
    return row;
}
function select(id){
    key=id; editing=""; put("saved",""); refresh();
    if(innerWidth<1160) document.querySelector(".detail").scrollIntoView({behavior:"smooth",block:"nearest"});
}
function radar(rows){
    const c=$("radar").getContext("2d");
    c.clearRect(0,0,920,920);
    c.save(); c.translate(460,460);
    function circle(x,y,r,fill,stroke){
        c.beginPath(); c.arc(x,y,r,0,Math.PI*2);
        if(fill){ c.fillStyle=fill; c.fill(); }
        if(stroke){ c.strokeStyle=stroke;c.stroke(); }
    }
    c.lineWidth=2;
    for(let i=0;i<72;i++){
        const t=i*Math.PI/36;
        c.beginPath(); c.moveTo(428*Math.cos(t),428*Math.sin(t));
        const radius=i%6?437:446;
        c.lineTo(radius*Math.cos(t),radius*Math.sin(t));c.strokeStyle="#47626b";c.stroke();
        if(i%9===0){c.beginPath();c.moveTo(0,0);c.lineTo(420*Math.cos(t),420*Math.sin(t));c.strokeStyle="#27434b";c.stroke();}
    }
    const radius=v=>Math.max(38,Math.min(420,(Math.abs(v)-20)*5.25));
    for(const db of [40,60,80,100]){
        const r=radius(db);
        circle(0,0,r,null,"#38606a");
        c.font="23px ui-monospace,monospace"; c.fillStyle="#9fb8bf";c.fillText("-"+db,8,-r+26);
    }
    circle(0,0,23,"#58e8c51b","#58e8c56b");circle(0,0,9,"#baffec");
    points=[];
    for(const row of rows){
        const r=radius(row.level);
        let t=parseInt(row.id.slice(0,6),16)/0x1000000*Math.PI*2;
        let x,y;
        for(let i=0;i<64;i++,t+=.183){
            x=r*Math.cos(t); y=r*Math.sin(t);
            if(points.every(p=>Math.hypot(p.x-x,p.y-y)>32))break;
        }
        points.push({x,y,row});
        const color=colors[category(row)], faded=row.state==="fading";
        if(!faded)circle(x,y,22,color+"19");
        c.lineWidth=3;
        circle(x,y,10,faded?"#132830":color,faded?"#889fab":color);
        if(row.id===key)circle(x,y,20,null,"white");
    }
    c.restore();
}
function dot(e){
    const rect=$("radar").getBoundingClientRect();
    const x=(e.clientX-rect.left)*920/rect.width-460, y=(e.clientY-rect.top)*920/rect.height-460;
    return points.filter(p=>Math.hypot(p.x-x,p.y-y)<26).sort((a,b)=>Math.hypot(a.x-x,a.y-y)-Math.hypot(b.x-x,b.y-y))[0]?.row;
}
$("radar").onclick=e=>{const row=dot(e);if(row)select(row.id);};
$("radar").onmousemove=e=>{const r=dot(e);$("radar").title=r?nameOf(r)+" · "+r.level+" dBm · "+range(r):"";};
function plot(id, rows, field, min, max, start, end){
    const el=$(id), c=el.getContext("2d"), w=el.width,h=el.height;
    c.clearRect(0,0,w,h);c.font="20px ui-monospace,monospace";
    for(const n of [min,(min+max)/2,max]){
        const y=h-20-(n-min)/(max-min)*(h-40);
        c.fillStyle="#91a9ba";c.fillText(Math.round(n),0,y+6);
        c.fillStyle="#263b4a";c.fillRect(60,y,w-60,2);
    }
    let prev;
    for(const r of rows){
        const x=66+(w-76)*(r.minute-start)/Math.max(1,end-start);
        const y=h-20-Math.max(0,Math.min(1,(r[field]-min)/(max-min)))*(h-40);
        c.fillStyle="#58e8c5"; c.strokeStyle="#58e8c5";c.lineWidth=3;
        if(field==="peak")c.fillRect(x-4,y,9,h-18-y);
        else{
            if(prev && prev.minute+1===r.minute){c.beginPath();c.moveTo(prev.x,prev.y);c.lineTo(x,y);c.stroke();}
            c.beginPath();c.arc(x,y,4,0,Math.PI*2);c.fill();
        }
        prev={x,y,minute:r.minute};
    }
}
function events(id, rows){
    $(id).replaceChildren(...rows.map(r=>{
        const b=node("button","","entry");
        b.append(node("span",id==="events"?nameOf(r):date(r.at)),node("span",kinds[r.kind]),
                 node("span",id==="events"?date(r.at):""));
        b.onclick=()=>select(r.id);
        return b;
    }));
    if(!rows.length)put(id,"No changes recorded.");
}
function roster(){
    if(!data)return;
    const f=$("filter").value, q=$("search").value.trim().toLowerCase();
    const history=f==="history";
    const rows=history?data.history:data.live.filter(r=>(f==="all"||category(r)===f)&&
        (nameOf(r)+" "+r.id+" "+hint(r)+" "+(r.brand||"")).toLowerCase().includes(q));
    $("pages").hidden=!history; $("prev").disabled=!page; $("next").disabled=!data.more;put("page",page+1);
    $("rows").replaceChildren(...rows.map(r=>{
        const b=node("button","","line"+(key===r.id?" selected":""));
        b.title=nameOf(r)+" · "+hint(r)+" · "+r.state;
        b.append(node("span",(r.state==="live"?"● ":"○ ")+nameOf(r),category(r)),
                 node("span",Math.round(r.level)+" dBm"),node("span",range(r)),node("span",clock(r.last)));
        b.firstChild.append(node("small",hint(r),"model"));
        b.onclick=()=>select(r.id);
        return b;
    }));
    if(!rows.length)put("rows",history?"No matching history.":"No matching live signals. Try History.");
}
function hours(levels, now){
    const end=Math.floor(now/60), start=end-1439;
    const bins=Array(24).fill(0);
    for(const {minute} of levels){
        if(minute>=start && minute<=end)bins[Math.floor((minute-start)/60)]++;
    }
    put("minutes",bins.reduce((a,b)=>a+b,0)+" min");
    put("hourStart",clock(start*60).slice(0,5));put("hourEnd","Now");
    $("hours").replaceChildren(...bins.map((count,i)=>{
        const b=node("meter","");
        b.min=0;b.max=60;b.value=count;
        b.title=clock((start+i*60)*60).slice(0,5)+" · "+count+" active minutes";
        b.setAttribute("aria-label",b.title);
        return b;
    }));
}
function render(){
    const d=data, r=d.recent[0], s=d.selected[0];
    const sample=d.sampling;
    put("sampling",sample?.scans?sample.scans+" scans · "+sample.partial+" with omissions · "+
        sample.gaps+" gaps over 35 s"+(sample.gaps?" · longest "+sample.longest_gap_s+" s":""):
        "No observations in the last hour");
    put("phase",d.busy?"Studio recording":d.phase);
    put("alert",d.error || (d.active && r && d.now-r.at>35 ? "Waiting for fresh data. Last scan is stale." : ""));
    put("toggle",d.active?"Stop monitor":"Start monitor");
    $("toggle").classList.toggle("stop",d.active);
    $("toggle").disabled=pending||d.busy||d.phase==="Stopping";
    $("clear").disabled=d.active||d.busy||pending;
    put("updated",r?"Last scan · "+date(r.at)+"  /  "+r.dropped+" reports dropped":"Waiting for a complete scan");
    if(!d.active || (r && d.now-r.at>35))d.live=[];
    const visible=d.live.filter(v=>v.state==="live"), familiar=visible.filter(v=>v.label).length;
    put("hints",visible.filter(v=>v.category&&v.category!=="?").length+" type hints / "+
        visible.filter(v=>v.brand&&!v.category).length+" brand only · "+(d.checked||0)+" verified scans");
    put("seen",r?.seen??"—"); put("total",d.total);
    put("known",d.active&&visible.length===r?.seen?familiar:"—");
    put("unknown",d.active&&visible.length===r?.seen?visible.length-familiar:"—");
    put("networks",d.survey?d.wifi.reduce((n,v)=>n+v.count,0):"—");
    radar(d.live);roster();
    $("inspect").hidden=!!(!s);$("empty").hidden=!!s;
    put("state",s?s.state.toUpperCase():"");
    if(s){
        put("title",nameOf(s));
        const why = s.category==="?"?"Conflicting claims":basis[s.evidence]||(s.brand&&s.brand!=="?"?"Company only":"Insufficient evidence");
        const a=d.analysis?.[0], rx=a?.reception;
        $("kind").replaceChildren(pair(s.evidence==="service"?"Capability":"Possible type",hint(s)),
            pair("Assessment",a?.grade||why),pair("Evidence",a?.evidence||why));
        if(rx?.windows){
            $("kind").append(pair("Reception",rx.description),
                pair("Seconds heard in positive scans",rx.coverage+"% · "+rx.windows+" scans"));
        }
        const m=Math.floor(s.seconds/60);
        $("stats").replaceChildren(pair("First seen",date(s.first)),pair("Last seen",date(s.last)),
            pair("Signal / range",s.level+" dBm · "+range(s)),pair("Visits / scans",s.visits+" / "+s.hits),
            pair("Received time",m+"m "+s.seconds%60+"s"));
        if(editing!==s.id){$("label").value=s.label;$("ref").value=s.reference??"";editing=s.id;}
        const first=d.levels[0]?.minute,last=d.levels.at(-1)?.minute;
        plot("trace",d.levels,"rssi",-110,-20,first,last);
        put("span",first?"dBm · "+date(first*60)+" – "+clock(last*60):"No samples in the last day");
        if(d.stability?.median_step_db!=null)
            $("stats").append(pair("Median minute change",d.stability.median_step_db+
                " dB · "+d.stability.adjacent_minutes+" adjacent pairs"));
        hours(d.levels,d.now);
        $("pattern").replaceChildren();
        if(a)$("pattern").append(node("h3",a.title),node("small","LAST 7 DAYS"),
             node("p",a.reason),node("p",a.times),node("p",a.pattern));
        if(a?.confidence)$("kind").append(pair("Type confidence",a.confidence));
        if(a?.cycle)$("pattern").append(node("p",cycleText(a.cycle,d.now)));
        events("changes",d.changes);
    }
    const now=Math.floor(d.now/60);
    plot("trend",d.counts,"peak",0,Math.max(4,...d.counts.map(v=>v.peak)),now-60,now);
    events("events",d.events);
    put("survey",d.survey?date(d.survey):"Awaiting survey");
    $("wifi").replaceChildren(...d.wifi.map(v=>pair("Channel "+v.channel,v.count+" results · "+v.peak+" dBm")));
}
async function api(url, body){
    const res=await fetch(url,{...(body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{}),
        signal:AbortSignal.timeout(6000)});
    const value=await res.json();
    if(!res.ok)throw Error(value.error||"Request failed");
    return value;
}
async function refresh(){
    clearTimeout(timer);
    const n=++revision;
    try{
        const q=$("filter").value==="history"?$("search").value.trim():"";
        const result=await api("/presence?"+new URLSearchParams({id:key,page,q}));
        if(n!==revision)return;
        data=result;render();
    }catch(e){
        if(n!==revision)return;
        put("phase","Disconnected");put("alert","Last values frozen · "+e.message);
        $("toggle").disabled=$("clear").disabled=true;
    }finally{if(n===revision)timer=setTimeout(refresh,2500);}
}
async function act(body){
    if(pending)return;
    pending=true; clearTimeout(timer);revision++;$("toggle").disabled=true;
    try{
        await api("/presence",body);
        if(body.action==="edit")put("saved","Saved locally.");
        if(body.action==="clear"){key=editing="";page=0;reports();}
    }catch(e){window.alert(e.message);}
    finally{pending=false;refresh();}
}
$("edit").onsubmit=e=>{
    e.preventDefault();
    if(editing===key)act({action:"edit",id:key,label:$("label").value,reference:$("ref").value===""?null:Number($("ref").value)});
};
$("toggle").onclick=()=>act({action:data.active?"stop":"start",token:data.token});
$("clear").onclick=()=>{if(confirm("Permanently clear radar history, calibration and labels on this computer?"))act({action:"clear"});};
$("filter").onchange=$("search").oninput=()=>{page=0;refresh();};
$("prev").onclick=()=>{page--;refresh();};
$("next").onclick=()=>{page++;refresh();};
refresh();

const names={alerts:"Strong BLE increase · 3 or 6 scans at -65 dBm or higher",daily:"Daily · 08:00",weekly:"Monday · 08:05"};
let reportsTimer,reportRevision=0;
async function reports(change){
    clearTimeout(reportsTimer);
    const revision=++reportRevision;
    try{
        if(change)await api("/reports",change);
        const r=await api("/reports");
        if(revision!==reportRevision)return;
        insights(r);
        $("details").checked=r.details;
        $("details").onchange=()=>reports({kind:"details",enabled:$("details").checked});
        put("bark",r.configured?"BARK CONFIGURED":"LOCAL ONLY");
        put("reportError",r.error?"Report worker error":r.notices.some(n=>n.failures)?"Bark delivery failed. Automatic retry pending.":"");
        for(const [id,s] of [["dailyStats",r.today],["weeklyStats",r.week]]){
            const [title,body]=r.previews[id==="dailyStats"?0:1];
            $(id).replaceChildren(node("b",title),node("p",body,"preview"),
                pair("Type / function hints",(s.coverage?.typed??0)+" / "+(s.coverage?.capability??0)),
                pair("Broadcast family only",s.coverage?.protocol??0),
                pair("Company only / conflict",(s.coverage?.brand_only??0)+" / "+(s.coverage?.conflict??0)),
                pair("Minutes observed / scans",s.minutes+" / "+s.scans),
                pair("Distinct tags / familiar",s.tags+" / "+s.known),
                pair("Quiet tag changes",s.suppressed??0),
                pair("First seen / peak count",s.new+" / "+s.peak),
                pair("Lost / returned",s.lost+" / "+s.returns),
                pair("Peak Wi-Fi results",s.wifi??"—"),pair("Dropped reports",s.dropped));
        }
        $("rules").replaceChildren(...r.notices.map(n=>{
            const label=node("label",""), box=node("input","");
            box.type="checkbox";box.checked=!!n.enabled&&r.configured;box.disabled=!r.configured;
            box.onchange=()=>{
                for(const b of $("rules").querySelectorAll("input"))b.disabled=true;
                reports({kind:n.kind,enabled:box.checked});
            };
            const status=n.failures?"Retry "+clock(n.retry):n.sent?"Sent "+date(n.sent):"";
            label.append(box,node("span",names[n.kind]),node("small",status));
            return label;
        }));
    }catch(e){
        put("reportError","Could not sync notification settings. "+e.message);
    }finally{if(revision===reportRevision)reportsTimer=setTimeout(reports,30000);}
}
reports();

function cycleText(c,now){
    const timing=c.expected>now?"Next estimate "+date(c.expected):"Estimate elapsed · "+date(c.expected);
    return c.count+" starts · "+(c.seconds/60).toFixed(1)+" min apart · spread "+c.spread+" s. "+timing;
}
function insights(r){
    const room=r.today.room||{}, ref=room.baseline, rows=room.hours||[];
    const quality=room.quality;
    put("roomQuality",quality?.observed?quality.usable+" of "+quality.observed+
        " observed minutes usable · "+quality.incomplete+" with omissions · "+
        quality.sparse+" sparse · "+quality.unknown+" unverified":"Waiting for a complete minute");
    put("asOf",room.at?"Through "+date(room.at):"Awaiting observations");
    const max=Math.max(1,...rows.map(h=>h.heard));
    $("mix").replaceChildren(...rows.map(h=>{
        const line=node("div","","mixRow"), bar=node("span","","mixBar");
        for(const value of [h.strong,h.heard-h.weak-h.strong,h.weak]){
            const part=node("i","");
            part.style.flexGrow=Math.max(0,value);
            bar.append(part);
        }
        bar.style.width=(100*h.heard/max)+"%";
        const track=node("div","");
        track.append(bar);
        line.append(node("small",String(h.hour).padStart(2,"0")+":00"),track,node("b",h.heard.toFixed(1)));
        line.title=h.scans+" scans · strong "+h.strong+" · weak "+h.weak;
        return line;
    }));
    const base=$("baseline");
    base.replaceChildren(node("b",room.recent==null?"Waiting for two usable minutes":
        !ref?.minutes?"Learning baseline":room.elevated?"Sustained rise":"Within usual range",room.elevated?"new":"known"));
    if(ref?.minutes)base.append(pair(ref.days?ref.days+" prior days · same hour":"Previous 30 min",ref.minutes+" min sampled"),
        pair("Typical / upper reference",ref.usual+" / "+ref.limit));
    if(room.recent!=null)base.append(pair("Lower of last two averages",room.recent));
    base.append(pair("Sustained rises today",room.rises??0));
    if(room.latest)base.append(pair("Latest rise",clock(room.latest)));
    put("context",r.context||"");
    const cycles=$("cycles");
    cycles.replaceChildren();
    for(const c of r.cycles||[]){
        const b=node("button","#"+c.number+" · "+cycleText(c,Date.now()/1000));
        b.onclick=async()=>{
            const result=await api("/presence?q="+c.number);
            const row=result.history.find(s=>s.num===c.number);
            if(row)select(row.id);
            else put("context","Signal no longer in retained history.");
        };
        cycles.append(b);
    }
    if(!cycles.childNodes.length)put("cycles","No regular sequence yet.");
    $("support").replaceChildren(pair("Supported types today",r.today.coverage?.supported??0),
        pair("Conflicting evidence",r.today.coverage?.conflict??0));
}
