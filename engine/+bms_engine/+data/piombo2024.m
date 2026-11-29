function rec = piombo2024(kind, cell_name, opts)
%PIOMBO2024 Load one single-cell record of Piombo et al. (2024), Mendeley Data zh58byr53c.
%   rec = bms_engine.data.piombo2024("ocv", "P7")
%   rec = bms_engine.data.piombo2024("hppc", "P7")
%   rec = bms_engine.data.piombo2024("hppc", "P7", DataRoot = "D:/data")
%   cells = bms_engine.data.piombo2024("list")      % cells that have both records, "P2" .. "P20"
%
%   Data (full citation: bms_engine.data.citation("zh58byr53c")): Piombo G., Fasolato S.,
%   Heymer R., Hidalgo M.F., Faraji Niri M., Raimondo D.M., Marco J., Onori S. (2024). Full
%   factorial design of experiments dataset for parallel-connected lithium-ion cells imbalanced
%   performance investigation [data set]. Mendeley Data, V2.
%   https://doi.org/10.17632/zh58byr53c.2. Licence CC BY 4.0. Article: Data in Brief 53 (2024)
%   110227. This loader reads the single-cell characterisation of the NMC cells only (folder
%   1_Single_cell_characterisation/NMC_cells); it has no path to the module-level records. The
%   "P" cells are LG INR21700-M50T; the single-cell tests ran in a chamber at 23 degC. The files
%   are read in place and never modified.
%
%   kind       "ocv"  Pseudo_OCV/OCVDis_<cell>.mat: one C/20 discharge (-0.2425 A) from the
%                     state after a CC-CV charge to 4.2 V down to the 2.5 V cut-off, 10 s
%                     logging. The file holds no rest sample: its first sample is already under
%                     current (about 4.178 V).
%              "hppc" HPPC_MS/HPPC_MultiSine_<cell>.mat: 30 min rest at full charge, then nine
%                     cycles of [1C (-4.85 A) for 6 min, rest 60 min, -2.66 A for 10 s, rest
%                     40 s, +2.0 A for 10 s, rest 120 s, one multi-sine step of 65..120 s with
%                     currents down to -19.3 A, rest 120 s]. The first rest, the 1C pulses and
%                     their rests are logged at 1 s, everything else at 0.1 s. Step index: 9
%                     the first rest, 10..15 and 22 the six steps and the last rest of a cycle,
%                     17..21 the multi-sine step (the index depends on the cycle).
%              "list" the names of the "P" cells whose two files exist (cell_name is ignored)
%   cell_name  "P2" .. "P20" (case does not matter), or "Y1": Y1 is an AGED LG M50T cell of
%              the same data set (folder 1_Single_cell_characterisation/Aged_cells, the same
%              two record types; rec.aged is true). Its C/20 record moves 4.658 Ah against
%              4.80..4.91 Ah of the 19 "P" cells, and its 10 s discharge pulses show
%              28.7..37.1 mOhm at the first sample against 25.4..31.3 mOhm. Its multi-sine
%              steps show the factor 1.25..1.26 of the data note below. Its pulse record
%              holds the same current steps under other step indices: 3 the first rest
%              (60 min, not 30 min), 4..9 and 16 the six steps and the last rest of a cycle,
%              11..15 the multi-sine step, and a tenth cycle index with one more rest of
%              60 min (step 18); its first time stamp is 1.0 s (rebased like every record).
%              rec.pulse_steps names the step indices of the 1C, the 10 s discharge and the
%              10 s charge pulses ([10 12 14], for Y1 [4 6 8]). The other cell of that folder
%              (GS3) is not read.
%   opts.DataRoot  folder that holds mendeley_zh58byr53c/ (default bms_engine.data.data_root())
%   opts.Hash      SHA-256 of the file (default true)
%
%   rec (column vectors of length rec.n; repository conventions):
%     t       time [s], rebased so that t(1) = 0
%     i       current [A], +charge / -discharge (the file uses the same sign; the loader checks
%             on the data that the voltage follows the current that way)
%     v       terminal voltage [V] (file variable OCV for "ocv", VoltageData for "hppc")
%     temp_c  cell temperature [degC]
%     cycle, step   ("hppc" only) the cycler's cycle index (1..9) and step index, and
%             pulse_steps (see cell_name); aged (true for Y1)
%     n, n_dropped (rows with NaN time, current or voltage), n_backstep (rows whose time stamp
%     does not exceed every earlier one, dropped with the warning
%     bms_engine:data:nonMonotoneTime), t0_file (first time stamp of the file), kind, cell,
%     temp_range_c, chamber_temperature_c (23), file (full path), member (path inside the data
%     set folder, the same on every machine), sha256, source (doi, licence, citation, ...)
%
%   Logging of the cycler (the 19 pulse records, scanned 2026-11-29): each step ends with one
%   extra sample 0.2..3.9 ms after its last regular one (same current), and the first sample of
%   a step comes about one logging interval after the step starts: 0.12..0.29 s (0.1 s
%   logging) or 1.03..1.18 s (1 s logging) after the last sample of the step before. Regular
%   intervals are 0.097..0.103 s and 0.997..1.003 s. Time stamps are irregular; callers must
%   not assume a regular grid. All 19 pulse records hold 71309 samples and the same step
%   sequence; no file holds a NaN or a time stamp that does not advance.
%   Data note (the 19 pulse records, 2026-11-29): inside a multi-sine step the voltage follows
%   the current sample by sample (correlation of the differences 0.993 or more) with a slope
%   dv/di that is LOWER than the first-sample resistance of the 10 s discharge pulse of the
%   same cycle by a factor that is the same in all nine cycles of a cell (within about 1 %)
%   and takes few values over the cells: 1.20..1.21 for P5 P13 P19, 1.24..1.26 for P7 P9 P15,
%   1.27..1.29 for P2 P3 P10 P11 P16 P17, 1.49..1.51 for P4 P12 P18, 1.61..1.63 for P6 P14
%   P20; P8 has 1.45..1.49 in cycles 1 to 6 and 1.00..1.01 in cycles 7 to 9. The step from
%   rest into a multi-sine step gives the slope of that step within 1.7 %, at -1.8 A (cycle 9)
%   as at -18 A (cycle 1), so the factor does not come from the size of the current. The 10 s
%   charge and discharge pulses agree with each other within 1.5 % in every cycle of every
%   cell. The cause is not known (the files hold no channel or range information); the loader
%   returns the data as published. Whoever compares a model with the multi-sine steps has to
%   know it: a model whose R0 comes from the pulses misses the voltage of a multi-sine step by
%   about (1 - 1 / factor) * R0 * current.
%   Error ids: missingFolder, missingFile, badCell, missingColumn, badColumns, emptyRecord, sign.

arguments
    kind (1, 1) string {mustBeMember(kind, ["ocv", "hppc", "list"])}
    cell_name (1, 1) string = ""
    opts.DataRoot (1, 1) string = ""
    opts.Hash (1, 1) logical = true
end

root = opts.DataRoot;
if strlength(root) == 0
    root = bms_engine.data.data_root();
end
set_dir = "mendeley_zh58byr53c";
name = upper(strtrim(cell_name));
aged = kind ~= "list" && name == "Y1";              % the one aged M50T cell this loader reads
parts = ["Full factorial design of experiments dataset for parallel-connected lithium-ion cells imbalanced performance investigation", ...
    "Parallel-connected module experimental campaign", "1_Single_cell_characterisation", "NMC_cells"];
if aged
    parts(4) = "Aged_cells";
end
base = fullfile(root, set_dir, parts(1), parts(2), parts(3), parts(4));
if ~isfolder(base)
    error("bms_engine:data:missingFolder", ...
        "piombo2024: single-cell folder not found: %s. Get the data set (Mendeley Data, https://doi.org/10.17632/zh58byr53c.2) " + ...
        "and extract it to %s under the data root %s (the environment variable BMS_SILS_DATA overrides the data root)", ...
        base, set_dir, root);
end

if kind == "list"
    d1 = dir(fullfile(base, "Pseudo_OCV", "OCVDis_P*.mat"));
    d2 = dir(fullfile(base, "HPPC_MS", "HPPC_MultiSine_P*.mat"));
    n1 = erase(erase(string({d1.name}), "OCVDis_"), ".mat");
    n2 = erase(erase(string({d2.name}), "HPPC_MultiSine_"), ".mat");
    both = intersect(n1, n2);
    [~, order] = sort(str2double(extractAfter(both, 1)));
    rec = reshape(both(order), 1, []);
    return
end

assert(aged || ~isempty(regexp(name, "^P\d+$", "once")), "bms_engine:data:badCell", ...
    "piombo2024: the cell name must look like ""P7"", or be ""Y1"" (the aged cell) (got ""%s"")", cell_name);
if kind == "ocv"
    sub = "Pseudo_OCV";
    fname = "OCVDis_" + name + ".mat";
    v_name = "OCV";
else
    sub = "HPPC_MS";
    fname = "HPPC_MultiSine_" + name + ".mat";
    v_name = "VoltageData";
end
file = fullfile(base, sub, fname);
if ~isfile(file)
    have = bms_engine.data.piombo2024("list", DataRoot = root);
    error("bms_engine:data:missingFile", "piombo2024: %s not found under %s (cells with both records: %s)", ...
        fname, fullfile(base, sub), strjoin(have, " "));
end

% ---- read the named variables only, after checking that they are plain numeric arrays
need = ["TimeData", "CurrentData", v_name, "TempData"];
if kind == "hppc"
    need = [need, "CycleIndex", "StepIndex"];
end
w = whos("-file", file);
names = string({w.name});
numeric_classes = ["double", "single", "int8", "int16", "int32", "int64", "uint8", "uint16", "uint32", "uint64"];
for f = need
    k = find(names == f, 1);
    assert(~isempty(k), "bms_engine:data:missingColumn", "piombo2024: variable %s missing in %s (it holds %s)", f, file, strjoin(names, ", "));
    assert(any(string(w(k).class) == numeric_classes), "bms_engine:data:badColumns", ...
        "piombo2024: variable %s of %s is a %s, a numeric array is expected", f, file, w(k).class);
end
vars = cellstr(need);
s = load(file, vars{:});
t = double(s.TimeData(:));
i = double(s.CurrentData(:));
v = double(s.(v_name)(:));
temp = double(s.TempData(:));
n0 = numel(t);
assert(numel(i) == n0 && numel(v) == n0 && numel(temp) == n0, "bms_engine:data:badColumns", ...
    "piombo2024: the variables of %s differ in length (%d, %d, %d, %d)", file, n0, numel(i), numel(v), numel(temp));
cyc = [];
stp = [];
if kind == "hppc"
    cyc = double(s.CycleIndex(:));
    stp = double(s.StepIndex(:));
    assert(numel(cyc) == n0 && numel(stp) == n0, "bms_engine:data:badColumns", "piombo2024: CycleIndex / StepIndex of %s differ in length from TimeData", file);
end

% ---- rows without a time, current or voltage are dropped; time must advance
keep = ~isnan(t) & ~isnan(i) & ~isnan(v);
n_dropped = nnz(~keep);
t = t(keep);
adv = [true; t(2:end) > cummax(t(1:end - 1))];
n_backstep = nnz(~adv);
if n_backstep > 0
    warning("bms_engine:data:nonMonotoneTime", "%s: %d rows with a time stamp at or before an earlier one dropped", file, n_backstep);
end
k_all = find(keep);
k_all = k_all(adv);
t = t(adv);
i = i(k_all);
v = v(k_all);
temp = temp(k_all);
if kind == "hppc"
    cyc = cyc(k_all);
    stp = stp(k_all);
end
assert(numel(t) >= 2, "bms_engine:data:emptyRecord", "%s holds fewer than 2 valid rows", file);

% ---- sign check on the data (+charge / -discharge): the low-rate record is a discharge and
% its voltage falls; in the pulse record the voltage steps the way the current steps
if kind == "ocv"
    sign_ok = mean(i) < 0 && v(end) < v(1);
else
    sign_ok = sum(diff(v) .* diff(i)) > 0;
end
assert(sign_ok, "bms_engine:data:sign", "piombo2024: the voltage of %s does not follow the current as +charge / -discharge", file);

sha = "";
if opts.Hash
    sha = bms_engine.sha256_files(file);
end

rec = struct();
rec.t = t - t(1);
rec.i = i;
rec.v = v;
rec.temp_c = temp;
if kind == "hppc"
    rec.cycle = cyc;
    rec.step = stp;
    % step index of the 1C pulses, of the 10 s discharge pulses and of the 10 s charge pulses
    % (piombo2024_pulses cross-checks its segmentation against them)
    if aged
        rec.pulse_steps = [4 6 8];
    else
        rec.pulse_steps = [10 12 14];
    end
end
rec.n = numel(t);
rec.n_dropped = n_dropped;
rec.n_backstep = n_backstep;
rec.t0_file = t(1);
rec.kind = kind;
rec.cell = name;
rec.aged = aged;
rec.temp_range_c = [min(temp), max(temp)];
rec.chamber_temperature_c = 23;
rec.file = string(strrep(char(file), "\", "/"));
rec.member = strjoin([parts, sub, fname], "/");
rec.sha256 = sha;
if aged
    cell_type = "LG INR21700-M50T (NMC), aged";
    role = "single-cell characterisation of the aged cell " + name + "; article: Data in Brief 53 (2024) 110227";
else
    cell_type = "LG INR21700-M50T (NMC)";
    role = "single-cell characterisation of the NMC cells; article: Data in Brief 53 (2024) 110227";
end
rec.source = struct("doi", "10.17632/zh58byr53c.2", "record", "Mendeley Data zh58byr53c, version 2", "licence", "CC BY 4.0", ...
    "article", "Data in Brief 53 (2024) 110227", "cell", name, "cell_type", cell_type, ...
    "part", "1_Single_cell_characterisation/" + parts(4) + "/" + sub, ...
    "citation", bms_engine.data.citation("zh58byr53c", role));
end
