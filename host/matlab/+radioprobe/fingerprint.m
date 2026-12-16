function current = fingerprint(frames)
% Summarize one complete rf.energy acquisition, in channel order 11:26.
if numel(frames) ~= 34 || ~strcmp(frames{1}.type,'accepted') || ~strcmp(frames{end}.status,'complete')
    error("radioprobe:Energy","Incomplete energy acquisition")
end
power = zeros(32,16);
for i = 1:32
    row = frames{i+1};
    if ~strcmp(row.type,'sample') || row.seq ~= i-1 || row.first_channel ~= 11 || ...
            row.dwell_us ~= 2048 || numel(row.power_dbm) ~= 16
        error("radioprobe:Energy","Invalid energy acquisition")
    end
    power(i,:) = row.power_dbm(:).';
end
if any(~isfinite(power) | power < -128 | power > 127 | fix(power) ~= power,'all')
    error("radioprobe:Energy","Invalid power value")
end
current = struct('median_dbm',median(power,1),'hits',sum(power >= -75,1), ...
    'peak_dbm',max(power,[],1),'t_ms',frames{2}.t_ms, ...
    'captured_utc',char(datetime('now','TimeZone','UTC','Format','yyyy-MM-dd HH:mm:ss')));
end
