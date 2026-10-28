function info = env_info()
%ENV_INFO MATLAB / toolbox / host facts for the run record (SUP.8 evidence).
v = ver;
names = string({v.Name});
versions = string({v.Version});
wanted = ["MATLAB", "Simulink", "Simscape", "Simscape Battery", "Simscape Electrical", ...
    "Simulink Coverage", "Simulink Test", "Embedded Coder", "MATLAB Coder"];
tb = struct();
for k = 1:numel(wanted)
    idx = find(names == wanted(k), 1);
    key = matlab.lang.makeValidName(wanted(k));
    if isempty(idx)
        tb.(key) = "not installed";
    else
        tb.(key) = versions(idx);
    end
end
info = struct();
info.matlab_release = string(version("-release"));
info.matlab_version = string(version);
info.toolboxes = tb;
info.host = string(getenv("COMPUTERNAME"));
info.os = string(computer("arch"));
try
    info.compiler = string(mex.getCompilerConfigurations("C", "Selected").Name);
catch
    info.compiler = "unknown";
end
info.captured_utc = string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'"));
end
