function samples = iqStream(board,mhz,durationMs)
%IQSTREAM Return elapsed microseconds and signed I and Q integrator sums.
arguments
    board (1,1) radioprobe.Session
    mhz (1,1) double {mustBeMember(mhz,2412:5:2462)} = 2442
    durationMs (1,1) double {mustBeInteger,mustBeInRange(durationMs,100,8000)} = 500
end
frames = board.run("sdr.stream",[],struct("mhz",mhz,"duration_ms",durationMs));
count = 4*durationMs;
samples = zeros(count,3);
pos = 0;
for k=2:numel(frames)-1
    f = frames{k};
    n = min(24,count-pos);
    if f.offset~=pos || f.mhz~=mhz || f.period_us~=250 || n<=0 || ...
            numel(f.samples)~=24*n || isempty(regexp(f.samples,'^[0-9a-f]+$','once'))
        error('radioprobe:IQ','Invalid estimator chunk')
    end
    b = uint8(hex2dec(reshape(f.samples,2,[]).'));
    if ~radioprobe.iqCRC(b,f.crc)
        error('radioprobe:IQ','Estimator checksum mismatch')
    end
    words = double(reshape(b,4,[])).' * [1;256;65536;16777216];
    samples(pos+(1:n),:) = reshape(mod(words+2^31,2^32)-2^31,3,[]).';
    pos = pos+n;
end
if pos~=count || samples(1,1)<0 || any(diff(samples(:,1))<0) || ...
        samples(end,1)<=0 || samples(end,1)>(durationMs+2000)*1000
    error('radioprobe:IQ','Missing data or invalid estimator clock')
end
if all(samples(:,2)==samples(1,2)) && all(samples(:,3)==samples(1,3))
    error('radioprobe:IQ','Estimator returned constant values')
end
end
