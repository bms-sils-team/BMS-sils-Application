function rec = chen2020(cell_no, opts)
%CHEN2020 Load one LG M50 constant-current test record of Chen et al. (2020), Zenodo 4032561.
%   rec = bms_engine.data.chen2020(cell_no)
%   rec = bms_engine.data.chen2020(3, DataRoot="D:/data")
%
%   Cross-check data only: the cell is the 2019 LG M50 (not the M50T used for the plant model).
%   The files are Maccor exports: about 13 metadata lines, one blank line, then the column
%   header "Rec,Cycle P,Cycle C,Step,Test Time [s],Step Time [s],Capacity [Ah],Energy [Wh],
%   Current [A],Voltage [V],Md,ES,DPT Time,Temperature Cell [degC],Temperature Chamber [degC]".
%   The header is located by scanning for the line that holds the Voltage column, so a
%   different number of metadata lines is tolerated; units are read from the bracket text.
%   The Maccor current column is a magnitude (always >= 0); the direction comes from the
%   mode column Md ("D" discharge, "C" charge, "R" rest). The loader checks on the data that
%   the voltage falls during the segments it labels as discharge.
%
%   Each file holds, at 25 degC: rest, a short 0.1C discharge to 2.5 V, then four cycles of
%   CC-CV charge (1.5 A to 4.2 V, 50 mA cut-off), 2 h rest, CC discharge to 2.5 V at
%   0.1C (0.5 A), 0.5C, 1C and 1.5C (7.5 A), each followed by a 2 h rest.
%
%   cell_no : 2, 3 or 4 (file LGM50_cell0<n>.csv)
%   opts.DataRoot          folder that holds zenodo_4032561/ (default bms_engine.data.data_root())
%   opts.File              explicit CSV path (overrides DataRoot and cell_no)
%   opts.DropDuplicateTime drop rows whose timestamp repeats the previous one (default true)
%   opts.CapacityAh        nominal capacity used for the C-rate of the segments (default 5)
%   opts.Hash              compute the SHA-256 of the file (default true)
%
%   rec fields (identification record shape, column vectors of length rec.n):
%     t        time [s] from 0 at the first sample
%     i        current [A], +charge / -discharge
%     v        terminal voltage [V]
%     temp_c   cell surface temperature [degC] (NaN column if absent)
%     temp_chamber_c  chamber temperature [degC] if present
%     step     Maccor step number;  cycle: Maccor "Cycle C" counter;  mode: string ("D","C","R",...)
%     n, file, sha256, n_dropped, columns (names found for each quantity), source
%     segments struct array of constant-current discharge segments:
%       idx_start, idx_end, t_start_s, t_end_s, duration_s, i_mean_a, c_rate, v_start, v_end,
%       ah_discharged, step, from_full (true when the discharge starts above 3.9 V)

arguments
    cell_no (1, 1) double {mustBeMember(cell_no, [2, 3, 4])} = 2
    opts.DataRoot string = ""
    opts.File string = ""
    opts.DropDuplicateTime (1, 1) logical = true
    opts.CapacityAh (1, 1) double = 5.0
    opts.Hash (1, 1) logical = true
end

if strlength(opts.File) > 0
    file = string(opts.File);
else
    root = opts.DataRoot;
    if strlength(root) == 0
        root = bms_engine.data.data_root();
    end
    file = fullfile(root, "zenodo_4032561", sprintf("LGM50_cell%02d.csv", cell_no));
end
assert(isfile(file), "chen2020: file not found: %s", file);

% ---- locate the column header (first line that names a Voltage column)
lines = readlines(file, "EmptyLineRule", "read");
hdr = find(contains(lines, "Voltage", "IgnoreCase", true) & contains(lines, ","), 1);
assert(~isempty(hdr), "chen2020: no column header with a Voltage column in %s", file);
names = strtrim(split(lines(hdr), ","));
names = names(:)';

io = detectImportOptions(file, "FileType", "text", "Delimiter", ",", "NumHeaderLines", hdr - 1, ...
    "VariableNamingRule", "preserve", "ReadVariableNames", true);
io.ExtraColumnsRule = "ignore";
io.EmptyLineRule = "skip";
% the wall-clock column ("DPT Time", dd/MM/yyyy HH:mm) is not needed: read it as text so no
% locale-dependent datetime parsing warning is raised
is_dt = strcmp(io.VariableTypes, "datetime") | strcmp(io.VariableTypes, "duration");
if any(is_dt)
    io = setvartype(io, io.VariableNames(is_dt), "string");
end
tbl = readtable(file, io);
names = string(tbl.Properties.VariableNames);

% ---- find the quantities and their units from the header text
[c_time, u_time] = pick(names, "^Test\s*Time", "^Time");
[c_cur, u_cur] = pick(names, "^Current");
[c_volt, u_volt] = pick(names, "^Voltage");
[c_tcell, ~] = pick(names, "^Temperature\s*Cell", "^Temp");
[c_tch, ~] = pick(names, "^Temperature\s*Chamber");
[c_step, ~] = pick(names, "^Step$", "^Step\s*\[", "^Step(?!\s*Time)");
[c_cyc, ~] = pick(names, "^Cycle\s*C", "^Cycle");
[c_md, ~] = pick(names, "^Md$", "^Mode");
assert(c_time ~= "" && c_cur ~= "" && c_volt ~= "", "chen2020: time/current/voltage columns not found; header: %s", strjoin(names, ", "));

t_raw = double(tbl.(c_time));
t_raw = t_raw * time_scale(u_time);
i_raw = double(tbl.(c_cur)) * current_scale(u_cur);
v = double(tbl.(c_volt)) * voltage_scale(u_volt);

% ---- sign convention: Maccor exports the current magnitude, Md holds the direction
mode = strings(numel(v), 1);
if c_md ~= ""
    mode = string(tbl.(c_md));
    mode = strtrim(mode);
end
if c_md ~= "" && any(mode == "D")
    sgn = ones(size(i_raw));
    sgn(mode == "D") = -1;
    sgn(mode == "R") = 0;
    if any(i_raw < 0)
        % mixed export: the file already carries a sign, keep it
        sgn = sign(i_raw) + (i_raw == 0);
    end
    i = abs(i_raw) .* sgn;
    i(mode == "R") = 0;
else
    % no mode column: infer the sign from the voltage trend under current
    i = i_raw;
    on = abs(i) > 0.05;
    dv = [0; diff(v)];
    if sum(dv(on) .* sign(i(on))) > 0
        i = -i;   % voltage rises when "current" is positive: file uses +discharge, flip it
    end
end

temp_c = nan(size(v));
if c_tcell ~= ""
    temp_c = double(tbl.(c_tcell));
end
temp_chamber_c = nan(size(v));
if c_tch ~= ""
    temp_chamber_c = double(tbl.(c_tch));
end
step = nan(size(v));
if c_step ~= ""
    step = double(tbl.(c_step));
end
cycle = nan(size(v));
if c_cyc ~= ""
    cycle = double(tbl.(c_cyc));
end

% ---- time from 0; optionally drop repeated timestamps (never assume a regular grid)
t = t_raw - t_raw(1);
keep = true(size(t));
if opts.DropDuplicateTime
    keep(2:end) = diff(t) > 0;
end
n_dropped = nnz(~keep);
t = t(keep); i = i(keep); v = v(keep); temp_c = temp_c(keep); temp_chamber_c = temp_chamber_c(keep);
step = step(keep); cycle = cycle(keep); mode = mode(keep);
assert(all(diff(t) >= 0), "chen2020: time is not monotone in %s", file);

% ---- constant-current discharge segments
segments = find_cc_discharge(t, i, v, step, opts.CapacityAh);
for k = 1:numel(segments)
    s = segments(k);
    assert(s.v_end < s.v_start, "chen2020: segment %d labelled discharge but voltage rises (%.3f -> %.3f V); sign convention wrong", k, s.v_start, s.v_end);
end

sha = "";
if opts.Hash
    sha = bms_engine.sha256_files(file);
end

rec = struct();
rec.t = t(:); rec.i = i(:); rec.v = v(:); rec.temp_c = temp_c(:); rec.temp_chamber_c = temp_chamber_c(:);
rec.step = step(:); rec.cycle = cycle(:); rec.mode = mode(:);
rec.n = numel(t);
rec.n_dropped = n_dropped;
rec.file = string(file);
rec.sha256 = sha;
rec.t0_raw_s = t_raw(1);
rec.columns = struct("time", c_time, "current", c_cur, "voltage", c_volt, "temp_cell", c_tcell, ...
    "temp_chamber", c_tch, "step", c_step, "cycle", c_cyc, "mode", c_md, "header_line", hdr, ...
    "units", struct("time", u_time, "current", u_cur, "voltage", u_volt));
rec.segments = segments;
rec.source = struct( ...
    "dataset", "Chen et al. 2020, LG M50 constant-current discharges (Maccor export)", ...
    "doi", "10.5281/zenodo.4032561", ...
    "url", "https://zenodo.org/records/4032561", ...
    "licence", "CC BY 4.0", ...
    "cell", "LG M50 (2019 generation, not M50T)", ...
    "cell_no", cell_no, ...
    "temperature_nominal_c", 25, ...
    "cite", "Chen C.-H. et al. (2020). J. Electrochem. Soc. 167, 080534. https://doi.org/10.1149/1945-7111/ab9050", ...
    "sign_convention", "Maccor magnitude current; sign taken from the Md column (D -> negative)", ...
    "role", "cross-check-only");
end

% -------------------------------------------------------------------------------------------
function [name, unit] = pick(names, varargin)
% first column whose name matches one of the regex patterns (tried in order); unit = bracket text
name = "";
unit = "";
for p = 1:numel(varargin)
    m = find(~cellfun(@isempty, regexp(names, varargin{p}, "once", "ignorecase")), 1);
    if ~isempty(m)
        name = names(m);
        u = regexp(name, "\[([^\]]*)\]|\(([^\)]*)\)", "tokens", "once");
        if ~isempty(u)
            u = u(~cellfun(@isempty, u));
            if ~isempty(u)
                unit = string(strtrim(u{1}));
            end
        end
        return;
    end
end
end

function s = time_scale(u)
switch lower(u)
    case {"", "s", "sec", "secs"}
        s = 1;
    case {"ms"}
        s = 1e-3;
    case {"min", "minutes"}
        s = 60;
    case {"h", "hr", "hours"}
        s = 3600;
    otherwise
        error("chen2020: unknown time unit '%s'", u);
end
end

function s = current_scale(u)
switch lower(u)
    case {"", "a", "amps"}
        s = 1;
    case {"ma"}
        s = 1e-3;
    otherwise
        error("chen2020: unknown current unit '%s'", u);
end
end

function s = voltage_scale(u)
switch lower(u)
    case {"", "v", "volts"}
        s = 1;
    case {"mv"}
        s = 1e-3;
    otherwise
        error("chen2020: unknown voltage unit '%s'", u);
end
end

function seg = find_cc_discharge(t, i, v, step, cap_ah)
% contiguous runs of discharge current (i < -0.02 A) with the same step number whose current
% is constant (std/mean < 2 %) are reported as constant-current discharge segments
seg = struct("idx_start", {}, "idx_end", {}, "t_start_s", {}, "t_end_s", {}, "duration_s", {}, ...
    "i_mean_a", {}, "c_rate", {}, "v_start", {}, "v_end", {}, "ah_discharged", {}, "step", {}, "from_full", {});
on = i < -0.02;
if ~any(on)
    return;
end
stp = step;
stp(isnan(stp)) = 0;
grp = cumsum([1; (diff(on) ~= 0) | (diff(stp) ~= 0)]);
for g = unique(grp)'
    idx = find(grp == g);
    if ~on(idx(1)) || numel(idx) < 5
        continue;
    end
    ii = i(idx);
    if std(ii) / abs(mean(ii)) > 0.02
        continue;
    end
    tt = t(idx);
    ah = -trapz(tt, ii) / 3600;
    s = struct("idx_start", idx(1), "idx_end", idx(end), "t_start_s", tt(1), "t_end_s", tt(end), ...
        "duration_s", tt(end) - tt(1), "i_mean_a", mean(ii), "c_rate", abs(mean(ii)) / cap_ah, ...
        "v_start", v(idx(1)), "v_end", v(idx(end)), "ah_discharged", ah, "step", stp(idx(1)), ...
        "from_full", v(idx(1)) > 3.9);
    seg(end + 1) = s; %#ok<AGROW>
end
end
