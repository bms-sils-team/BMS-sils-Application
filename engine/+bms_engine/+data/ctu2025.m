function rec = ctu2025(file_no, opts)
%CTU2025 Load one file of Klusonova et al. (2025), CTU Prague, Zenodo 17348838 (LG M50LT).
%   rec = bms_engine.data.ctu2025(file_no)
%   rec = bms_engine.data.ctu2025(2, DataRoot="D:/data")
%
%   Cross-check data only: the cell is an LG M50LT (5 Ah), not the M50T of the plant model.
%   The record holds nine CSV files VZ1_041_021_CVUT_D_000<k>_v1.csv; which file is which test
%   is taken from ReadMeFile_v1.txt ("List of files" section) and copied to
%   rec.source.description. As shipped:
%     0001  experimental cell charging (CC 1.6 A to 4.15 V, CV to 0.48 A, about 95 % SoC)
%     0002  experimental cell discharging under repeated WLTC current profiles to 3 V
%     0003  the WLTC current profile extracted from the experiment (1800 s, no voltage)
%     0004..0006  simulated voltage of the WLTC discharge (DFN, MP-DFN, MPM models)
%     0007..0009  simulated voltage of the charge (DFN, MP-DFN, MPM models)
%   Experimental columns: "Total Time" (hh:mm:ss.fff, does not start at 0 in file 0002),
%   "Voltage(V)(V)", "Current(A)(A)" with +charge / -discharge. Simulation columns are
%   "Time [s]" and "Voltage [V]"; the profile file has "Time (s)" and "Current(A)(A)".
%
%   file_no : 1..9
%   opts.DataRoot  folder that holds zenodo_17348838/ (default bms_engine.data.data_root())
%   opts.File      explicit CSV path (overrides DataRoot and file_no); ReadMe is looked up next to it
%   opts.Hash      compute the SHA-256 of the file (default true)
%
%   rec fields (identification record shape, column vectors of length rec.n):
%     t       time [s] from 0 at the first sample (day roll-over of the clock handled)
%     i       current [A], +charge / -discharge (NaN column when the file has no current)
%     v       terminal voltage [V] (NaN column when the file has no voltage)
%     temp_c  NaN column (the record has no temperature channel)
%     kind    "cc_charge" | "wltc_discharge" | "wltc_profile" | "sim_wltc_discharge" | "sim_charge" | "unknown"
%     model   simulation model name for the sim_* kinds ("DFN", "MP-DFN", "MPM"), "" otherwise
%     is_experimental, n, file, sha256, t0_raw_s, columns, source (doi, licence, cell, description)

arguments
    file_no (1, 1) double {mustBeInteger, mustBeInRange(file_no, 1, 9)} = 2
    opts.DataRoot string = ""
    opts.File string = ""
    opts.Hash (1, 1) logical = true
end

if strlength(opts.File) > 0
    file = string(opts.File);
else
    root = opts.DataRoot;
    if strlength(root) == 0
        root = bms_engine.data.data_root();
    end
    file = fullfile(root, "zenodo_17348838", sprintf("VZ1_041_021_CVUT_D_%04d_v1.csv", file_no));
end
assert(isfile(file), "ctu2025: file not found: %s", file);
[folder, base, ext] = fileparts(file);
readme = fullfile(folder, "ReadMeFile_v1.txt");

% ---- read the table (header on the first line)
io = detectImportOptions(file, "FileType", "text", "Delimiter", ",", "VariableNamingRule", "preserve", "ReadVariableNames", true);
names = string(io.VariableNames);
c_time = first_match(names, "Time");
c_volt = first_match(names, "Voltage");
c_cur = first_match(names, "Current");
assert(c_time ~= "", "ctu2025: no time column in %s (header: %s)", file, strjoin(names, ", "));
is_clock = false;
if any(strcmpi(io.VariableTypes(names == c_time), {"datetime", "duration", "char", "string"})) || contains(c_time, "Total", "IgnoreCase", true)
    io = setvartype(io, c_time, "string");
    is_clock = true;
end
tbl = readtable(file, io);

if is_clock
    t_raw = parse_clock(string(tbl.(c_time)));
else
    t_raw = double(tbl.(c_time));
end
n = numel(t_raw);
v = nan(n, 1);
if c_volt ~= ""
    v = double(tbl.(c_volt));
end
i = nan(n, 1);
if c_cur ~= ""
    i = double(tbl.(c_cur));
end

% ---- day roll-over of the hh:mm:ss clock, then time from 0
if is_clock
    dt = diff(t_raw);
    wrap = find(dt < -43200);
    for w = wrap'
        t_raw(w + 1:end) = t_raw(w + 1:end) + 86400;
    end
end
t = t_raw - t_raw(1);
assert(all(diff(t) >= 0), "ctu2025: time is not monotone in %s", file);

% ---- which test is this file (from the ReadMe) and the sign check
[description, readme_found] = describe_from_readme(readme, base + ext);
[kind, model] = classify(file_no, description, c_volt ~= "", c_cur ~= "");
is_experimental = startsWith(kind, "cc_") || kind == "wltc_discharge";
if c_cur ~= "" && c_volt ~= "" && any(abs(i) > 0.05)
    ah = trapz(t, i) / 3600;                  % + when net charge
    dv = v(end) - v(1);
    assert(sign(ah) == sign(dv), "ctu2025: net %.3f Ah with voltage change %.3f V in %s: sign convention is not +charge", ah, dv, file);
end

sha = "";
if opts.Hash
    sha = bms_engine.sha256_files(file);
end

rec = struct();
rec.t = t(:); rec.i = i(:); rec.v = v(:); rec.temp_c = nan(n, 1);
rec.kind = kind;
rec.model = model;
rec.is_experimental = is_experimental;
rec.n = n;
rec.file = string(file);
rec.sha256 = sha;
rec.t0_raw_s = t_raw(1);
rec.columns = struct("time", c_time, "voltage", c_volt, "current", c_cur, "time_is_clock", is_clock);
rec.source = struct( ...
    "dataset", "Klusonova et al. 2025, LG M50LT CC-CV charge and WLTC discharge (CTU Prague)", ...
    "doi", "10.5281/zenodo.17348838", ...
    "url", "https://zenodo.org/records/17348838", ...
    "licence", "CC BY 4.0", ...
    "cell", "LG M50LT (5 Ah, not M50T)", ...
    "file_no", file_no, ...
    "description", description, ...
    "readme", string(readme), ...
    "readme_found", readme_found, ...
    "cite", "Klusonova N. et al. (2025). Monatsh. Chem. 157, 869-876. https://doi.org/10.1007/s00706-025-03422-5", ...
    "sign_convention", "+charge / -discharge as exported", ...
    "role", "cross-check-only");
end

% -------------------------------------------------------------------------------------------
function name = first_match(names, word)
name = "";
m = find(contains(names, word, "IgnoreCase", true), 1);
if ~isempty(m)
    name = names(m);
end
end

function s = parse_clock(txt)
% "hh:mm:ss.fff" (hours may exceed 23) -> seconds; also accepts "d.hh:mm:ss" and plain numbers
txt = strtrim(txt);
s = nan(numel(txt), 1);
for k = 1:numel(txt)
    parts = split(txt(k), ":");
    if numel(parts) == 1
        s(k) = str2double(parts);
        continue;
    end
    hh = parts(1);
    days = 0;
    if contains(hh, ".")
        dh = split(hh, ".");
        days = str2double(dh(1));
        hh = dh(2);
    end
    vals = str2double([hh; parts(2:end)]);
    assert(all(~isnan(vals)) && numel(vals) == 3, "ctu2025: cannot parse time '%s'", txt(k));
    s(k) = days * 86400 + vals(1) * 3600 + vals(2) * 60 + vals(3);
end
end

function [desc, found] = describe_from_readme(readme, filename)
desc = "";
found = false;
if ~isfile(readme)
    return;
end
txt = string(fileread(readme));
lines = splitlines(txt);
stem = erase(filename, ".csv");
m = find(contains(lines, stem, "IgnoreCase", true), 1);
if isempty(m)
    return;
end
found = true;
line = strtrim(lines(m));
d = regexp(line, "-\s*(.*)$", "tokens", "once");
if ~isempty(d)
    desc = strtrim(string(d{1}));
else
    desc = line;
end
% the group header above the entry says whether it is experimental or a simulation
for k = m - 1:-1:1
    h = strtrim(lines(k));
    if startsWith(h, "*")
        desc = desc + " [" + strtrim(erase(h, "*")) + "]";
        break;
    end
    if h == "" && k < m - 1
        break;
    end
end
end

function [kind, model] = classify(file_no, desc, has_v, has_i)
d = lower(desc);
model = "";
if contains(d, "mp-dfn")
    model = "MP-DFN";
elseif contains(d, "dfn")
    model = "DFN";
elseif contains(d, "mpm")
    model = "MPM";
end
if contains(d, "simulation") || model ~= ""
    if contains(d, "charging") && ~contains(d, "discharging")
        kind = "sim_charge";
    else
        kind = "sim_wltc_discharge";
    end
elseif contains(d, "cell charging")
    kind = "cc_charge";
elseif contains(d, "cell discharging")
    kind = "wltc_discharge";
elseif contains(d, "wltc current profile") || (has_i && ~has_v)
    kind = "wltc_profile";
elseif contains(d, "wltc")
    kind = "wltc_discharge";
elseif desc == ""
    % no ReadMe: fall back on the published file order
    kinds = ["cc_charge", "wltc_discharge", "wltc_profile", "sim_wltc_discharge", "sim_wltc_discharge", ...
        "sim_wltc_discharge", "sim_charge", "sim_charge", "sim_charge"];
    models = ["", "", "", "DFN", "MP-DFN", "MPM", "DFN", "MP-DFN", "MPM"];
    kind = kinds(file_no);
    model = models(file_no);
else
    kind = "unknown";
end
end
