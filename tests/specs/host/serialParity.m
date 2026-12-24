function serialParity
% Exercise the production driver against the shared protocol transcript.
board = Transcript();
frames = board.run("wifi.scan");
sample = frames{2};
assert(sample.rssi_dbm == -53 && sample.channel == 6 && sample.t_ms == 420)
expectFailure(board,"ble.observe","radioprobe:Incomplete")
expectFailure(board,"system.info","radioprobe:Protocol")
expectFailure(board,"wifi.scan","radioprobe:Operation")
info = board.run("system.info");
assert(info{1}.protocol == 1)
raw = board.run("ble.raw");
assert(strcmp(raw{2}.rsp_hex,'03084142') && raw{end}.dropped == 0)
energy = board.run("rf.energy",@(f) assert(f.dwell_us == 2048));
assert(isequal(energy{2}.power_dbm(:).',-100:-85))
ext = board.run("ble.ext");
assert(ext{2}.secondary_phy == 2 && strcmp(radioprobe.adSummary(ext{2}.data_hex),'181F'))
csi = board.run("wifi.csi");
assert(isequal(csi{2}.rms(:).',1:8))
model = board.run("gatt.read",[],struct('tag','112233445566','profile','model'));
assert(strcmp(model{2}.value_hex,'4142'))
watch = board.run("rf.watch");
assert(watch{2}.center_mhz == 2430 && watch{2}.hits == 4)
activity = board.run("wifi.activity");
assert(activity{2}.frames == 12)
wpan = board.run("wpan.frames");
assert(wpan{2}.mean_lqi == 165.5)
trend = board.run("ble.trend");
assert(trend{2}.peaks_dbm(1) == -67 && isnan(trend{2}.peaks_dbm(2)))
for trial = 1:4
    expectFailure(board,"wifi.scan","radioprobe:Order")
end
expectFailure(board,"wifi.csi","radioprobe:Incomplete")
empty = board.run("wifi.scan");
assert(numel(empty) == 2 && strcmp(empty{2}.status,'complete'))
recovered = board.run("system.info");
assert(recovered{1}.protocol == 1)
params = struct('ssid_hex','4c6162','samples',1);
link = board.run("wifi.check",[],params);
assert(link{2}.tcp1_ms == -1 && link{2}.tcp2_ms == 25)
try
    board.run("wifi.check",[],params);
    error("radioprobe:UnexpectedSuccess","Accepted missing Wi-Fi sample")
catch err
    assert(strcmp(err.identifier,'radioprobe:Incomplete'),err.message)
end
recovered = board.run("system.info");
assert(recovered{1}.protocol == 1)
named = board.run("wifi.list");
assert(named{2}.open && strcmp(named{2}.ssid,sprintf('Lab\n"')))
expectFailure(board,"wifi.sense","radioprobe:Incomplete")
info = board.run("system.info");
assert(info{1}.protocol == 1)
params.samples = 3;
params.channel = 1;
route = board.run("wifi.path",[],params);
assert(route{2}.gateway_ms == 0 && route{3}.gateway_ms == -1 && isempty(route{4}.gateway_ms))
assert(route{3}.t_ms - route{3}.gateway_lead_ms == 12000)
try
    board.run("wifi.path",[],params);
    error("radioprobe:UnexpectedSuccess","Accepted missing path samples")
catch err
    assert(strcmp(err.identifier,'radioprobe:Incomplete'),err.message)
end
info = board.run("system.info");
assert(info{1}.protocol == 1 && info{1}.largest_block_bytes == 32768)
synthetic = [{struct('type','accepted')},repmat(energy(2),1,32),{struct('status','complete')}];
for i = 1:32
    synthetic{i+1}.seq = i-1;
    synthetic{i+1}.power_dbm = -95*ones(1,16);
end
base = radioprobe.fingerprint(synthetic);
for i = 1:32
    synthetic{i+1}.power_dbm(1:2) = [-85 -86];
    if i <= 8
        synthetic{i+1}.power_dbm(16) = -75;
    end
end
diffRow = radioprobe.compareRF(base,radioprobe.fingerprint(synthetic));
assert(isequal(diffRow.changed_channels,[11 26]))
path = radioprobe.saveCapture(struct('frames',{model}),tempdir);
cleanup = onCleanup(@() delete(path));
saved = jsondecode(fileread(path));
assert(strcmp(saved.frames{2}.value_hex,'4142'))
end

function expectFailure(board,operation,identifier)
try
    board.run(operation);
catch err
    assert(strcmp(err.identifier,identifier),err.message)
    return
end
error("radioprobe:UnexpectedSuccess","Expected failure for %s",operation)
end
