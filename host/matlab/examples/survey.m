function samples = survey(port)
% Return channel, RSSI and board uptime for the visible Wi-Fi observations.
board = radioprobe.Device(port);
frames = board.run("wifi.scan");
frames = frames(cellfun(@(f) strcmp(f.type,'sample'),frames));
samples = table('Size',[numel(frames) 3],'VariableTypes',{'double','double','double'}, ...
    'VariableNames',{'channel','rssi_dbm','t_ms'});
for k = 1:numel(frames)
    f = frames{k};
    samples(k,:) = {f.channel,f.rssi_dbm,f.t_ms};
end
end
