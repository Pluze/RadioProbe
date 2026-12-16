function path = saveCapture(record,folder)
% Save one completed acquisition. Keep the firmware and acquisition metadata.
if ~isfolder(folder)
    mkdir(folder)
end
path = [tempname(folder) '.json'];
fid = fopen(path,'w','n','UTF-8');
if fid < 0
    error("radioprobe:Save","Cannot create capture")
end
cleanup = onCleanup(@() fclose(fid));
fprintf(fid,'%s\n',jsonencode(record));
end
