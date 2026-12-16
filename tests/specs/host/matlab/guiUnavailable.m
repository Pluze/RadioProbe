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
fig.Position(3:4) = [560 420];
fig.SizeChangedFcn(fig,[]);
drawnow
sensor = findobj(fig,'Text','Start temperature sensor');
assert(sensor.Layout.Row > button.Layout.Row)
view.Data = {'Wi-Fi','Prior measurement',1};
button.ButtonPushedFcn(button,[]);
assert(startsWith(string(status.Text),"Operation failed"),char(status.Text))
assert(isempty(view.Data))
if ~isfolder('artifacts')
    mkdir('artifacts')
end
exportapp(fig,'artifacts/gui-unavailable.png')
end
