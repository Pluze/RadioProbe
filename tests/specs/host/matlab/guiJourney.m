function guiJourney(port)
% Exercise the USB GUI and verify each user-visible result.
fig = radioProbeGUI(port,"off");
cleanup = onCleanup(@() delete(fig));
grid = fig.Children;
view = findobj(grid,'Type','uitable');
assert(any(strcmp(view.Data(:,1),'Chip')))
for label = ["802.15.4 frames","BLE trend","Compare RF","Log changes","Scan Wi-Fi","Observe BLE (2 s)","Scan BLE details (4 s)","BLE packets (3 s)","RF energy (16 ch)","BLE 5 extended","Wi-Fi CSI","Peak watch","Wi-Fi activity","Start temperature sensor","Stop temperature sensor"]
    if label == "Observe BLE (2 s)"
        fig.Position(3:4) = [560 420];
        fig.SizeChangedFcn(fig,[]);
        drawnow
    end
    if label == "BLE packets (3 s)"
        fig.Position(3:4) = [940 660];
        fig.SizeChangedFcn(fig,[]);
        drawnow
    end
    button = findobj(grid,'Text',label);
    if label == "Log changes"
        stopper = timer('ExecutionMode','fixedSpacing','Period',1,'TimerFcn',@(~,~) stopAfterWindow(fig));
        guard = onCleanup(@() delete(stopper));
        start(stopper)
    end
    button.ButtonPushedFcn(button,[]);
    if label == "Log changes"
        stop(stopper)
        clear guard
    end
    assert(strcmp(button.Enable,'on'))
    status = findobj(grid,'Tag','operationStatus');
    assert(startsWith(string(status.Text),"Connected"),char(status.Text))
    assert(strcmp(findobj(grid,'Text','Save JSON').Enable,'on'))
    if label == "802.15.4 frames"
        assert(isequal(cell2mat(view.Data(:,1)).',11:26))
        exportapp(fig,'artifacts/gui-wpan.png')
        continue
    elseif label == "BLE trend"
        assert(isempty(view.Data) || size(view.Data,2) == 12)
        exportapp(fig,'artifacts/gui-trend.png')
        continue
    elseif label == "Compare RF" || label == "Log changes"
        assert(isequal(cell2mat(view.Data(:,1)).',2405:5:2480))
        if label == "Log changes"
            assert(isfile(status.Tooltip) && contains(status.Text,'Saved'))
            records = readlines(status.Tooltip,'EmptyLineRule','skip');
            assert(numel(records) >= 2 && jsondecode(records(1)).cycle == 1)
            exportapp(fig,'artifacts/gui-log.png')
        else
            exportapp(fig,'artifacts/gui-compare.png')
        end
        continue
    elseif label == "BLE 5 extended"
        assert(isempty(view.Data) || size(view.Data,2) == 8)
        exportapp(fig,'artifacts/gui-ext.png')
        continue
    elseif label == "Peak watch"
        scope = findobj(grid,'Tag','monitorAxes');
        curves = findobj(scope,'Type','line');
        assert(numel(curves) == 2 && all(isfinite(curves(1).YData)) && contains(status.Text,'1024'))
        exportapp(fig,'artifacts/gui-watch.png')
        continue
    elseif label == "Wi-Fi activity"
        scope = findobj(grid,'Tag','monitorAxes');
        bars = findobj(scope,'Type','bar');
        assert(numel(bars) == 3 && numel(bars(1).YData) == 11 && contains(status.Text,'management'))
        exportapp(fig,'artifacts/gui-activity.png')
        continue
    elseif label == "Wi-Fi CSI"
        assert(isequal(cell2mat(view.Data(:,1)).',repmat([1 6 11],1,4)))
        exportapp(fig,'artifacts/gui-csi.png')
        continue
    elseif label == "RF energy (16 ch)"
        image = findobj(grid,'Tag','energyMap');
        assert(isequal(size(image.CData),[32 16]) && all(isfinite(image.CData),'all'))
        assert(strcmp(view.Visible,'off'))
        exportapp(fig,'artifacts/gui-energy.png')
        continue
    elseif label == "BLE packets (3 s)"
        assert(contains(string(status.Text),'reports dropped'))
        assert(isempty(view.Data) || size(view.Data,2) == 7)
        exportapp(fig,'artifacts/gui-raw.png')
        continue
    end
    assert(~isempty(view.Data) && strcmp(view.Visible,'on'))
    switch label
        case "Scan Wi-Fi"
            assert(contains(string(view.Data{1,2}),["dBm","No access points found"]))
            exportapp(fig,'artifacts/gui-wifi.png')
        case "Observe BLE (2 s)"
            assert(contains(string(view.Data{1,2}),"devices"))
            exportapp(fig,'artifacts/gui-ble.png')
            assert(view.Position(4) >= 96 && view.Position(2) >= 25)
        case "Scan BLE details (4 s)"
            assert(strcmp(view.ColumnName{3},'RSSI (dBm)'))
            if ~strcmp(view.Data{1,2},'No BLE entries')
                assert(issorted(cell2mat(view.Data(:,3)),'descend'))
                assert(all(strlength(string(view.Data(:,1))) > 0))
            end
            exportapp(fig,'artifacts/gui-ble-details.png')
        otherwise
            if label == "Start temperature sensor"
                assert(strcmp(view.Data{1,1},'sensor.start'))
            else
                assert(strcmp(view.Data{1,1},'sensor.stop'))
            end
            assert(strcmp(view.Data{1,2},'Complete'))
    end
end
exportapp(fig,'artifacts/gui-stopped.png')
assert(any(serialportlist("available") == string(port)))
disp("GUI workflow passed")
end

function stopAfterWindow(fig)
button = findobj(fig,'Text','Stop log');
status = findobj(fig,'Tag','operationStatus');
if ~isempty(button) && startsWith(string(status.Text),"Window ")
    button.ButtonPushedFcn(button,[]);
end
end
