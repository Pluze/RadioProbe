function appendRF(path,row)
% Close the file after each complete window so a stopped run remains usable.
fid = fopen(path,'a','n','UTF-8');
if fid < 0
    error("radioprobe:Log","Cannot open monitoring log")
end
cleanup = onCleanup(@() fclose(fid));
if fprintf(fid,'%s\n',jsonencode(row)) < 1 || ferror(fid) ~= ""
    error("radioprobe:Log","Cannot write monitoring log")
end
end
