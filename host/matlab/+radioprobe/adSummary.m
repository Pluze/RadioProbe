function label = adSummary(hex)
% Summarize a complete GAP report. Never interpret its bytes as commands.
data = uint8(sscanf(hex,'%2x').');
parts = strings(1,numel(data));
count = 0;
i = 1;
while i <= numel(data)
    n = double(data(i));
    if n == 0
        break
    end
    if i+n > numel(data)
        count = count + 1; parts(count) = "Truncated";
        break
    end
    kind = double(data(i+1));
    raw = data(i+2:i+n);
    if ismember(kind,[8 9])
        name = regexprep(native2unicode(raw,'UTF-8'),'[[:cntrl:]]',' ');
        count = count + 1; parts(count) = string(name);
    elseif kind == 255 && numel(raw) >= 2
        id = double(raw(1)) + 256*double(raw(2));
        count = count + 1; parts(count) = "ID " + string(id);
    elseif ismember(kind,[2 3 22])
        for k = 1:2:numel(raw)-1
            count = count + 1; parts(count) = string(sprintf('%02X%02X',raw(k+1),raw(k)));
            if kind == 22
                break
            end
        end
    end
    i = i + n + 1;
end
label = char(strjoin(parts(1:count)," / "));
end
