"use strict";
const $=id=>document.getElementById(id);
const put=(id,text)=>{$(id).textContent=text;};
const controls=["mhz","rate","count","bits"];
let integrated=false, sim=false, tx=false, hardware=false, running=false, busy=false, frame, held, signature, start, frames;
const palette=[[8,19,30],[35,84,160],[54,223,200],[255,207,98],[255,255,255]];
function color(db){
    const t=Math.min(3.999,Math.max(0,(db+100)/25)), k=Math.floor(t);
    return palette[k].map((v,i)=>Math.round(v+(palette[k+1][i]-v)*(t-k)));
}
function reset(){
    held=null;put("cursor","");
    for(const id of ["water","fft","wave"]){
        const c=$(id);
        c.getContext("2d").clearRect(0,0,c.width,c.height);
    }
}
function grid(id,labels){
    const c=$(id), g=c.getContext("2d");
    g.clearRect(0,0,c.width,c.height);
    g.fillStyle="#203444";
    for(let j=1;j<10;j++)g.fillRect(j*c.width/10,0,1,c.height);
    // The plot keeps its native sample grid. Size the labels in CSS pixels
    // even when a narrow viewport stretches the canvas nonuniformly.
    const sx=c.width/(c.clientWidth||c.width), sy=c.height/(c.clientHeight||c.height);
    labels.forEach((v,j)=>{
        const y=j*(c.height-1)/(labels.length-1);
        g.fillStyle="#203444";g.fillRect(0,y,c.width,1);
        g.save();
        g.scale(sx,sy);
        g.font="11px monospace";
        g.fillStyle="#b6cfe0";
        g.fillText(v,4,Math.min(c.height/sy-4,y/sy+12));
        g.restore();
    });
}
function trace(id,values,ink,min,max){
    const c=$(id), g=c.getContext("2d");
    g.beginPath();g.strokeStyle=ink;g.lineWidth=1.8;
    values.forEach((v,j)=>g.lineTo(j*c.width/values.length,c.height*(max-v)/(max-min)));
    g.stroke();
}
function showQuality(b){
    const q=b.quality;
    const warnings=[];
    if(q.flat.length)warnings.push(q.flat.join(" and ")+" constant");
    if(q.near_full_scale)warnings.push(q.near_full_scale+" / "+b.count+" near full scale");
    put("qualityState",warnings.join(" · ")||"I and Q vary · no near-limit samples");
    $("qualityState").className=warnings.length?"warn":"";
    const fmt=x=>x==null?"—":x.toFixed(1);
    put("iqLevels","AC RMS "+fmt(q.ac_rms_dbfs)+" dBFS · DC "+fmt(q.dc_dbfs)+
        " dBFS · crest "+fmt(q.crest_db)+" dB");
    put("bandwidth",q.span99_khz==null?"No AC spectrum":"99% power span "+fmt(q.span99_khz)+" kHz");
    put("toneOffset",q.tone ? "Tone offset "+(q.tone.offset_hz/1000).toFixed(3)+
        " kHz · coherence "+q.tone.coherence.toFixed(3) : "No isolated stable tone");
    $("quality").hidden=false;
}
function draw(b,replay){
    const sig=[replay,b.source,b.mhz,b.rate,b.count,b.bits].join("/");
    if(sig!==signature){reset();signature=sig;}
    clearPrefix();
    frame=b;
    resetLTE();
    $("centerTone").disabled=!b.quality?.tone;
    frame.replayed=replay;
    if($("enableDSP").checked&&$("origin").value==="burst")clearDSP("New burst · select Analyze once");
    const meta=b.ring;
    if(meta){
        const estimated=meta.ring_us*b.rate;
        put("ringInfo",(meta.frozen?"Manual":"Timed")+" freeze · "+(meta.ring_us/1000).toFixed(1)+" ms armed · "+
            meta.probes+" pointer checks · "+meta.stalls+" unchanged · "+b.count.toLocaleString()+" samples retained ("+
            (100*b.count/estimated).toFixed(4)+"% of nominal samples)");
    }else if(b.banks)put("ringInfo","Continuous window · verified bank boundary at pair "+b.banks.handoff);
    else if(b.frame)put("ringInfo",b.count/1600+" ms · 10:1 narrowband · "+b.frame.visits+
        " verified windows · "+(b.bits===14?"exact sums":"8-bit quantized"));
    else put("ringInfo","");
    const link=b.link||{};
    $("cloud").hidden=!link.points;
    if(link.points){
        const ctx=$("cloud").getContext("2d");
        ctx.clearRect(0,0,180,180);
        ctx.fillStyle="#294052";ctx.fillRect(90,0,1,180);ctx.fillRect(0,90,180,1);
        ctx.fillStyle="#63ebcd";
        for(const [i,q] of link.points)ctx.fillRect(89+i*64,89-q*64,2,2);
    }
    put("decoded",link.message??(link.wave?"Analog waveform":"No decoded data"));
    put("errors",link.wave?((link.total?link.errors+" / "+link.total+" bit errors · ":"")+link.clipped+" clipped samples"):"");
    put("mode",(replay?"REPLAY / ":"")+(b.source==="Synthetic"?"SYNTHETIC DEMO":b.source+" · USB IQ"));
    $("mode").className=b.source==="Synthetic"?"demo":"";
    showQuality(b);
    put("clock",b.timestamp);put("peak",b.peak?.toFixed(5)??"—");
    put("level",b.level.toFixed(1));put("floor",b.floor.toFixed(1));
    put("duration",(b.count/b.rate).toFixed(2));
    put("spacing",(1000*b.rate/b.count).toFixed(2)+" kHz / bin · "+b.bits+" bit · "+b.count+" IQ");
    put("left",b.mhz-b.rate/2+" MHz");put("mid",b.mhz+" MHz");put("right",b.mhz+b.rate/2+" MHz");
    grid("fft",["0","−20","−40","−60","−80","−100"]);
    held=b.bins.map((x,i)=>Math.max(x,held?.[i]??-140));
    if($("hold").checked)trace("fft",held,"#ffbd73", -100,0);
    trace("fft",b.bins,"#63ebcd",-100,0);
    const c=$("water"), g=c.getContext("2d");
    g.drawImage(c,0,0,c.width,c.height-2,0,2,c.width,c.height-2);
    const row=g.createImageData(c.width,1);
    for(let x=0;x<c.width;x++){
        const rgb=color(b.bins[Math.floor(x*b.bins.length/c.width)]);
        row.data.set([...rgb,255],4*x);
    }
    g.putImageData(row,0,0);g.putImageData(row,0,1);
    grid("wave",["+1","0","−1"]);
    trace("wave",b.i,"#63ebcd",-1,1);trace("wave",b.q,"#ffbd73",-1,1);
    $("csv").disabled=$("save").disabled=false;
}
async function post(path,body){
    const res=await fetch(path,{method:"POST",body,signal:AbortSignal.timeout(20000)});
    const data=await res.json();
    if(!res.ok)throw Error(data.error||"Request failed");
    return data;
}
function status(text,error=false){
    put("state",text);$("state").className=error?"error":"";
}
function frameControls(){
    const fixed=["16000","32000","28672"];
    for(const option of $("count").options)if(fixed.includes(option.value))option.disabled=sim;
    if(sim&&fixed.includes($("count").value))$("count").value="4096";
    const preset=integrated&&!sim&&fixed.includes($("count").value);
    if(preset){
        $("rate").value="16";
        $("bits").value=$("count").value==="32000"?"8":"10";
    }
    $("rate").disabled=$("bits").disabled=busy||preset;
}
function lock(value){
    busy=value;
    $("hunt").disabled=$("inspectCP").disabled=$("inspectSlow").disabled=value;
    $("analyze").disabled=$("sweep").disabled=$("enableDSP").disabled=value;
    for(const id of ["stream","streamDuration","armRing","durationMs","receive","generate","air","check","format","snr","offset","text"])$(id).disabled=value;
    for(const id of [...controls,"open","single"])$(id).disabled=value;
    frameControls();
    $("run").disabled=value&&!running;
    put("run",running?"Stop":"Start");
}
async function capture(loop){
    if(busy)return;
    running=loop;lock(true);
    start=performance.now();frames=0;put("fps","—");
    const cfg=Object.fromEntries(controls.map(k=>[k,Number($(k).value)]));
    const radio=hardware&&!sim;
    if(integrated&&!sim&&[16000,32000].includes(cfg.count))Object.assign(cfg,{decimate:10,rate:16});
    if(sim)Object.assign(cfg,{wave:$("format").value,snr:Number($("snr").value),offset:Number($("offset").value),text:$("text").value});
    status(radio?"Connecting to receiver…":"Generating test IQ…");
    try{
        do{
            const b=await post("/capture",JSON.stringify(cfg));
            draw(b,false);
            frames++;
            if(frames>1)put("fps",(frames*1000/(performance.now()-start)).toFixed(1));
            status((radio?"USB · CRC verified":"Synthetic · no radio")+" · "+frames+" bursts");
            if(running)await new Promise(resolve=>setTimeout(resolve,radio?40:100));
        }while(running);
        if(radio)await post("/release","{}");
        status("Stopped · "+frames+" bursts"+(radio?" · USB released":" · synthetic"));
    }catch(e){status(e.message,true);}
    finally{running=false;lock(false);}
}
$("controls").onsubmit=e=>{
    e.preventDefault();
    if(running){running=false;lock(true);status("Finishing burst…");}
    else capture(true);
};
$("single").onclick=()=>{if($("controls").reportValidity())capture(false);};
$("reset").onclick=reset;
$("save").onclick=()=>{
    const bytes=Uint8Array.from(atob(frame.archive),c=>c.charCodeAt(0));
    const url=URL.createObjectURL(new Blob([bytes],{type:"application/octet-stream"}));
    const a=document.createElement("a");a.href=url;
    a.download=frame.source+"-"+frame.mhz+"MHz-"+frame.timestamp.replaceAll(":","-")+".sigmf";
    a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
$("open").onclick=()=>$("file").click();
$("file").onchange=async()=>{
    const file=$("file").files[0];$("file").value="";
    if(!file||busy)return;
    lock(true);
    try{
        if(file.size>270336)throw Error("Recording too large");
        const b=await post("/replay",file);
        controls.forEach(k=>{$(k).value=b[k];});
        reset();draw(b,true);put("fps","—");status("Replay · one recorded burst");
    }catch(e){status(e.message,true);}
    finally{lock(false);}
};
lock(true);
fetch("/mode").then(r=>r.json()).then(mode=>{
    hardware=mode.hardware;integrated=mode.integrated; $("shotCapture").disabled=!integrated;
    for(const id of ["nav","air","check","ringPanel"])$(id).hidden=!integrated;
    if(integrated){
        $("mhz").min=1960;$("mhz").max=2670;$("mhz").step=1;
        $("count").add(new Option("10 ms · 1.6 MS/s · 14-bit sums","16000"));
        $("count").add(new Option("20 ms · 1.6 MS/s · 8-bit compact","32000"));
        $("count").add(new Option("28672 · dual · 16 MS/s · 10 bit","28672"));
    }
    else if(hardware){$("mhz").min=1960;$("mhz").max=2670;}
    $("count").addEventListener("change",frameControls);
    put("mode",hardware?"USB · IQ RECEIVER":"SYNTHETIC DEMO");
    lock(false);
    if(!hardware)capture(false);
}).catch(e=>status(e.message,true));
function workspace(id){
    if(busy||tx)return;
    disableDSP();
    sim=id==="generate";
    frameControls();
    for(const k of ["generate","receive","air"])$(k).classList.toggle("chosen",k===id);
    $("instrument").hidden=id==="air";
    $("transmit").hidden=id!=="air";
    $("synth").hidden=!sim;
    $("ringPanel").hidden=!integrated||sim;
    put("ringInfo","");
    $("armed").checked=false;$("send").disabled=true;
    put("mode",sim?"SIMULATION":id==="air"?"BLE · MANUAL":hardware?"USB · IQ RECEIVER":"SYNTHETIC DEMO");
    $("mode").className=sim||id==="air"||!hardware?"demo":"";
    $("quality").hidden=true;
    resetLTE();$("centerTone").disabled=true;reset();frame=null;$("csv").disabled=$("save").disabled=true;
    for(const k of ["peak","level","floor","duration","fps","clock","spacing","mid","left","right","decoded","errors"])put(k,"—");
    $("cloud").hidden=true;
    status("Ready");
    if(sim)capture(false);
}
for(const id of ["generate","receive","air"])$(id).onclick=()=>workspace(id);
$("format").onchange=()=>{
    $("message").hidden=["Tone","Chirp","AM","FM"].includes($("format").value);
    if($("message").hidden&&!$("text").value)$("text").value="Test";
    reset();
};
$("check").onclick=async()=>{
    lock(true);
    put("board","Checking board…");
    try{
        const b=await post("/board","{}");
        const heap=(n,label)=>Number.isFinite(n)?(n/1024).toFixed(1)+" KiB "+label:null;
        put("board",["Last check · Firmware "+b.firmware,b.capabilities.length+" capabilities",
            heap(b.free_heap_bytes,"free"),heap(b.largest_block_bytes,"largest block"),
            heap(b.min_heap_bytes,"minimum free"),Number.isFinite(b.die_c)?b.die_c+" °C":null,
            "Boot "+b.boot].filter(Boolean).join(" · "));
    }catch(e){put("board","Check failed · "+e.message);}
    finally{lock(false);}
};
$("armed").onchange=()=>{$("send").disabled=!$("armed").checked;};
$("send").onclick=async()=>{
    if(!$("armed").checked||busy||tx)return;
    tx=true;lock(true);
    $("send").disabled=$("armed").disabled=true;
    $("abort").disabled=false;
    put("sent","Requesting bounded BLE advertisement…");
    try{
        const r=await post("/burst",JSON.stringify({demo:"RadioProbe"}));
        put("sent","Board confirmed "+r.status+" · advertising stopped");
    }catch(e){put("sent",e.message+" · verify board status");}
    finally{
        tx=false;lock(false);
        $("armed").checked=$("armed").disabled=false;
        $("abort").disabled=true;
    }
};
$("abort").onclick=async()=>{
    try{
        const r=await post("/burst-stop","{}");
        if(tx)put("sent",r.requested?"Stopping…":"Waiting for board…");
    }catch(e){put("sent",e.message);}
};
function inspect(e){
    if(!frame)return;
    const rect=e.target.getBoundingClientRect();
    const bins=frame.bins,step=Math.ceil(frame.count/1024);
    const index=Math.max(0,Math.min(bins.length-1,Math.floor((e.clientX-rect.left)*bins.length/rect.width)));
    const lower=frame.mhz-frame.rate/2+index*step*frame.rate/frame.count;
    const upper=Math.min(frame.mhz+frame.rate/2,lower+step*frame.rate/frame.count);
    put("cursor",lower.toFixed(4)+" to "+upper.toFixed(4)+" MHz · max "+bins[index].toFixed(1)+" dBFS");
}
$("fft").onpointermove=inspect;
$("fft").onpointerdown=inspect;
$("csv").onclick=()=>{
    if(!frame)return;
    const n=Math.ceil(frame.count/1024);
    const lines=["source,host_utc,first_bin_hz,past_last_bin_hz,max_dbfs"];
    const edge=i=>Math.round((frame.mhz-frame.rate/2+frame.rate*Math.min(i*n,frame.count)/frame.count)*1e6);
    frame.bins.forEach((v,i)=>lines.push([frame.source,frame.timestamp,edge(i),edge(i+1),v].join(",")));
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/csv"}));
    a.download=frame.source+"-spectrum.csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
$("armRing").onclick=async()=>{
    if(busy||!integrated||sim||!$("controls").reportValidity())return;
    const cfg=Object.fromEntries(controls.map(k=>[k,Number($(k).value)]));
    if(cfg.count>8192){status("Choose up to 8192 samples for rolling IQ.",true);return;}
    cfg.duration_ms=Number($("durationMs").value);
    lock(true);reset();put("fps","—");
    $("freeze").disabled=false;
    $("save").disabled=$("csv").disabled=true;
    put("ringInfo","Requesting rolling capture…");
    status("Waiting for freeze or timeout");
    try{
        const b=await post("/capture",JSON.stringify(cfg));
        if(!b.ring)throw Error("Missing ring telemetry. Verify host and board versions.");
        draw(b,false);
        status("Frozen IQ · CRC verified · USB released");
    }catch(e){status(e.message,true);put("ringInfo","Capture unavailable");}
    finally{$("freeze").disabled=true;lock(false);}
};
$("freeze").onclick=async()=>{
    $("freeze").disabled=true;
    try{
        const r=await post("/freeze","{}");
        if(busy)status(r.requested?"Freeze requested…":"Buffer not active. Retry.");
        if(!r.requested&&busy)$("freeze").disabled=false;
    }catch(e){status(e.message,true);if(busy)$("freeze").disabled=false;}
};
let streamData;
$("stream").onclick=async()=>{
    if(busy||!integrated||sim||!$("mhz").reportValidity())return;
    lock(true);
    streamData=null;clearSlow();
    $("exportStream").disabled=true;
    $("timed").hidden=true;
    put("streamInfo","Recording…");
    status("Recording timed I/Q sums · raw spectrum paused");
    try{
        const cfg={mhz:Number($("mhz").value),duration_ms:Number($("streamDuration").value)};
        const s=await post("/stream",JSON.stringify(cfg));
        streamData=s;clearSlow();
        put("streamInfo",s.mhz+" MHz · "+s.count.toLocaleString()+" readings · "+s.rate+" S/s · gaps "+
            s.minimum+"–"+s.maximum+" μs · "+s.irregular+" outside ±10% · longest regular run "+s.longest_regular+
            " intervals · "+s.saturated+" at least 410 μs (integration limit). First 100 ms below.");
        $("timed").hidden=false;
        grid("timed",["I","","Q"]);
        const g=$("timed").getContext("2d");
        const view=s.rows.filter(row=>row[0]<=100000);
        const scale=Math.max(1,...view.map(row=>Math.max(Math.abs(row[1]),Math.abs(row[2]))));
        for(const k of [1,2]){
            g.beginPath();g.strokeStyle=k===1?"#63ebcd":"#ffbd73";
            for(const row of view)g.lineTo(row[0]*.012,64-61*row[k]/scale);
            g.stroke();
        }
        $("exportStream").disabled=false;
        status("Timed stream complete · CRC verified · raw spectrum unchanged");
    }catch(e){status(e.message,true);put("streamInfo","Incomplete stream discarded");}
    finally{lock(false);}
};
$("exportStream").onclick=()=>{
    const s=streamData;
    if(!s)return;
    const csv=["host_start_utc,center_mhz,elapsed_us,i_sum,q_sum",...s.rows.map(row=>[s.stamp,s.mhz,...row].join(","))];
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([csv.join("\n")],{type:"text/csv"}));
    a.download="RadioProbe-"+s.mhz+"MHz-timed.csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};

// Browser DSP. All frequencies are Hz internally. No device or network access.
function readBurst(b){
    const bytes=Uint8Array.from(atob(b.archive),c=>c.charCodeAt(0));
    const view=new DataView(bytes.buffer);
    const field=(j,n)=>new TextDecoder().decode(bytes.subarray(j,j+n)).split("\0")[0].trim();
    for(let j=0;j+512<=bytes.length;){
        const n=parseInt(field(j+124,12),8);
        if(!Number.isFinite(n)||n<=0||j+512+n>bytes.length)break;
        if(field(j,100)==="burst/burst.sigmf-data"&&n===8*b.count){
            return Array.from({length:b.count},(_,k)=>[view.getFloat32(j+512+8*k,true),view.getFloat32(j+516+8*k,true)]);
        }
        j+=512+512*Math.ceil(n/512);
    }
    throw Error("Invalid IQ archive");
}
function parseIQ(text){
    const rows=text.trim().split(/\r?\n/);
    if(/^i\s*,\s*q$/i.test(rows[0]))rows.shift();
    if(rows.length<256||rows.length>16384)throw Error("Use 256 to 16384 I,Q pairs");
    return rows.map((line,k)=>{
        const pair=line.split(",");
        if(pair.length!==2||pair.some(s=>!s.trim()||!Number.isFinite(+s)||Math.abs(+s)>1))
            throw Error("Invalid I,Q pair "+(k+1)+" · use two numbers from -1 to 1");
        return pair.map(Number);
    });
}
function tone(n,hz,fs){
    if(!Number.isFinite(hz)||Math.abs(hz)>=fs/2)throw Error("Choose a tone inside half the sample rate");
    return Array.from({length:n},(_,k)=>{
        const t=2*Math.PI*k*hz/fs;
        return [.75*Math.cos(t),.75*Math.sin(t)];
    });
}
function virtualDAC(x,bits){
    const half=2**(bits-1);
    let error=0,power=0,limited=0;
    const iq=x.map(pair=>pair.map(v=>{
        const code=Math.round(v*half);
        if(code>=half)limited++;
        const y=Math.min(half-1,code)/half;
        error+=(y-v)**2;power+=v*v;
        return y;
    }));
    return {iq,limited,evm:power?100*Math.sqrt(error/power):null};
}
function channelize(x,fs,hz,d){
    if(!Number.isFinite(hz)||Math.abs(hz)>=fs/2)throw Error("Tuning must be inside the sampled span");
    if(d===1)return x.map(([i,q],k)=>{
        const t=2*Math.PI*hz*k/fs,c=Math.cos(t),s=Math.sin(t);
        return [i*c+q*s,q*c-i*s];
    });

    // Symmetric Hann-windowed sinc, cutoff at 0.4 of the output sample rate.
    const m=8*d,h=[];
    for(let j=-m;j<=m;j++)
        h.push((.5+.5*Math.cos(Math.PI*j/m))*(j?Math.sin(.8*Math.PI*j/d)/(Math.PI*j):.8/d));
    const gain=h.reduce((a,b)=>a+b,0),result=[];
    // Factor the oscillator into a tap phase and one phase per output.
    const omega=2*Math.PI*hz/fs;
    const re=h.map((v,j)=>v*Math.cos(omega*j)/gain);
    const im=h.map((v,j)=>-v*Math.sin(omega*j)/gain);
    for(let k=0;k+h.length<=x.length;k+=d){
        let i=0,q=0;
        for(let j=0;j<h.length;j++){
            const a=x[k+j][0],b=x[k+j][1];
            i+=a*re[j]-b*im[j];q+=a*im[j]+b*re[j];
        }
        const c=Math.cos(omega*k),s=Math.sin(omega*k);
        result.push([i*c+q*s,q*c-i*s]);
    }
    if(result.length<32)throw Error("Too few output samples. Reduce decimation or use a longer burst.");
    return result;
}
function channelSpectrum(x,fs){
    // Radix-2 FFT, zero-pad the complete Hann window. Keep DC after mixing.
    const n=2**Math.ceil(Math.log2(x.length)),a=new Float64Array(n),b=new Float64Array(n);
    let gain=0;
    for(let k=0;k<x.length;k++){
        const w=.5-.5*Math.cos(2*Math.PI*k/(x.length-1));
        a[k]=x[k][0]*w;b[k]=x[k][1]*w;gain+=w;
    }
    for(let k=1,j=0;k<n;k++){
        let bit=n>>1;
        while(j&bit){j^=bit;bit>>=1;}
        j|=bit;
        if(j>k){[a[j],a[k]]=[a[k],a[j]];[b[j],b[k]]=[b[k],b[j]];}
    }
    for(let size=2;size<=n;size*=2){
        for(let j=0;j<size/2;j++){
            const t=-2*Math.PI*j/size,c=Math.cos(t),s=Math.sin(t);
            for(let k=j;k<n;k+=size){
                const p=k+size/2,u=a[p]*c-b[p]*s,v=a[p]*s+b[p]*c;
                a[p]=a[k]-u;b[p]=b[k]-v;a[k]+=u;b[k]+=v;
            }
        }
    }
    const power=Array.from(a,(_,k)=>{
        const j=(k+n/2)%n;
        return (a[j]**2+b[j]**2)/gain**2;
    });
    const total=power.reduce((s,v)=>s+v,0),peak=power.indexOf(Math.max(...power));
    let lo=0,hi=n-1;
    if(total){
        for(let sum=0;sum+power[lo]<total*.005;lo++)sum+=power[lo];
        for(let sum=0;sum+power[hi]<total*.005;hi--)sum+=power[hi];
    }
    return {power,bins:power.map(dbFS),peak:total?(peak-n/2)*fs/n:null,bw:total?(hi-lo+1)*fs/n:null};
}
function dbFS(power){return 10*Math.log10(Math.max(1e-14,power));}
function detectIQ(x,fs,gate){
    let total=0,peak=0,above=0,events=0,longest=0,run=0;
    const rows=x.map(([i,q],k)=>{
        const p=i*i+q*q,[u,v]=x[k-1]||[0,0];
        total+=p;peak=Math.max(peak,p);
        if(p>=10**(gate/10)){
            above++;if(!run)events++;
            longest=Math.max(longest,++run);
        }else run=0;
        const fm=p&&(u||v)?Math.atan2(u*q-v*i,u*i+v*q)*fs/(2*Math.PI):null;
        return {i,q,am:Math.sqrt(p),phase:p?Math.atan2(q,i):null,fm,power:dbFS(p)};
    });
    const mean=total/x.length;
    return {rows,above,events,longest,rms:dbFS(mean),papr:mean?dbFS(peak/mean):null};
}
// Look for a delayed copy localized to the guard interval. A continuous
// tone correlates at every phase and should fail the contrast check.
function prefixScan(samples,rate){
    if(![40,80].includes(rate))return null;
    const x=removeMean(samples),period=4*rate,guard=period/5,lag=period-guard;
    const periods=Math.floor((x.length-lag-guard+1)/period);
    if(periods<8)return null;
    const sums=Array.from({length:x.length-lag+1},()=>[0,0,0,0]);
    for(let k=0;k<sums.length-1;k++){
        const [i,q]=x[k],[a,b]=x[k+lag],s=sums[k];
        sums[k+1]=[s[0]+i*a+q*b,s[1]+i*b-q*a,s[2]+i*i+q*q,s[3]+a*a+b*b];
    }
    const windows=[];
    for(let start=0;start+8<=periods;start+=4){
        const scores=[],parts=[];
        for(let phase=0;phase<period;phase++){
            const halves=[[0,0,0,0],[0,0,0,0]];
            for(let j=0;j<8;j++){
                const from=(start+j)*period+phase,to=from+guard;
                const acc=halves[j>>2];
                for(let k=0;k<4;k++)acc[k]+=sums[to][k]-sums[from][k];
            }
            const total=halves[0].map((v,i)=>v+halves[1][i]);
            const norm=s=>Math.min(1,Math.hypot(s[0],s[1])/Math.sqrt(Math.max(1e-24,s[2]*s[3])));
            scores.push(norm(total));
            parts.push(Math.min(...halves.map(norm)));
        }
        const peak=Math.max(...scores),phase=scores.indexOf(peak);
        const baseline=medianValue(scores),contrast=peak-baseline;
        const hit=peak>=.4&&contrast>=.25&&parts[phase]>=.25;
        windows.push({us:start*4,peak,baseline,contrast,phase:phase/rate,hit,scores});
    }
    return windows;
}
function medianValue(x){
    const a=x.slice().sort((u,v)=>u-v),k=a.length>>1;
    return a.length%2?a[k]:(a[k]+a[k-1])/2;
}
function streamEvents(rows,threshold){
    // Elapsed intervals approximate integration time. Break at unreliable intervals.
    let prev=0,valid=0;
    const points=rows.map(([us,i,q])=>{
        const start=prev,dt=us-prev;
        prev=us;
        if(dt<225||dt>275)return null;
        valid+=dt;
        return {start,us,i:i/dt,q:q/dt};
    });
    const good=points.filter(Boolean);
    if(good.length<32)throw Error("Too few valid intervals");
    const mi=medianValue(good.map(p=>p.i)),mq=medianValue(good.map(p=>p.q));
    for(const p of good)p.am=Math.hypot(p.i-mi,p.q-mq);
    const base=medianValue(good.map(p=>p.am));
    if(!(base>0))throw Error("No measurable median amplitude");
    const events=[];
    let current=null,active=0;
    for(const p of points){
        if(!p){current=null;continue;}
        p.db=dbFS((p.am/base)**2);
        if(p.db<threshold){current=null;continue;}
        if(!current){
            current={start:p.start,end:p.us,peak:p.db,count:0};
            events.push(current);
        }
        current.end=p.us;current.peak=Math.max(current.peak,p.db);current.count++;
        active+=p.us-p.start;
    }
    return {events,points,valid,active,excluded:points.length-good.length,end:prev};
}
function prefixReference(rate){
    const lag=3.2*rate,guard=.8*rate,x=[];
    let state=27;
    const random=()=>{state=(Math.imul(state,1664525)+1013904223)>>>0;return state/2**32-.5;};
    for(let k=0;k<12;k++){
        const body=Array.from({length:lag},()=>[random(),random()]);
        x.push(...body.slice(-guard),...body);
    }
    return x;
}

function dspChecks(){
    const fs=250000,ref=tone(4096,31250,fs);
    const {iq,evm}=virtualDAC(ref,10);
    const pass=channelize(iq,fs,23437.5,4),stop=channelize(tone(4096,93750,fs),fs,0,4);
    const spec=channelSpectrum(pass,fs/4),det=detectIQ(pass,fs/4,-6);
    const survey=bandLevel(ref);
    const events=streamEvents(Array.from({length:100},(_,k)=>[(k+1)*250,k%2?250:-250,k>=30&&k<34?2500:0]),9);
    const tests=[
        ["prefix",prefixScan(prefixReference(40),40)[0].hit],
        ["tone rejection",!prefixScan(ref,40).some(w=>w.hit)],
        ["transient",events.events.length===1&&events.active===1000],
        ["survey power",Math.abs(survey.level-dbFS(.75**2))<.01],
        ["DC",removeMean([[.5,-1],[.5,-1]])[0].every(v=>v===0)],
        ["tone FFT",spec.peak===7812.5&&spec.bw>0&&spec.bw<500],
        ["quantization",evm>0&&evm<.2],
        ["envelope",Math.abs(det.rows[12].am-.75)<.002],
        ["FM sign",Math.abs(det.rows[12].fm-7812.5)<2],
        ["stop band",detectIQ(stop,fs/4,-50).rms< -60],
        ["level gate",det.events===1&&det.longest===pass.length],
        ["silence",channelSpectrum(Array(256).fill([0,0]),fs).peak===null],
        ["CSV",parseIQ("i,q\n"+"0.5,-1\n".repeat(256))[255][1]===-1]
    ];
    const failed=tests.filter(t=>!t[1]).map(t=>t[0]);
    if(failed.length)throw Error("Failed · "+failed.join(", "));
    return tests.length+" / "+tests.length+" passed · prefix, tone rejection, transient, survey, DC, FFT, DAC, AM, FM, filter, gate, silence, CSV";
}

let dspResult,revision=0;
function clearDSP(message="Select Analyze once to process this input"){
    ++revision;dspResult=null;$("plots").hidden=true;
    $("dspInfo").className="";put("dspInfo",message);
}
function disableDSP(){
    clearPrefix();clearSlow();
    $("enableDSP").checked=false;$("tools").hidden=true;
    $("bars").replaceChildren();put("survey","Idle");$("saveSweep").disabled=true;
    $("custom").value="";$("origin").value="burst";put("testResult","");
    changeInput();
}
function changeInput(){
    const source=$("origin").value;
    $("sampleLabel").hidden=$("dacLabel").hidden=source==="burst";
    $("centerTone").hidden=source!=="burst";
    $("toneLabel").hidden=source!=="tone";$("customLabel").hidden=source!=="csv";
    clearDSP();
}
$("enableDSP").onchange=()=>{
    if(!$("enableDSP").checked)disableDSP();
    else{$("tools").hidden=false;$("slowBox").hidden=$("hunt").hidden=$("stopHunt").hidden=$("sweepBox").hidden=!integrated||sim;changeInput();}
};
$("origin").onchange=changeInput;
for(const id of ["dc","custom","sampleRate","dac","toneHz","mix","dec","detect","gate"])
    $(id).oninput=()=>clearDSP();
$("centerTone").onclick=()=>{
    const tone=frame?.quality?.tone;
    if(!tone || $("origin").value!=="burst")return;
    $("mix").value=String(tone.offset_hz/1000);
    $("analyze").click();
};
$("verifyDSP").onclick=()=>{
    try{put("testResult",dspChecks());$("testResult").className="";}
    catch(e){put("testResult",e.message);$("testResult").className="error";}
};
function num(v,scale=1){return v==null?"—":(v/scale).toFixed(3);}
function numberField(id){
    const field=$(id);
    if(!field.value||!field.checkValidity())throw Error("Check "+field.parentElement.firstChild.textContent);
    return field.valueAsNumber;
}
$("analyze").onclick=async()=>{
    if(!$("enableDSP").checked)return;
    clearDSP("Processing…");
    const token=revision;
    try{
        const source=$("origin").value,d=+$("dec").value,hz=numberField("mix")*1000,gate=numberField("gate");
        let fs=+$("sampleRate").value*1000,x,info,center=0,stamp="",label;
        if(source==="burst"){
            if(!frame)throw Error("Capture or replay a burst first");
            x=readBurst(frame);fs=frame.rate*1e6;center=frame.mhz*1e6;
            stamp=frame.timestamp;label=(frame.replayed?"replay-":"")+frame.source;
            info=$("mode").textContent+" · "+stamp;
        }else{
            const bits=+$("dac").value;
            if(source==="tone")x=tone(4096,numberField("toneHz")*1000,fs);
            else{
                const file=$("custom").files[0];
                if(!file||file.size>1048576)throw Error("Choose an IQ CSV up to 1 MiB");
                const text=await file.text();
                if(token!==revision)return;
                x=parseIQ(text);
            }
            const result=virtualDAC(x,bits);
            x=result.iq;label="virtual-"+source;stamp=new Date().toISOString();
            info=label+" · "+bits+" bit · quantization EVM "+num(result.evm)+"% · "+result.limited+" limited components · no RF";
        }
        const dc=$("dc").value;
        if(dc==="remove")x=removeMean(x);
        const channel=channelize(x,fs,hz,d),rate=fs/d;
        const spec=channelSpectrum(channel,rate),det=detectIQ(channel,rate,gate);
        const delay=d===1?0:8*d;
        dspResult={rows:det.rows,rate,center:center+hz,delay:delay/fs,label,stamp,gate,dc,hz,d};
        put("dspInfo",info+" · "+x.length+" → "+channel.length+" pairs · "+num(rate,1000)+" kS/s · "+num(channel.length*1e6/rate)+" μs");
        put("rms",num(det.rms));put("papr",num(det.papr));put("obw",num(spec.bw,1000));
        put("residual",num(spec.peak,1000));put("duty",(100*det.above/channel.length).toFixed(1)+"%");
        put("span",num(rate/spec.bins.length)+" Hz / bin · Hann · DC retained");
        for(const [id,delta] of [["lo",-.5],["center",0],["hi",.5]])
            put(id,num(center+hz+delta*rate,1000)+" kHz");
        grid("channel",["0","−35","−70","−105","−140"]);
        trace("channel",spec.bins,"#63ebcd",-140,0);
        const mode=$("detect").value;
        const values=det.rows.map(row=>row[mode]),valid=values.filter(Number.isFinite);
        const low=valid.length?Math.min(...valid):0,high=valid.length?Math.max(...valid):0;
        const pad=Math.max((high-low)*.05,.0001);
        put("detector",({fm:"Frequency · Hz",am:"Envelope · FS",phase:"Phase · rad",power:"Power · dBFS"})[mode]+
            (valid.length?" · "+num(low)+" to "+num(high):" · undefined"));
        put("events",det.events+" gate runs · longest "+num(det.longest*1e6/rate)+" μs");
        grid("demod",["","",""]);
        const c=$("demod"),g=c.getContext("2d");
        g.beginPath();g.strokeStyle="#ffbd73";g.lineWidth=1.6;
        values.forEach((v,k)=>{
            if(v===null)return;
            const a=k*c.width/values.length,b=c.height*(high+pad-v)/(high-low+2*pad);
            if(!k||values[k-1]===null)g.moveTo(a,b);else g.lineTo(a,b);
        });
        g.stroke();
        const ctx=$("scatter").getContext("2d"),scale=74/Math.max(.001,...det.rows.map(r=>r.am));
        ctx.clearRect(0,0,160,160);ctx.fillStyle="#294052";ctx.fillRect(80,0,1,160);ctx.fillRect(0,80,160,1);
        ctx.fillStyle="#63ebcd";
        for(const [i,q] of channel)ctx.fillRect(79+i*scale,79-q*scale,2,2);
        $("plots").hidden=false;
    }catch(e){clearDSP(e.message);$("dspInfo").className="error";}
};
$("saveDSP").onclick=()=>{
    if(!dspResult)return;
    const {rows,rate,center,delay,label,stamp,gate,dc,hz,d}=dspResult;
    const lines=["source,utc,center_hz,rate_hz,time_s,i,q,envelope,phase_rad,fm_hz,power_dbfs,gate_dbfs,above,input_dc,tune_hz,decimation"];
    rows.forEach((r,k)=>lines.push([label,stamp,center,rate,delay+k/rate,r.i,r.q,r.am,r.phase,r.fm,r.power,gate,Number(r.power>=gate),dc,hz,d].join(",")));
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/csv"}));
    a.download="RadioProbe-"+label+"-channel.csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};

function removeMean(x){
    const a=x.reduce((sum,v)=>sum+v[0],0)/x.length;
    const b=x.reduce((sum,v)=>sum+v[1],0)/x.length;
    return x.map(([i,q])=>[i-a,q-b]);
}
function bandLevel(x){
    // Central 5 MHz of a 16 MS/s capture. Correct Hann equivalent noise bandwidth.
    const n=x.length,lo=n/2-5*n/32,hi=n/2+5*n/32;
    const {power}=channelSpectrum(removeMean(x),16e6);
    const band=power.slice(lo,hi);
    const level=dbFS(band.reduce((a,b)=>a+b,0)*(n-1)/(1.5*n));
    const peak=Math.max(...band);
    return {level,offset:peak?(lo+band.indexOf(peak)-n/2)*16e6/n:null};
}
let stopSurvey=false,surveyRows=[];
$("stopSweep").onclick=()=>{stopSurvey=true;$("stopSweep").disabled=true;put("survey","Finishing current capture…");};
$("sweep").onclick=async()=>{
    if(busy||sim||!integrated||!hardware||!$("enableDSP").checked)return;
    stopSurvey=false;surveyRows=[];lock(true);$("stopSweep").disabled=false;
    $("bars").replaceChildren();$("saveSweep").disabled=true;$("survey").className="";
    try{
        for(let mhz=2412;mhz<=2462&&!stopSurvey;mhz+=5){
            put("survey","Receiving "+mhz+" MHz · "+surveyRows.length+" / 11 complete");
            const b=await post("/capture",JSON.stringify({mhz,rate:16,count:4096,bits:10}));
            if(b.source!=="RadioProbe"||b.mhz!==mhz||b.rate!==16||b.count!==4096)
                throw Error("Unexpected survey source or settings");
            const {level,offset}=bandLevel(readBurst(b));
            surveyRows.push([b.timestamp,mhz,level,offset]);
            const row=document.createElement("div"),bar=document.createElement("meter");
            bar.min=-100;bar.max=0;bar.value=level;
            row.append(mhz+" MHz",bar,level.toFixed(1)+" dBFS");$("bars").append(row);
        }
        const strongest=surveyRows.reduce((a,b)=>a[2]>=b[2]?a:b);
        put("survey",(surveyRows.length===11?"Complete":"Stopped")+" · "+surveyRows.length+
            " / 11 · highest band power around "+strongest[1]+" MHz · "+strongest[2].toFixed(1)+" dBFS");
        $("saveSweep").disabled=surveyRows.length!==11;
    }catch(e){
        put("survey","Incomplete · "+surveyRows.length+" / 11 · "+e.message);$("survey").className="error";
    }finally{$("stopSweep").disabled=true;lock(false);}
};
$("saveSweep").onclick=()=>{
    if(surveyRows.length!==11)return;
    const lines=["host_start_utc,center_mhz,band_dbfs,peak_offset_hz",...surveyRows.map(row=>row.join(","))];
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/csv"}));
    a.download="RadioProbe-survey.csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};

let prefixRows,eventRows,stopHunt=false;
function clearPrefix(){
    prefixRows=null;$("cpView").hidden=true;$("saveCP").disabled=true;put("cpInfo","Ready to inspect a burst");
}
function clearSlow(){
    eventRows=null;$("slowView").hidden=true;$("saveSlow").disabled=true;
    put("slowInfo",streamData?"Ready to analyze "+streamData.stamp:"Waiting for a stream");
}
function inspectPrefix(){
    clearPrefix();
    if(!frame){put("cpInfo","Capture or replay a burst first");return false;}
    const windows=prefixScan(readBurst(frame),frame.rate);
    if(!windows){put("cpInfo","Use at least 2048 pairs at 40 MS/s or 4096 at 80 MS/s");return false;}
    const hits=windows.filter(w=>w.hit);
    const best=(hits.length?hits:windows).reduce((a,b)=>a.contrast>=b.contrast?a:b);
    const source=(frame.replayed?"replay-":"")+frame.source;
    prefixRows=["source,utc,center_mhz,msps,start_us,phase_us,peak,median,contrast,candidate",
        ...windows.map(w=>[source,frame.timestamp,frame.mhz,frame.rate,w.us,w.phase,w.peak,w.baseline,w.contrast,+w.hit].join(","))];
    put("cpInfo",source+" · "+frame.mhz+" MHz · "+frame.timestamp+" · "+hits.length+" / "+windows.length+
        " overlapping windows matched · "+best.us+" μs start · peak "+num(best.peak)+" · median "+num(best.baseline)+" · phase "+num(best.phase)+" μs");
    $("saveCP").disabled=false;$("cpView").hidden=false;
    grid("cpTrace",["1","0.5","0"]);
    trace("cpTrace",best.scores,hits.length?"#63ebcd":"#ffbd73",0,1);
    return hits.length>0;
}
$("inspectCP").onclick=inspectPrefix;
$("stopHunt").onclick=()=>{stopHunt=true;$("stopHunt").disabled=true;};
$("hunt").onclick=async()=>{
    if(busy||!hardware||!integrated||sim||!$("enableDSP").checked||!$("mhz").reportValidity())return;
    const mhz=+$("mhz").value;
    stopHunt=false;lock(true);$("stopHunt").disabled=false;
    reset();clearPrefix();put("fps","—");
    let count=0,found=false;
    try{
        while(count<12&&!stopHunt&&!found){
            status("Pattern search · receiving "+(count+1)+" / 12");
            const b=await post("/capture",JSON.stringify({mhz,rate:40,count:8192,bits:10}));
            if(b.source!=="RadioProbe"||b.mhz!==mhz||b.rate!==40||b.count!==8192)throw Error("Unexpected search capture");
            draw(b,false);count++;found=inspectPrefix();
        }
        const result=(found?"Candidate found":stopHunt?"Search stopped":"No candidate")+" · "+count+" bursts";
        status(result+" · last capture ready to save");
        put("cpInfo",result+" · "+$("cpInfo").textContent);
    }catch(e){status(e.message,true);clearPrefix();put("cpInfo","Search incomplete · "+count+" bursts · "+e.message);}
    finally{$("stopHunt").disabled=true;lock(false);}
};
$("rise").oninput=clearSlow;
$("inspectSlow").onclick=()=>{
    clearSlow();
    if(!streamData)return;
    try{
        const {rows,stamp,mhz}=streamData,threshold=numberField("rise");
        const {points,events,valid,active,excluded,end}=streamEvents(rows,threshold);
        const longest=events.reduce((v,e)=>Math.max(v,e.end-e.start),0);
        put("slowInfo",stamp+" · "+mhz+" MHz · "+events.length+" excursions · "+num(100*active/valid)+
            "% of valid time · longest "+num(longest/1000)+" ms · "+excluded+" intervals excluded");
        eventRows=["host_start_utc,center_mhz,threshold_db,start_us,end_us,intervals,peak_db_above_median",
            ...events.map(e=>[stamp,mhz,threshold,e.start,e.end,e.count,e.peak].join(","))];
        $("saveSlow").disabled=false;$("slowView").hidden=false;put("slowEnd",num(end/1e6)+" s");
        const c=$("slowTrace"),g=c.getContext("2d"),bins=new Float64Array(c.width).fill(-Infinity);
        const top=Math.ceil(Math.max(threshold+3,...points.map(p=>p?.db??0)));
        const y=v=>c.height*(top-v)/(top+12);
        grid("slowTrace",[top+" dB","","−12"]);
        let last=0;
        rows.forEach(([us],j)=>{
            const from=Math.floor(last*c.width/end),to=Math.ceil(us*c.width/end);
            last=us;
            if(!points[j]){g.fillStyle="#778796";g.fillRect(from,0,to-from,c.height);return;}
            for(let k=from;k<to;k++)bins[k]=Math.max(bins[k],points[j].db);
        });
        bins.forEach((v,k)=>{
            if(v<=-12)return;
            g.fillStyle=v>=threshold?"#ffbd73":"#63ebcd";g.fillRect(k,y(v),1,c.height-y(v));
        });
        g.fillStyle="#fff9";g.fillRect(0,y(threshold),c.width,1);
    }catch(e){put("slowInfo",e.message);}
};
function exportAnalysis(name,lines){
    if(!lines)return;
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/csv"}));
    a.download="RadioProbe-"+name+".csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
$("saveCP").onclick=()=>exportAnalysis("pattern",prefixRows);
$("saveSlow").onclick=()=>exportAnalysis("events",eventRows);

disableDSP();

let lteRevision=0;
function resetLTE(){
    ++lteRevision;
    put("lteResult","Ready");
}
async function inspectLTE(kind,file){
    const token=++lteRevision;
    try{
        let body="{}",label="Synthetic · no RF",headers={};
        if(kind==="burst"){
            if(!frame)throw Error("Capture or replay a burst first");
            body=Uint8Array.from(atob(frame.archive),c=>c.charCodeAt(0));
            headers["X-Offset-Hz"]=String(numberField("lteOffset")*1000);
            label=frame.source+" · "+frame.timestamp;
        }else if(kind==="file"){
            if(!file || file.size>160000)throw Error("Use a centered CF32 file up to 160000 bytes");
            body=file;label="External IQ · "+file.name;
        }
        put("lteResult","Searching…");
        const res=await fetch(kind==="burst"?"/lte":"/lte-"+kind,{method:"POST",body,headers,signal:AbortSignal.timeout(15000)});
        const r=await res.json();
        if(token!==lteRevision)return;
        if(!res.ok)throw Error(r.error||"Analysis failed");
        const parts=[label];
        if(r.status==="too_short")parts.push("Too short for PSS. Try 16 MS/s · 16380 pairs.");
        else if(r.status==="no_sync")parts.push("No reliable PSS in this window");
        else{
            parts.push("PSS "+r.nid2+" at "+r.time_us+" μs","Residual "+r.residual_hz+" Hz","PSS score "+r.pss_score);
            if(r.status==="candidate")parts.push(r.duplex+" · PCI candidate "+r.pci,"SSS score "+r.sss_score,
                "SSS subframe "+r.sss_subframe,r.sync_intervals_ms?.length?"Sync spacing "+r.sync_intervals_ms.join(" / ")+" ms":r.repeated?"Repeated at 5 ms":"Single observation");
            else parts.push("PSS only · no reliable PCI");
            if(Number.isInteger(r.frame_start_1920k))parts.push("10 ms FDD frame at "+(r.frame_start_1920k/1.92).toFixed(1)+" μs");
            if(r.normal_cp_scores)parts.push("Normal CP by ms · "+r.normal_cp_scores.join(" / "));
            if(r.sss_samples)parts.push("Partial SSS · "+r.sss_samples+"/128 samples");
            if(r.crs)parts.push("CRS "+r.crs.status+" · "+r.crs.symbols+" symbols · "+r.crs.score);
            if(r.pbch)parts.push(r.pbch.status==="crc_ok"?
                "PBCH CRC passed · "+r.pbch.rb+" RB · SFN "+r.pbch.sfn+" · "+r.pbch.ports+" ports":"PBCH "+r.pbch.status);
        }
        put("lteResult",parts.join(" · "));
    }catch(e){if(token===lteRevision)put("lteResult",e.message);}
}
$("lteOffset").oninput=resetLTE;
$("lteBurst").onclick=()=>inspectLTE("burst");
$("lteDemo").onclick=()=>inspectLTE("demo");
$("lteImport").onclick=()=>$("lteFile").click();
$("lteFile").onchange=()=>{
    const f=$("lteFile").files[0];$("lteFile").value="";
    if(f)inspectLTE("file",f);
};

let shotData;
async function inspectShot(file){
    const live=!file;
    if(live && (!integrated || running || busy))return put("shotResult","Use an idle Studio board.");
    shotData=null;
    $("shotSave").disabled=$("shotCapture").disabled=$("shotFile").disabled=true;
    try {
        const offset=numberField("shotOffset")*1000;
        if(!Number.isFinite(offset)||Math.abs(offset)>7450000)throw Error("Invalid offset");
        if(file && file.size>401000)throw Error("IQ10 file too large");
        put("shotResult",live?"Waiting for capture and primary recovery…":"Checking CRC and synchronization…");
        const response=await fetch(live?"/iq10":"/iq10-file",{method:"POST",
            headers:{"X-Offset-Hz":String(offset)},body:file||"one-shot",signal:AbortSignal.timeout(30000)});
        const b=await response.json();
        if(!response.ok)throw Error(b.error||"Request failed");
        const h=b.lte, mib=h.verified_mib?.pbch||h.pbch;
        const items=[live?b.mhz+" MHz · primary restored":"File replay",
            b.count+" pairs · CRC passed",h.status.replaceAll("_"," ")];
        if(h.pci!=null)items.push(h.duplex+" · PCI "+h.pci,h.repeated?"Repeated sync":"Single sync peak");
        if(mib?.status==="crc_ok")items.push("Broadcast CRC passed · SFN "+mib.sfn+" · "+mib.rb+" RB · "+mib.ports+" ports");
        if(h.verified_mib)items.push("Frame boundary "+(h.verified_mib.start_1920k/1920).toFixed(3)+" ms");
        put("shotResult",items.join(" · "));
        shotData=file||new Blob([Uint8Array.from(atob(b.archive),c=>c.charCodeAt(0))]);
        $("shotSave").disabled=false;
    } catch(e){put("shotResult",e.message);}
    finally{$("shotCapture").disabled=!integrated;$("shotFile").disabled=false;}
}
$("shotCapture").onclick=()=>inspectShot(null);
$("shotFile").onchange=e=>{const file=e.target.files[0];if(file)inspectShot(file);e.target.value="";};
$("shotSave").onclick=()=>{
    const a=document.createElement("a");
    a.href=URL.createObjectURL(shotData);a.download="capture.iq10";a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
