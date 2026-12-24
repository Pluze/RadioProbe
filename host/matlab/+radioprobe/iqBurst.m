function [iq,window] = iqBurst(board,mhz,rate,count,durationMs)
%IQBURST Return normalized complex samples from one RadioProbe C6 capture.
arguments
    board (1,1) radioprobe.Session
    mhz (1,1) double {mustBeMember(mhz,2412:5:2462)} = 2442
    rate (1,1) double {mustBeMember(rate,[16 40 80])} = 40
    count (1,1) double {mustBeInteger,mustBeInRange(count,256,16380)} = 4096
    durationMs (1,1) double {mustBeInteger,mustBeInRange(durationMs,0,8000)} = 0
end
params = struct("mhz",mhz,"rate",rate,"count",count);
window = struct();
chunk = 112;
op = "sdr.iq";
if durationMs>0
    if durationMs<100 || count>8192
        error('radioprobe:IQ','Ring duration or count outside limits')
    end
    op = "sdr.ring";
    params.duration_ms = durationMs;
    chunk = 96;
end
frames = board.run(op,[],params);
iq = complex(zeros(count,1));
pos = 0;
for k = 2:numel(frames)-1
    f = frames{k};
    n = min(chunk,count-pos);
    if durationMs>0 && pos==0
        window = struct("elapsedUs",f.ring_us,"checks",f.probes,"unchanged",f.stalls,...
                        "frozen",f.frozen,"cursor",f.cursor);
        counters = [f.ring_us f.probes f.stalls f.cursor];
        if any(~isfinite(counters)) || any(counters~=fix(counters)) || ...
                f.ring_us<=0 || f.ring_us>1e7 || f.probes>1e5 || f.stalls<0 || ...
                f.probes<=f.stalls || f.cursor<0 || f.cursor>=16384 || ...
                ~islogical(f.frozen) || ~isscalar(f.frozen)
            error('radioprobe:IQ','Invalid ring telemetry')
        end
    end
    if f.offset~=pos || f.count~=count || f.mhz~=mhz || f.rate~=rate || ...
            n<=0 || numel(f.iq)~=6*n || isempty(regexp(f.iq,'^[0-9a-f]+$','once'))
        error('radioprobe:IQ','Invalid IQ chunk')
    end
    b = uint8(hex2dec(reshape(f.iq,2,[]).'));
    if ~radioprobe.iqCRC(b,f.crc) || any(b(3:3:end)>15)
        error('radioprobe:IQ','IQ checksum or encoding mismatch')
    end
    w = double(reshape(b,3,[])).' * [1;256;65536];
    iPart = mod(w+512,1024)-512;
    qPart = mod(floor(w/1024)+512,1024)-512;
    iq(pos+(1:n)) = complex(iPart,-qPart)/512;
    pos = pos+n;
end
if pos~=count
    error('radioprobe:IQ','Incomplete burst')
end
end
