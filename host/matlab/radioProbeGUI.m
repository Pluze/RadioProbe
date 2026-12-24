function fig = radioProbeGUI(port,visibility)
% Launch the interactive RadioProbe USB console.
if nargin < 2
    visibility = "on";
end
if nargin == 0
    ports = serialportlist("available");
    ports = ports(contains(ports,"usbmodem"));
    if numel(ports) ~= 1
        error("radioprobe:Port","Provide the RadioProbe serial port explicitly.")
    end
    port = ports(1);
end
fig = uifigure('AutoResizeChildren','off','Visible',visibility,'Name','RadioProbe · 2.4 GHz','Position',[140 120 1080 670]);
navy = [0.055 0.095 0.145];
amber = [1 .69 .23];
paper = [.94 .96 .98];
layout = uigridlayout(fig,[5 4],'BackgroundColor',navy);
layout.RowHeight = {38,24,'1x',0,30};
layout.ColumnWidth = {205,'1x',112,118};
layout.Scrollable = 'on';
layout.Padding = [16 12 16 12];
title = uilabel(layout,'Text','RadioProbe','FontSize',25,'FontWeight','bold','FontColor',amber);
title.Layout.Row = 1;
title.Layout.Column = 1;
heading = uilabel(layout,'Text','2.4 GHz   /   Wireless tools','FontColor','white','FontSize',17,'FontWeight','bold');
heading.Layout.Column = 2;
heading.Layout.Row = 1;
check = uibutton(layout,'Text','Reconnect','ButtonPushedFcn',@(~,~) execute("system.info"));
check.Layout.Row = 1;
check.Layout.Column = 3;
saveButton = uibutton(layout,'Text','Save JSON','BackgroundColor',amber,'Enable','off','ButtonPushedFcn',@(~,~) saveLast());
saveButton.Layout.Row = 1;
saveButton.Layout.Column = 4;
device = uilabel(layout,'Text',char(port),'FontColor',[.71 .81 .90]);
device.Layout.Column = [1 4];
device.Layout.Row = 2;
tools = uigridlayout(layout,[16 1],'Padding',[0 0 0 0],'RowSpacing',4,'BackgroundColor',navy);
tools.Layout.Row = 3;
tools.Layout.Column = 1;
ops = ["rf.energy","rf.watch","rf.compare","rf.log","wpan.frames","ble.trend","wifi.activity","wifi.scan","wifi.csi","ble.ext","ble.scan","ble.raw","ble.observe","gatt.read","sensor.start","sensor.stop"];
labels = ["RF energy (16 ch)","Peak watch","Compare RF","Log changes","802.15.4 frames","BLE trend","Wi-Fi activity","Scan Wi-Fi","Wi-Fi CSI","BLE 5 extended","Scan BLE details (4 s)", ...
    "BLE packets (3 s)","Observe BLE (2 s)","GATT read","Start temperature sensor","Stop temperature sensor"];
record = [];
stopping = false;
captureFolder = fullfile(fileparts(fileparts(fileparts(mfilename('fullpath')))),'artifacts','captures');
buttons = gobjects(1,numel(ops));
for k = 1:numel(ops)
    op = ops(k);
    buttons(k) = uibutton(tools,'Text',labels(k),'ButtonPushedFcn',@(~,~) execute(op), ...
        'BackgroundColor',[.14 .21 .29],'FontColor',paper);
end
chart = uipanel(layout,'Visible','off','BorderType','none','Tag','energyPanel');
chart.Layout.Row = 3;
chart.Layout.Column = [1 4];
plotGrid = uigridlayout(chart,[1 1],'Padding',[0 0 0 0]);
ax = uiaxes(plotGrid);
values = nan(32,16);
heat = imagesc(ax,2405:5:2480,1:32,values,[-100 -30]);
heat.Tag = 'energyMap';
heat.AlphaData = isfinite(values);
ax.Color = [0.93 0.94 0.96];
ax.XTick = 2405:5:2480;
ax.YTick = [1 4:4:32];
ax.YDir = 'reverse';
ax.Toolbar.Visible = 'off';
colormap(ax,parula(256))
scale = colorbar(ax);
scale.Label.String = 'Energy (dBm)';
xlabel(ax,'Channel center (MHz)')
ylabel(ax,'Sweep')

monitor = uipanel(layout,'Visible','off','BorderType','none');
monitorGrid = uigridlayout(monitor,[1 1]);
scope = uiaxes(monitorGrid,'Tag','monitorAxes');
scope.Toolbar.Visible = 'off';
scope.XGrid = 'on';
scope.YGrid = 'on';
trace = nan(32,2);
lowLine = [];
highLine = [];
results = uitable(layout,'ColumnName',{'Operation','Observation','Board uptime (ms)'},'ColumnWidth',{110,'1x',145});
results.Layout.Column = [1 4];
status = uilabel(layout,'FontColor',paper,'Tag','operationStatus','Text','Connecting…');
status.Layout.Column = [1 4];
fig.SizeChangedFcn = @(~,~) resizePanel();
resizePanel();
execute("system.info");
fprintf('RadioProbe GUI: %s\n',status.Text);
if nargout == 0
    waitfor(fig)
end

    function resizePanel()
        width = fig.Position(3);
        height = fig.Position(4);
        sidebarHeight = 24*numel(ops) + 4*(numel(ops)-1);
        wideOverhead = 2*12 + 4*10 + 38 + 24 + 30;
        compact = width < 790 || height < sidebarHeight + wideOverhead;
        status.Layout.Row = 5;
        if compact
            % Keep the longer BLE and sensor labels in pairs at medium widths.
            fourAcross = 0;
            if width >= 720
                fourAcross = numel(ops);
            elseif width >= 520
                fourAcross = 8;
            end
            rows = fourAcross/4 + (numel(ops)-fourAcross)/2;
            layout.Padding = [12 7 12 7];
            layout.RowSpacing = 6;
            available = height - (2*7 + 4*6 + 34 + 20 + 25);
            % Reserve space for actual rows beneath the table header.
            if available < 32*rows - 4 + 96
                tools.RowSpacing = 2;
                controlsHeight = 26*rows - 2;
            else
                tools.RowSpacing = 4;
                controlsHeight = 32*rows - 4;
            end
            viewHeight = max(96,available - controlsHeight);
            layout.RowHeight = {34,20,controlsHeight,viewHeight,25};
            layout.ColumnWidth = {142,'1x',100,100};
            tools.Layout.Column = [1 4];
            tools.ColumnWidth = repmat({'1x'},1,4);
            tools.ColumnSpacing = 6;
            ax.XTick = 2405:10:2480;
            results.Layout.Row = 4;
            results.Layout.Column = [1 4];
            heading.Visible = 'off';
        else
            layout.Padding = [16 12 16 12];
            layout.RowSpacing = 10;
            rows = numel(ops);
            tools.RowSpacing = 4;
            layout.RowHeight = {38,24,'1x',0,30};
            layout.ColumnWidth = {205,'1x',112,118};
            tools.Layout.Column = 1;
            ax.XTick = 2405:5:2480;
            results.Layout.Row = 3;
            results.Layout.Column = [2 4];
            heading.Visible = 'on';
        end
        tools.RowHeight = repmat({'1x'},1,rows);
        for index = 1:numel(buttons)
            if ~compact
                buttons(index).Layout.Row = index;
                buttons(index).Layout.Column = 1;
            elseif index <= fourAcross
                buttons(index).Layout.Row = ceil(index/4);
                buttons(index).Layout.Column = 1 + mod(index-1,4);
            else
                buttons(index).Layout.Row = fourAcross/4 + ceil((index-fourAcross)/2);
                buttons(index).Layout.Column = [1 2] + 2*mod(index-1,2);
            end
        end
        if ~compact
            tools.ColumnWidth = {'1x'};
        end
        monitor.Layout.Row = results.Layout.Row;
        monitor.Layout.Column = results.Layout.Column;
        chart.Layout.Row = results.Layout.Row;
        chart.Layout.Column = results.Layout.Column;
    end

    function saveLast()
        if isempty(record)
            return
        end
        try
            path = radioprobe.saveCapture(record,captureFolder);
            status.Text = "Saved " + string(path);
            status.Tooltip = path;
        catch err
            status.Text = "Save failed";
            status.Tooltip = err.message;
        end
    end

    function plotWatch(frame)
        if ~isvalid(fig)
            return
        end
        n = frame.seq+1;
        if n < 1 || n > 32 || frame.samples ~= 32 || frame.threshold_dbm ~= -75
            error("radioprobe:Watch","Invalid watch window")
        end
        trace(n,:) = [frame.min_dbm frame.peak_dbm];
        lowLine.YData = trace(:,1);
        highLine.YData = trace(:,2);
        scope.Title.String = sprintf('%d MHz   /   Channel %d   /   Search peak %d dBm', ...
            frame.center_mhz,frame.channel,frame.search_dbm);
        status.Text = sprintf('Monitoring   %d / 32 windows   |   Peak %d dBm',n,frame.peak_dbm);
        drawnow limitrate
    end

    function plotSweep(frame)
        if ~isvalid(fig)
            return
        end
        if frame.seq < 0 || frame.seq >= 32 || frame.first_channel ~= 11 || ...
                numel(frame.power_dbm) ~= 16 || frame.dwell_us ~= 2048
            error("radioprobe:Energy","Invalid energy sweep")
        end
        values(frame.seq+1,:) = frame.power_dbm(:).';
        heat.CData = values;
        heat.AlphaData = isfinite(values);
        status.Text = sprintf('Measuring RF energy   %d / 32 sweeps',frame.seq+1);
        drawnow limitrate

    end

    function stopLog()
        stopping = true;
        check.Enable = 'off';
        status.Text = 'Finishing current window...';
    end

    function runMonitor(board,info,operation)
        if ~any(strcmp("rf.energy",info.capabilities))
            error("radioprobe:Unsupported","Energy monitoring unavailable")
        end
        logging = operation == "rf.log";
        stopping = false;
        path = '';
        if logging
            if ~isfolder(captureFolder)
                mkdir(captureFolder)
            end
            path = [tempname(captureFolder) '.jsonl'];
            check.Text = 'Stop log';
            check.ButtonPushedFcn = @(~,~) stopLog();
            check.Enable = 'on';
        end
        results.ColumnName = {'MHz','Base dBm','Now dBm','Shift dB','Hits / 32','Change'};
        results.ColumnWidth = {72,92,92,88,95,'1x'};
        started = tic;
        cycle = 0;
        while isvalid(fig)
            cycle = cycle+1;
            current = radioprobe.fingerprint(board.run("rf.energy"));
            if ~isvalid(fig)
                return
            end
            state = board.run("system.info");
            if state{1}.boot ~= info.boot || ~strcmp(state{1}.elf_sha256,info.elf_sha256)
                error("radioprobe:Restart","Board restarted during monitoring")
            end
            if cycle == 1
                base = current;
            end
            row = radioprobe.compareRF(base,current);
            row.cycle = cycle;
            row.boot = info.boot;
            row.elf_sha256 = info.elf_sha256;
            if logging
                radioprobe.appendRF(path,row)
            end
            displayRows = num2cell([(2405:5:2480).' base.median_dbm.' current.median_dbm.' ...
                row.delta_db.' current.hits.']);
            displayRows(:,6) = repmat({'-'},16,1);
            for ch = row.changed_channels(:).'
                displayRows{ch-10,6} = 'Changed';
            end
            results.Data = displayRows;
            status.Text = sprintf('Window %d | %d changed channels | %.0f s',cycle,numel(row.changed_channels),toc(started));
            drawnow
            if (~logging && cycle >= 2) || (logging && (stopping || toc(started) >= 3600))
                break
            end
        end
        if ~isvalid(fig)
            return
        end
        record = struct('operation',operation,'info',info,'baseline',base,'latest',row,'log_path',path);
        status.Text = "Connected | " + string(status.Text);
        if logging
            [~,name,ext] = fileparts(path);
            status.Text = status.Text + " | Saved " + string(name) + string(ext);
            status.Tooltip = path;
        end
        saveButton.Enable = 'on';
    end

    function restoreControls()
        if isvalid(fig)
            check.Text = 'Reconnect';
            check.ButtonPushedFcn = @(~,~) execute("system.info");
            check.Enable = 'on';
            set(buttons,'Enable','on');
        end
    end

    function execute(operation)
        params = struct();
        if operation == "gatt.read"
            answer = inputdlg({'Tag from BLE 5 extended (your device only)','Profile: model or fixture'}, ...
                'Read one public value',1,{'','model'});
            if isempty(answer)
                return
            end
            params = struct('tag',lower(strtrim(answer{1})),'profile',lower(strtrim(answer{2})));
        end
        record = [];
        saveButton.Enable = 'off';
        check.Enable = 'off';
        set(buttons,'Enable','off','BackgroundColor',[.14 .21 .29],'FontColor',paper);
        if operation == "system.info"
            heading.Text = '2.4 GHz   /   Wireless tools';
        else
            heading.Text = labels(ops == operation);
            set(buttons(ops == operation),'BackgroundColor',amber,'FontColor',navy)
        end
        status.Tooltip = "";
        status.Text = "Running " + operation;
        results.Data = {};
        chart.Visible = 'off';
        monitor.Visible = 'off';
        results.Visible = 'on';
        if operation == "rf.energy"
            results.Visible = 'off';
            values(:) = nan;
            heat.AlphaData = isfinite(values);
            chart.Visible = 'on';
        elseif any(operation == ["rf.watch","wifi.activity"])
            results.Visible = 'off';
            monitor.Visible = 'on';
            legend(scope,'off')
            cla(scope,'reset')
            scope.Tag = 'monitorAxes';
            hold(scope,'on')
            grid(scope,'on')
            if operation == "rf.watch"
                trace(:) = nan;
                lowLine = plot(scope,1:32,trace(:,1),'-','Color',[.12 .48 .65],'LineWidth',1.6);
                highLine = plot(scope,1:32,trace(:,2),'-o','Color',[.90 .38 .06],'LineWidth',2);
                yline(scope,-75,'--','-75 dBm');
                hold(scope,'off')
                xlim(scope,[1 32])
                ylim(scope,[-128 0])
                xlabel(scope,'Window (32 measurements each)')
                ylabel(scope,'Detected energy (dBm)')
                legend(scope,{'Minimum','Peak'},'Location','northwest')
                scope.Title.String = 'Searching 16 channels...';
            else
                scope.Title.String = 'Listening on Wi-Fi channels 1 to 11...';
            end
        elseif operation == "ble.trend"
            results.ColumnName = {'Tag','Reports','Gap ms','SD ms','1 s','2 s','3 s','4 s','5 s','6 s','7 s','8 s'};
            results.ColumnWidth = [{116,65,69,68},repmat({48},1,8)];
        elseif operation == "wpan.frames"
            results.ColumnName = {'Ch','Total','Beacon','Data','ACK','Cmd','Other','Peak dBm','LQI'};
            results.ColumnWidth = {48,60,74,60,60,60,60,90,'1x'};
        elseif operation == "ble.ext"
            results.ColumnName = {'Tag','Peak dBm','Format','PHY','Link','Reports','AD summary','Data hex'};
            results.ColumnWidth = {115,75,82,75,75,70,178,320};
        elseif operation == "wifi.csi"
            results.ColumnName = {'Channel','Frames','RSSI dBm','Pairs','RMS by coefficient group'};
            results.ColumnWidth = {75,70,90,70,'1x'};
        elseif operation == "ble.raw"
            results.ColumnName = {'Tag','Peak dBm','Reports','First ms','Last ms','Adv hex','Response hex'};
            results.ColumnWidth = {120,80,76,90,90,320,320};
        elseif operation == "ble.scan"
            results.ColumnName = {'Name or tag','ID / service','RSSI (dBm)'};
            results.ColumnWidth = {'1x',160,100};
        else
            results.ColumnName = {'Operation','Observation','Board uptime (ms)'};
            results.ColumnWidth = {110,'1x',145};
        end
        drawnow
        if ~isvalid(fig)
            return
        end
        try
            board = radioprobe.Device(port);
            frames = board.run("system.info");
            info = frames{end};
            device.Text = sprintf('%s    ·    Firmware %s    ·    Protocol %d',port,info.firmware,info.protocol);
            if any(operation == ["rf.compare","rf.log"])
                runMonitor(board,info,operation)
                restoreControls()
                return
            end
            if operation ~= "system.info"
                if ~any(strcmp(operation,info.capabilities))
                    error("radioprobe:Unsupported","Operation unavailable on this firmware")
                end
                if operation == "rf.energy"
                    frames = board.run(operation,@plotSweep);
                    if ~isvalid(fig)
                        return
                    end
                    if any(~isfinite(values),'all') || numel(frames) ~= 34
                        error("radioprobe:Energy","Incomplete energy sweep")
                    end
                else
                    if operation == "rf.watch"
                        frames = board.run(operation,@plotWatch);
                        if ~isvalid(fig)
                            return
                        end
                        if numel(frames) ~= 34 || any(~isfinite(trace),'all')
                            error("radioprobe:Watch","Incomplete peak watch")
                        end
                    else
                        frames = board.run(operation,[],params);
                    end
                end
            end
            if any(operation == ["rf.watch","wifi.activity"])
                samples = [frames{2:end-1}];
                if operation == "wifi.activity"
                    if ~isequal([samples.channel],repmat(1:11,1,2))
                        error("radioprobe:Activity","Incomplete channel survey")
                    end
                    bins = [[samples.mgmt].' [samples.ctrl].' [samples.data].'];
                    totals = bins(1:11,:)+bins(12:end,:);
                    bar(scope,1:11,totals,'stacked')
                    hold(scope,'off')
                    xlim(scope,[0.4 11.6])
                    scope.XTick = 1:11;
                    xlabel(scope,'Wi-Fi channel')
                    ylabel(scope,'Received frames')
                    scope.Title.String = 'Frame counts by channel   /   2 x 200 ms';
                    legend(scope,{'Management','Control','Data'},'Location','northeast')
                    grid(scope,'on')
                end
            end
            rows = cell(numel(frames),numel(results.ColumnName));
            count = 0;
            for idx = 1:numel(frames)
                f = frames{idx};
                if any(operation == ["rf.watch","wifi.activity"])
                    break
                end
                if operation == "ble.trend" && isfield(f,'peaks_dbm')
                    count = count+1;
                    bins = num2cell(f.peaks_dbm(:).');
                    bins(~isfinite(f.peaks_dbm(:).')) = {'-'};
                    timing = {'-','-'};
                    if isfield(f,'gap_ms') && ~isempty(f.gap_ms)
                        timing = {f.gap_ms,f.jitter_ms};
                    end
                    rows(count,:) = [{f.tag,f.reports},timing,bins];
                elseif operation == "wpan.frames" && isfield(f,'beacon')
                    count = count+1;
                    rows(count,:) = {f.channel,f.frames,f.beacon,f.data,f.ack,f.command,f.other,f.peak_dbm,f.mean_lqi};
                    if ~f.frames
                        rows(count,8:9) = {'-','-'};
                    end
                elseif operation == "ble.ext" && isfield(f,'tag')
                    count = count + 1;
                    format = "Extended";
                    if f.legacy
                        format = "Legacy";
                    end
                    link = "No";
                    if f.connectable
                        link = "Yes";
                    end
                    summary = 'Partial';
                    if f.data_status == 0
                        summary = radioprobe.adSummary(f.data_hex);
                    end
                    phy = {'-','1M','2M','Coded'};
                    radio = sprintf('%s / %s',phy{1+f.primary_phy},phy{1+f.secondary_phy});
                    rows(count,:) = {f.tag,f.peak_dbm,char(format),radio,char(link),f.reports,summary,f.data_hex};
                elseif operation == "wifi.csi" && isfield(f,'frames')
                    count = count + 1;
                    power = '-';
                    rms = 'No valid coefficients';
                    if f.frames > 0
                        power = sprintf('%.1f',f.mean_dbm);
                        rms = strtrim(sprintf('%.1f   ',f.rms));
                    end
                    rows(count,:) = {f.channel,f.frames,power,f.pairs,rms};
                elseif operation == "gatt.read" && isfield(f,'value_hex')
                    count = count + 1;
                    bytes = uint8(sscanf(f.value_hex,'%2x').');
                    value = regexprep(native2unicode(bytes,'UTF-8'),'[[:cntrl:]]',' ');
                    rows(count,:) = {f.tag,value,f.t_ms};
                elseif operation == "ble.raw" && isfield(f,'tag')
                    count = count + 1;
                    rows(count,:) = {f.tag,f.peak_dbm,f.reports,f.first_ms,f.last_ms,f.adv_hex,f.rsp_hex};
                elseif operation == "ble.scan" && isfield(f,'tag')
                    count = count + 1;
                    name = f.tag;
                    if ~isempty(f.name_hex)
                        raw = uint8(sscanf(f.name_hex,'%2x').');
                        name = regexprep(native2unicode(raw,'UTF-8'),'[[:cntrl:]]',' ');
                    end
                    hint = "Unknown";
                    if f.company_id >= 0
                        hint = "ID " + string(f.company_id);
                    end
                    services = string({f.service,f.service_data_uuid});
                    if f.company_id == 76 || any(startsWith(services,"0000fcb2-"))
                        hint = "Apple";
                    elseif f.company_id == 6
                        hint = "Microsoft";
                    elseif any(startsWith(services,"0000fcf1-"))
                        hint = "Google service";
                    end
                    rows(count,:) = {name,char(hint),f.rssi_dbm};
                elseif isfield(f,'rssi_dbm')
                    count = count + 1;
                    rows(count,:) = {'Wi-Fi',sprintf('Channel %d     %d dBm',f.channel,f.rssi_dbm),f.t_ms};
                elseif isfield(f,'devices')
                    count = count + 1;
                    rows(count,:) = {'BLE',sprintf('Observed %d devices',f.devices),f.t_ms};
                end
            end
            rows = rows(1:count,:);
            if operation == "ble.scan" && count > 0
                rows = sortrows(rows,-3);
            end
            if any(operation == ["ble.raw","ble.ext","ble.trend"])
                if count > 0
                    results.Data = sortrows(rows,-2);
                end
            elseif ~any(operation == ["system.info","rf.energy","rf.watch","wifi.activity"])
                if isempty(rows)
                    note = "Complete";
                    if operation == "wifi.scan"
                        note = "No access points found";
                    elseif operation == "ble.scan"
                        note = "No BLE entries";
                    end
                    rows = {char(operation),char(note),''};
                end
                results.Data = rows;
            end
            status.Text = "Connected · " + operation + " complete";
            if operation == "ble.trend"
                status.Text = sprintf('Connected | %d tags | Peak dBm per second | %d omitted',count,frames{end}.dropped);
            elseif operation == "wpan.frames"
                if count ~= 16 || ~isequal(cell2mat(rows(:,1)).',11:26)
                    error("radioprobe:WPAN","Incomplete 802.15.4 survey")
                end
                status.Text = sprintf('Connected | 16 channels | %d received frames | 250 ms per channel',sum(cell2mat(rows(:,2))));
            elseif any(operation == ["ble.raw","ble.ext"])
                status.Text = sprintf('Connected · %d payloads · %d reports dropped',count,frames{end}.dropped);
            elseif operation == "rf.watch"
                status.Text = sprintf('Connected | %d MHz | Peak %d dBm | %.1f%% of 1024 samples at or above -75 dBm', ...
                    samples(1).center_mhz,max([samples.peak_dbm]),100*sum([samples.hits])/1024);
            elseif operation == "wifi.activity"
                status.Text = sprintf('Connected | %d frames | %d management | %d control | %d data', ...
                    sum([samples.frames]),sum([samples.mgmt]),sum([samples.ctrl]),sum([samples.data]));
            elseif operation == "wifi.csi"
                status.Text = sprintf('Connected · %d windows · %d CSI frames · channels 1, 6, 11',count,sum(cell2mat(rows(:,2))));
            elseif operation == "rf.energy"
                status.Text = sprintf('Connected · 32 sweeps · 2.048 ms/channel · peak %d dBm',max(values,[],'all'));
            end
            if operation ~= "system.info"
                record = struct('operation',operation,'info',info,'frames',{frames}, ...
                    'captured_utc',char(datetime('now','TimeZone','UTC','Format','yyyy-MM-dd HH:mm:ss')));
                saveButton.Enable = 'on';
            else
                results.Data = {'Board','XIAO ESP32-C6','';'Firmware',info.firmware,''; ...
                    'Heap',sprintf('%d bytes free',info.free_heap_bytes),''; ...
                    'Tools',sprintf('%d capabilities',numel(info.capabilities)),''};
                if isfield(info,'uptime_ms')
                    temp = 'Unavailable';
                    if ~isempty(info.die_c)
                        temp = sprintf('%.1f C',info.die_c);
                    end
                    results.Data = [results.Data; {'Chip',temp,info.uptime_ms; ...
                        'Boot',sprintf('%.0f (reason %d)',info.boot,info.reset_reason),''}];
                end
            end
        catch err
            if ~isvalid(fig)
                return
            end
            chart.Visible = 'off';
            monitor.Visible = 'off';
            results.Visible = 'on';
            device.Text = char(port);
            if startsWith(string(err.identifier),"radioprobe:")
                status.Text = "Operation failed · " + string(err.message);
            else
                status.Text = "Operation failed · Check the device and serial port, then retry.";
            end
            status.Tooltip = err.message;
        end
        restoreControls()
    end
end
