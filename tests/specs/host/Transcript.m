classdef Transcript < radioprobe.Session
    properties (Access = private)
        Frames
        Next = 1
    end
    methods
        function obj = Transcript
            obj.Frames = jsondecode(fileread('tests/specs/host/frames.json'));
        end
        function id = send(obj,~,~)
            id = obj.Next;
            obj.Next = id + 1;
        end
        function frame = receive(obj,~)
            frame = obj.Frames{1};
            obj.Frames(1) = [];
        end
    end
end
