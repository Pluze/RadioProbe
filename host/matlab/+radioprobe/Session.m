classdef (Abstract) Session < handle
    % Correlate one bounded request with ordered replies on a native transport.
    methods (Abstract)
        id = send(obj,operation,params)
        frame = receive(obj,timeout)
    end
    methods
        function frames = run(obj,operation,onSample,params)
            % Run a bounded operation and return its ordered frames as a cell array.
            if nargin < 3
                onSample = [];
            end
            if nargin < 4
                params = struct();
            end
            budget = 15;
            frames = cell(1,16);
            count = 0;
            control = any(strcmp(operation,{'system.info','job.cancel','sdr.freeze'}));
            expected = inf;
            switch string(operation)
                case {"rf.energy","rf.watch"}
                    expected = 32;
                case {"wifi.check","wifi.path"}
                    if ~isfield(params,'samples')
                        error("radioprobe:Samples","Active Wi-Fi measurements require a sample count")
                    end
                    validateattributes(params.samples,{'numeric'},{'scalar','integer','>=',1,'<=',240})
                    expected = double(params.samples);
                    budget = 20 + 4*expected;
                case "wifi.sense"
                    expected = 360;
                    budget = 100;
                case "wifi.csi"
                    expected = 12;
                case "wifi.activity"
                    expected = 22;
                case "wpan.frames"
                    expected = 16;
                case {"ble.observe","gatt.read"}
                    expected = 1;
                case {"sensor.start","sensor.stop","sensor.burst"}
                    expected = 0;
            end
            id = obj.send(operation,params);
            started = tic;
            while true
                frame = obj.receive(budget-toc(started));
                if ~isequal(frame.id,id) || ~isnumeric(frame.id)
                    continue
                end
                if strcmp(frame.type,'error') || (isfield(frame,'status') && strcmp(frame.status,'error'))
                    error("radioprobe:Operation","%s",jsonencode(frame))
                end
                if strcmp(frame.type,'done') && (~isfield(frame,'status') || ~strcmp(frame.status,'complete'))
                    error("radioprobe:Incomplete","Job status: %s",frame.status)
                end
                if control
                    if ~strcmp(frame.type,'result')
                        error("radioprobe:Order","Unexpected control reply")
                    end
                    if strcmp(operation,'system.info') && (~isfield(frame,'protocol') || ...
                            ~isnumeric(frame.protocol) || ~isequal(frame.protocol,1))
                        error("radioprobe:Protocol","Unsupported RadioProbe protocol")
                    end
                elseif count == 0
                    if ~strcmp(frame.type,'accepted')
                        error("radioprobe:Order","Missing acceptance")
                    end
                elseif strcmp(frame.type,'sample')
                    if ~isfield(frame,'seq') || ~isnumeric(frame.seq) || ...
                            ~isequal(frame.seq,count-1) || count > expected
                        error("radioprobe:Order","Invalid sample sequence")
                    end
                    if strcmp(operation,'wifi.path')
                        if ~isfield(frame,'gateway_ms') || ~isfield(frame,'gateway_lead_ms')
                            error("radioprobe:Gateway","Missing gateway measurement")
                        end
                        ms = frame.gateway_ms;
                        lead = frame.gateway_lead_ms;
                        if ~isnumeric(lead) || ~isscalar(lead) || ~isfinite(lead) || lead < 0 || ...
                                fix(lead) ~= lead || ~isnumeric(ms) || (~isempty(ms) && ...
                                (~isscalar(ms) || ~isfinite(ms) || ms < -1 || ms > lead || fix(ms) ~= ms))
                            error("radioprobe:Gateway","Invalid gateway measurement")
                        end
                    end
                    if strcmp(operation,'wifi.list')
                        raw = frame.ssid_hex;
                        if ~ischar(raw) || (~isempty(raw) && isempty(regexp(raw,'^([0-9a-f]{2}){1,32}$','once'))) || ...
                                ~isnumeric(frame.auth_mode) || ~isscalar(frame.auth_mode) || ...
                                ~isfinite(frame.auth_mode) || frame.auth_mode < 0 || fix(frame.auth_mode) ~= frame.auth_mode || ...
                                ~islogical(frame.open) || ~isequal(frame.open,frame.auth_mode == 0)
                            error("radioprobe:Network","Invalid network description")
                        end
                        frame.ssid = '';
                        if ~isempty(raw)
                            octets = uint8(hex2dec(reshape(raw,2,[]).'));
                            frame.ssid = native2unicode(octets.','UTF-8');
                        end
                    end
                elseif strcmp(frame.type,'done')
                    if isfinite(expected) && count-1 ~= expected
                        error("radioprobe:Incomplete","Incomplete sample count")
                    end
                else
                    error("radioprobe:Order","Invalid radio reply order")
                end
                if ~isempty(onSample) && strcmp(frame.type,'sample')
                    onSample(frame);
                end
                count = count + 1;
                if count > numel(frames)
                    frames{2*numel(frames)} = [];
                end
                frames{count} = frame;
                if any(strcmp(frame.type,{'result','done'}))
                    frames = frames(1:count);
                    return
                end
            end
        end
    end
end
