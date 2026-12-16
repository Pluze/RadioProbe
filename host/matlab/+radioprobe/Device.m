classdef Device < radioprobe.Session
    % Device owns one RadioProbe USB session. Clear the handle to release it.
    properties (Access = private)
        Port
        NextID = 1
    end
    methods
        function obj = Device(port)
            % Open the named USB serial port at 115200 baud.
            obj.Port = serialport(port,115200,'Timeout',2);
            configureTerminator(obj.Port,"LF");
            % Allow native USB CDC to settle before the first request.
            pause(0.25)
            flush(obj.Port,"input")
        end
        function id = send(obj,operation,params)
            % Send an operation and optional parameter struct. Return its request ID.
            arguments
                obj
                operation (1,1) string
                params (1,1) struct = struct()
            end
            id = obj.NextID;
            obj.NextID = id + 1;
            params.id = id;
            params.op = operation;
            payload = jsonencode(params);
            if numel(unicode2native(payload,'UTF-8')) > 255
                error("radioprobe:Length","Request exceeds 255 bytes")
            end
            writeline(obj.Port,payload);
        end
        function frame = receive(obj,timeout)
            % Read one reply struct. Timeout is seconds, default 12.
            if nargin < 2
                timeout = 12;
            end
            started = tic;
            while toc(started) < timeout
                if obj.Port.NumBytesAvailable == 0
                    pause(0.01);
                    continue
                end
                line = readline(obj.Port);
                if startsWith(strtrim(line),"{")
                    frame = jsondecode(line);
                    return
                end
            end
            error("radioprobe:Timeout","Device response timed out")
        end
    end
end
