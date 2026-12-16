function matlabSourceCheck
% Check MATLAB shipping code and native GUI regression without opening hardware.
files = [dir('host/matlab/**/*.m'); dir('tests/**/*.m')];
for k = 1:numel(files)
    path = fullfile(files(k).folder,files(k).name);
    issues = checkcode(path,'-id');
    for n = 1:numel(issues)
        fprintf('%s:%d %s %s\n',path,issues(n).line,issues(n).id,issues(n).message);
    end
    assert(isempty(issues),'radioprobe:Codecheck','Code analysis reported issues in %s',path)
end
end
