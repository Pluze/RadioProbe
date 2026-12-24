"use strict";
const $ = id => document.getElementById(id);
const checks = [...document.querySelectorAll("input[type=checkbox]")];
const text = (id, s) => { $(id).textContent = s; };
const seconds = ms => (ms/1000).toFixed(1)+" s";
const options = (id, pairs) => {
    const el=$(id), old=el.value;
    el.replaceChildren(...pairs.map(([v,label])=>new Option(label,v)));
    if (pairs.some(([v])=>v===old)) el.value=old;
};
const palette=["#132435","#1a3d59","#215678","#197693","#14999c","#49cba7","#a7da86","#f3cf60","#ff984d","#ff644d"];
const color = v => palette[Math.max(0,Math.min(9,Math.floor((v+100)/8)))];
const mhz = i=>2405+5*i;
options("channel",Array.from({length:16},(_,i)=>[String(i),mhz(i)+" MHz"]));
$("channel").value="15";
let data=[], run="", offset=0, running=false, follow=true, playing=false, time=0, activeClip=null;
let current="", pending=false, analyzing=0;
let files="", lastTick=0, sound=null, mark=null, filterRF=[], generation=0, lastTone=-1;
const end=()=>data.at(-1)?.ms||0;
function choose(id){
    analyzing++; generation++; run=id; offset=0; data=[]; time=0; follow=true; playing=false;
    activeClip=null; mark=null; lastTone=-1; $("download").disabled=true;
    text("outcome","Loading"); $("stop").disabled=true; text("notice",""); $("save").disabled=true; text("analysis","Compare two sets of 32 sweeps"); $("files").value=id;
    $("tag").dataset.list="";options("tag",[["","Select own tag"]]); render();
}
async function request(path,body){
    const response=await fetch(path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});
    const v=await response.json();
    if(!response.ok) throw Error(v.error||"Request failed");
    return v;
}
function report(e){text("notice",e.message);}
async function poll(){
    let delay=450;
    const token=generation;
    try{
        const r=await request("/state?run="+run+"&offset="+offset);
        if(token!==generation)return;
        if($("status").textContent==="Read failed")text("notice","");
        current=r.current;
        running=r.status==="running";
        text("status",r.monitoring?"Radar active":r.radio?"Playground active":running?"● Recording":r.status==="idle"?"Local · Ready":r.status);
        text("phase",r.phase);
        $("stop").disabled=!running || run!==current; $("start").disabled=pending||running||r.monitoring||!!r.radio;
        const key=r.files.join();
        if(files!==key){
            files=key;
            options("files",r.files.map(f=>[f,f.slice(0,4)+"-"+f.slice(4,6)+"-"+f.slice(6,8)+"  "+f.slice(9,11)+":"+f.slice(11,13)+":"+f.slice(13,15)+" UTC"]));
            if(run) $("files").value=run;
        }
        if(!run && r.files.length){choose(r.files[0]);delay=0;return;}
        offset=r.offset;
        if(r.rows.length){
            data.push(...r.rows);
            if(follow)time=end();
        }
        if(r.more){
            text("outcome","Loading");
            $("save").disabled=true;
            delay=0;
        }else if(run){
            const active=running && run===current;
            const outcome=data.at(-1)?.kind==="end"?data.at(-1).status:"partial";
            $("save").disabled=!data.length||active;
            text("outcome",active?"Live":"Recording: "+outcome);
            if(r.rows.length||!active && $("play").textContent==="Pause"&&!playing)render();
        }
        if(!running)delay=r.more?0:1800;
    }catch(e){
        if(token!==generation)return;
        report(e);text("status","Read failed");$("save").disabled=true;
        $("stop").disabled=true;delay=2400;
    }
    finally{setTimeout(poll,delay);}
}
$("preset").onchange=()=>{
    const i=$("preset").selectedIndex;
    if(i===5)return;
    checks.forEach((c,k)=>c.checked=i===0?k<5:k===[0,0,1,2,5][i]);
    $("cycles").value=[3,30,10,12,30][i]; $("rest").value=i===4?3:0;
};
checks.forEach(c=>c.onchange=()=>{$("preset").selectedIndex=5;});
$("start").onclick=async()=>{
    try{
        pending=true; text("notice",""); $("start").disabled=true;
        const res=await request("/start",{modes:checks.filter(x=>x.checked).map(x=>x.value),cycles:+$("cycles").value,pause:+$("rest").value,threshold:+$("threshold").value});
        choose(res.run); current=res.run;running=true;
    }catch(e){report(e);$("start").disabled=false;}
    finally{pending=false;}
};
$("stop").onclick=async()=>{try{await request("/stop",{run});text("notice","Finishing current radio job...");}catch(e){report(e);}};
$("files").onchange=()=>choose($("files").value);
$("live").onclick=()=>{
    const latest=$("files").options[0]?.value;
    if(latest && latest!==run)choose(latest);
    activeClip=null;$("download").disabled=true;follow=true; time=end(); playing=false; render();
};
function seek(ms){activeClip=null;$("download").disabled=true;time=Math.max(0,Math.min(ms,end()));follow=false;playing=false;render();}
$("seek").oninput=()=>seek(+$("seek").value);
$("play").onclick=()=>{
    if(follow&&running&&run===current){seek(time);return;}
    if(activeClip&&time>=activeClip.rows.at(-1).ms){activeClip=null;$("download").disabled=true;}
    if(time>=end())time=0;
    follow=false; playing=!playing; lastTick=performance.now(); render();
};
setInterval(()=>{
    if(!playing)return;
    const now=performance.now(); time=Math.min(activeClip?.rows.at(-1).ms??end(),time+(now-lastTick)*+$("speed").value);lastTick=now;
    if(time>=end())playing=false;
    render();
},100);
function download(rows,suffix){
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob(rows.map(r=>JSON.stringify(r)+"\n"),{type:"application/x-ndjson"}));
    a.download=run+"-"+suffix+".jsonl"; a.click(); setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
$("save").onclick=()=>download(data,"survey");
$("download").onclick=()=>{if(activeClip)download([data[0],activeClip],"clip-"+activeClip.start);};
$("sound").onclick=async()=>{
    if(sound){await sound.close();sound=null;text("sound","Sound off");return;}
    sound=new AudioContext(); await sound.resume(); text("sound","Sound on");
};
function sonify(r){
    if(!sound||!r||r.ms===lastTone||time-r.ms>500||!(playing||follow&&running&&run===current))return;
    lastTone=r.ms;
    const peak=Math.max(...r.power_dbm), index=r.power_dbm.indexOf(peak);
    if(peak< -85)return;
    const osc=sound.createOscillator(), gain=sound.createGain(), t=sound.currentTime;
    osc.frequency.value=220*2**(index/12);
    gain.gain.setValueAtTime(0,t);gain.gain.linearRampToValueAtTime(Math.min(.045,(peak+85)*.0008),t+.01);
    gain.gain.exponentialRampToValueAtTime(.00001,t+.115);
    osc.connect(gain).connect(sound.destination);osc.start(t);osc.stop(t+.12);
}
function plot(id){
    const el=$(id), w=el.clientWidth, h=+el.getAttribute("height"), ctx=el.getContext("2d");
    el.width=w;
    ctx.clearRect(0,0,w,h);ctx.font="11px monospace";ctx.fillStyle="#99b3ce";
    return {ctx,w,h};
}
function trace(id,values,min,max){
    const {ctx,w,h}=plot(id);
    ctx.strokeStyle="#284050";
    for(let j=0;j<3;j++){
        let y=12+j*(h-24)/2;
        ctx.beginPath();ctx.moveTo(34,y);ctx.lineTo(w,y);ctx.stroke();
        ctx.fillText(String(max-(max-min)*j/2),2,y+3);
    }
    if(!values.length){ctx.fillText("No samples",48,32);return;}
    ctx.strokeStyle="#59e0bf";ctx.lineWidth=1.7;ctx.beginPath();
    let gap=true;
    values.forEach((v,i)=>{
        if(v==null){gap=true;return;}
        const x=36+(w-42)*i/Math.max(1,values.length-1), y=12+(max-v)*(h-24)/(max-min);
        if(gap)ctx.moveTo(x,y);else ctx.lineTo(x,y);
        ctx.fillRect(x-1,y-1,3,3);gap=false;
    });ctx.stroke();
}
function table(id,rows){
    $(id).replaceChildren(...rows.map(cells=>{
        const tr=document.createElement("tr");
        cells.forEach(v=>{tr.insertCell().textContent=v??"-";});return tr;
    }));
}
function waterfall(rows,from){
    const {ctx,w,h}=plot("water"), sw=(w-48)/16, dur=Math.max(100,time-from), ch=+$("channel").value;
    for(let i=0;i<16;i++)if(w>600||i%2===0)ctx.fillText(mhz(i),45+i*sw,14);
    for(let i=0;i<5;i++)ctx.fillText(((from+i*dur/4)/1000).toFixed(1),2,30+(h-42)*i/4);
    for(const r of rows){
        const y=22+(r.ms-from)*(h-28)/dur;
        r.power_dbm.forEach((p,i)=>{
            ctx.fillStyle=color(p);
            ctx.fillRect(43+i*sw,y,Math.max(1,sw-1),Math.max(1,90*(h-28)/dur));
        });
    }
    ctx.strokeStyle="#ffbf62";ctx.strokeRect(43+ch*sw,21,sw-1,h-24);
    const line=[];
    rows.forEach((r,i)=>{if(i&&r.ms-rows[i-1].ms>500)line.push(null);line.push(r.power_dbm[ch]);});
    trace("line",line,-110,0);
}
function column(e){return Math.min(15,Math.max(0,Math.floor(16*(e.offsetX-43)/($("water").clientWidth-48))));}
$("water").onclick=e=>{$("channel").value=column(e);$("channel").onchange();};
$("water").onmousemove=e=>{
    const i=column(e),v=filterRF.at(-1)?.power_dbm[i];
    text("hover",mhz(i)+" MHz · Latest "+(v??"-")+" dBm");
};
$("channel").onchange=()=>{analyzing++;mark=null;text("analysis","Channel "+mhz(+$("channel").value)+" MHz");render();};
$("period").onclick=async()=>{
    const ch=+$("channel").value;
    try{
        const token=++analyzing, r=await request("/period",{points:filterRF.slice(-4096).map(x=>[x.ms,x.power_dbm[ch]])});
        if(token===analyzing && ch===+$("channel").value)text("analysis",r.reason||(r.score<.15?"Weak evidence":"Candidate")+" · "+r.seconds+" s · power "+r.score+" · "+r.count+" sweeps");
    }catch(e){report(e);}
};
function segment(){return filterRF.slice(-32).map(r=>r.power_dbm[+$("channel").value]);}
$("mark").onclick=()=>{
    analyzing++; mark=segment();if(mark.length<32){mark=null;text("analysis","Need 32 sweeps");return;}
    text("analysis","A saved · Seek to B and compare");
};
$("compare").onclick=()=>{
    analyzing++; const b=segment();if(!mark||b.length<32){text("analysis","Mark A first · need 32 sweeps each");return;}
    const center=a=>a.map(x=>x-a.reduce((u,v)=>u+v,0)/a.length);
    const dot=(x,y)=>x.reduce((s,v,i)=>s+v*y[i],0), x=center(mark),y=center(b);
    const scale=Math.sqrt(dot(x,x)*dot(y,y));
    const rmse=Math.sqrt(b.reduce((s,v,i)=>s+(v-mark[i])**2,0)/32);
    text("analysis","Correlation "+(scale?(dot(x,y)/scale).toFixed(2):"flat")+" · RMS difference "+rmse.toFixed(1)+" dB");
};
function patterns(rf,summary){
    const last=rf.slice(-32);
    const rows=Array.from({length:16},(_,i)=>{
        let hits=0,maxRun=0,length=0,peak=-128,prev=-1000;
        for(const r of last){
            const p=r.power_dbm[i];
            if(r.ms-prev>500)length=0;
            if(p>=-75){hits++;length++;}else length=0;
            prev=r.ms;maxRun=Math.max(length,maxRun);peak=Math.max(peak,p);
        }
        return [mhz(i),peak,hits,maxRun,hits>=last.length/2?"Frequent":hits?"Burst":"Low"];
    });
    table("interference",last.length?rows.sort((a,b)=>b[2]-a[2]||b[1]-a[1]):[]);
    text("learn",summary?"Baseline · "+summary.learned+" prior windows · changed channels "+(summary.changed_channels.join(", ")||"none"):"Awaiting complete sweep set");
}
function finder(scans){
    const recent=scans.at(-1), tags=new Set(scans.slice(-10).flatMap(s=>s.rows.map(r=>r.tag)));
    if($("tag").value)tags.add($("tag").value);
    const signature=[...tags].join();
    if($("tag").dataset.list!==signature){
        options("tag",[["","Select own tag"],...[...tags].map(t=>[t,t])]);
        $("tag").dataset.list=signature;
    }
    const target=$("tag").value, sample=recent?.rows.find(r=>r.tag===target);
    table("devices",(recent?.rows||[]).map(r=>[r.tag,r.reports,r.gap_ms,r.jitter_ms]));
    text("finder",!recent?"No BLE window":!target?recent.rows.length+" tags · "+recent.dropped+" omitted":
        (sample?.level!=null?sample.level+" dBm · "+sample.direction:"Missing in latest bins")+" · "+seconds(time-recent.ms)+" ago");
    const bins=scans.slice(-6).flatMap(s=>[...(s.rows.find(r=>r.tag===target)?.peaks_dbm||Array(8).fill(null)),null]);
    trace("ble",target?bins:[],-110,0);
}
function channelState(rows){
    const ch=+$("csiCh").value, windows=rows.filter(r=>r.channel===ch).slice(-64);
    const {ctx,w,h}=plot("csi"),step=(w-34)/Math.max(windows.length,1);
    const scale=Math.max(1,...windows.flatMap(r=>r.rms));
    for(let j=0;j<8;j++){
        ctx.fillStyle="#9ab1c5";ctx.fillText("G"+(j+1),5,14+j*h/8);
        windows.forEach((r,i)=>{
            if(r.rms[j]==null)return;
            ctx.fillStyle=palette[Math.min(9,Math.floor(10*r.rms[j]/scale))];
            ctx.fillRect(32+i*step,j*h/8,Math.max(1,step-2),h/8-2);
        });
    }
    const v=windows.at(-1);
    text("motion",v?"Ch "+ch+" · "+v.frames+" frames · "+v.state+(v.change!=null?" · variation "+v.change+"%":"")+(v.limit!=null?" / gate "+v.limit+"%":""):"Awaiting CSI");
}
function counters(wifi,wpan){
    const total=(set,k)=>set?.rows.reduce((s,r)=>s+r[k],0)||0;
    text("wifi",wifi?"Wi-Fi · "+total(wifi,"mgmt")+" management / "+total(wifi,"ctrl")+" control / "+total(wifi,"data")+" data":"No Wi-Fi survey");
    const {ctx,w,h}=plot("packets");
    const bins=Array.from({length:11},(_,i)=>wifi?.rows.filter(r=>r.channel===i+1).reduce((s,r)=>s+r.frames,0)||0);
    const step=w/11;
    bins.forEach((n,i)=>{
        const size=n*(h-45)/Math.max(...bins,1);
        ctx.fillStyle="#2dbea9";ctx.fillRect(i*step+4,h-25-size,step-8,size);
        ctx.fillStyle="#acc6d7";ctx.fillText(i+1,i*step+step*.35,h-8);
        if(n)ctx.fillText(n,i*step+step*.3,h-30-size);
    });
    text("wpan",wpan?"802.15.4 · "+total(wpan,"frames")+" frames / 16 channels":"No 802.15.4 survey");
}
function timeline(){
    const events=[];
    for(const r of data){
        let label;
        if(r.kind==="clip")label=mhz(r.channel-11)+" MHz · "+r.peak+" dBm · "+r.pre+"/"+(r.post??10)+" pre/post";
        if(r.kind==="job")label=r.mode+" #"+r.cycle;
        if(r.kind==="ble")label=r.rows.length+" BLE tags";
        if(r.kind==="restart")label="Board restarted";
        if(r.kind==="csi"&&r.state==="change")label="CSI change · Ch "+r.channel;
        if(r.kind==="summary"&&r.changed_channels.length)label="RF shift · Ch "+r.changed_channels.join(", ");
        if(r.kind==="error")label=r.message;
        if(label)events.push({r,label});
    }
    const clips=events.filter(e=>e.r.kind==="clip");
    text("eventsInfo",clips.length+" clips · Select to replay · most recent 200");
    $("events").replaceChildren(...events.slice(-200).reverse().map(({r,label})=>{
        const b=document.createElement("button");
        b.textContent=seconds(r.start??r.ms)+"  "+label;
        if(r.kind==="clip")b.className="hit";
        b.onclick=()=>{
            seek(r.kind==="clip"?r.rows[0].ms:r.ms);
            if(r.kind==="clip"){
                activeClip=r;$("download").disabled=false;
                $("channel").value=String(r.channel-11);$("channel").onchange();
                $("zoom").value="8";
                playing=true;lastTick=performance.now();
            }
        };return b;
    }));
}
function render(){
    const index=data.findIndex(r=>r.ms>time);
    const history=index===-1?data:data.slice(0,index);
    const last=kind=>history.findLast(r=>r.kind===kind);
    const info=last("health");
    const heap=n=>Number.isFinite(n)?(n/1024).toFixed(1)+" KiB":null;
    const fields=[["Firmware",info?.firmware],["Chip",info?.die_c!=null?info.die_c+" °C":null],
        ["Free heap",heap(info?.free_heap_bytes)],["Largest block",heap(info?.largest_block_bytes)],
        ["Minimum free",heap(info?.min_heap_bytes)],["Uptime",info?seconds(info.uptime_ms):null],
        ["Boot ID",info?.boot],["Reset code",info?.reset_reason]];
    $("health").replaceChildren(...fields.map(([key,val])=>{
        const el=document.createElement("span"), title=document.createElement("small");
        title.textContent=key;el.append(title,String(val??"-"));return el;
    }));
    $("seek").max=end(); $("seek").value=time;
    text("position",seconds(time)+" / "+seconds(end()));
    text("play",playing||follow&&running&&run===current?"Pause":"Play");
    const from=Math.max(0,time-(+$("zoom").value*1000||time));
    const rf=history.filter(r=>r.kind==="rf");
    filterRF=rf.filter(r=>r.ms>=from);
    const peak=rf.at(-1)?.power_dbm;
    text("peak",peak?"Last "+Math.max(...peak)+" dBm · "+mhz(peak.indexOf(Math.max(...peak)))+" MHz":"No sweeps");
    waterfall(filterRF,from);sonify(rf.at(-1));
    patterns(filterRF,last("summary"));
    finder(history.filter(r=>r.kind==="ble"));channelState(history.filter(r=>r.kind==="csi"));
    counters(last("wifi.activity"),last("wpan.frames"));
    if($("events").dataset.size!==run+":"+data.length){timeline();$("events").dataset.size=run+":"+data.length;}
    if(last("error"))text("notice",last("error").message);
    else if(last("end"))text("notice",last("end").status==="stopped"?"Recording stopped":"");
    if(activeClip&&time>=activeClip.rows.at(-1).ms&&playing){playing=false;text("play","Play");}
}
for(const id of ["tag","zoom","csiCh"])$(id).onchange=render;
window.addEventListener("resize",render);
render();poll();
