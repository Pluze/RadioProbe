function guiUnavailable
% A missing port must yield a recoverable status and no measurement.
fig = radioProbeGUI("RadioProbeUnavailableTestPort","off");
cleanup = onCleanup(@() delete(fig));
status = findobj(fig,'Tag','operationStatus');
assert(startsWith(string(status.Text),"Operation failed"),char(status.Text))
view = findobj(fig,'Type','uitable');
assert(isempty(view.Data))
button = findobj(fig,'Text','Scan Wi-Fi');
assert(strcmp(button.Enable,'on'))
sensor = findobj(fig,'Text','Start temperature sensor');
view.Data = {'Wi-Fi','Prior measurement',1};
if ~isfolder('artifacts')
    mkdir('artifacts')
end
for dimensions = [560 420; 740 460; 460 420; 940 660; 790 420; 560 420].'
    fig.Position(3:4) = dimensions.';
    fig.SizeChangedFcn(fig,[]);
    % Hidden figures can retain stale control bounds until rendered.
    exportapp(fig,'artifacts/gui-resize.png')
    assert(view.Position(2) >= 25 && sum(view.Position([2 4])) <= fig.Position(4))
    assert(view.Position(4) >= 96 && sensor.Position(3) >= 150)
    assert(button.Position(4) >= 24 && sensor.Layout.Row > button.Layout.Row)
    assert(strcmp(view.Data{1,2},'Prior measurement'))
end
button.ButtonPushedFcn(button,[]);
assert(startsWith(string(status.Text),"Operation failed"),char(status.Text))
assert(isempty(view.Data))
exportapp(fig,'artifacts/gui-unavailable.png')
end
