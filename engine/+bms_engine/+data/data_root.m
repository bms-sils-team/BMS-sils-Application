function root = data_root()
%DATA_ROOT Absolute path of the public data root (outside the repository, gitignored).
%   root = bms_engine.data.data_root()
%   Default: <repo>/../data, i.e. C:/Work/BMS_SILS/data for the standard checkout. The
%   environment variable BMS_SILS_DATA overrides the default when it is set and non-empty.
%   The path is returned as a string with forward slashes and no trailing separator.

env = string(getenv("BMS_SILS_DATA"));
if strlength(strtrim(env)) > 0
    root = strtrim(env);
else
    root = fullfile(bms_engine.repo_root(), "..", "data");
end
root = string(root);
root = strrep(root, "\", "/");
% collapse "<x>/../data" to its canonical form when the folder exists (keeps error messages readable)
d = dir(root);
if ~isempty(d)
    root = string(strrep(d(1).folder, "\", "/"));
end
root = regexprep(root, "/+$", "");
end
