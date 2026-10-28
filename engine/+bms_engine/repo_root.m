function root = repo_root()
%REPO_ROOT Absolute path of the bms_sils repository (two levels above +bms_engine).
root = string(fileparts(fileparts(fileparts(mfilename("fullpath")))));
end
