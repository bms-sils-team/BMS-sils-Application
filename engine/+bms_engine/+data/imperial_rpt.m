function rec = imperial_rpt(soc_range, cell_id, rpt, test, opts)
%IMPERIAL_RPT Load one RPT time series of the Imperial LG M50T degradation dataset.
%   rec = bms_engine.data.imperial_rpt(soc_range, cell_id, rpt, test)
%   rec = bms_engine.data.imperial_rpt("0-100", "A", 0, "GITT25", Root = "...")
%   rec = bms_engine.data.imperial_rpt("expt4", "D", 0, "0.1C")
%
%   Datasets (CC BY 4.0, Kirkaldy et al.; full citations: bms_engine.data.citation("7235858")
%   and bms_engine.data.citation("10637534"); raw files are read in place and never modified):
%   - "0-100" / "0-30": Zenodo 7235858, archive "Battery Degradation Data.zip", folder "Timeseries Data
%     from RPTs/<range>% SoC/<test folder>/<Cell|cell> X/Expt <n> - cell X - RPT<k> - ...csv"
%   - "expt4": Zenodo 10637534 (doi 10.5281/zenodo.10637534; paper doi
%     10.1016/j.jpowsour.2024.234185), "Expt 4 - Drive Cycle Aging (Control)/Processed
%     Timeseries Data/<test folder>/cell X/Expt 4 - cell X - RPT<k> - ...csv" (WLTP drive-cycle
%     ageing; cells A B C aged at 10 degC, D E at 25 degC, F G H at 40 degC; same columns)
%
%   soc_range  "0-100" (Expt 5, cells A..H), "0-30" (Expt 1, cells A B D E F J K L M) or
%              "expt4" (Expt 4, cells A..H)
%   cell_id    cell letter, e.g. "A"
%   rpt        reference performance test index, integer >= 0 (RPT0 = beginning of life)
%   test       "0.1C" | "0.5C" | "GITT25" | "GITT5" | "HYB0.5C" | "HYB1C"
%   opts.Root  dataset root; default data_root()/zenodo_7235858/Battery Degradation Data for
%              "0-100" / "0-30" and data_root()/zenodo_10637534/Expt 4 - Drive Cycle Aging
%              (Control) for "expt4"
%
%   rec.t       time [s], column, rebased so that t(1) = 0
%   rec.i       current [A], column, +charge / -discharge (file column is mA, discharge negative)
%   rec.v       voltage [V], column
%   rec.q_ah    file "Charge" column / 1000 [Ah], column (cumulative, as logged by the cycler)
%   rec.temp_c  surface temperature [degC], column
%   rec.n       number of samples kept; rec.n_dropped rows removed (NaN time, voltage or current)
%   rec.n_backstep rows removed because their time stamp does not exceed every earlier one
%               (warning bms_engine:data:nonMonotoneTime); rec.t is strictly increasing
%   rec.t0_file first time stamp of the file [s] (before rebasing)
%   rec.file    full path of the CSV; rec.sha256 hex digest of the file bytes
%   rec.source  struct: doi, record, licence, expt, cell, rpt, test, soc_range
%               (doi 10.5281/zenodo.7235858, or 10.5281/zenodo.10637534 for "expt4")
%
%   Sampling is irregular (1 s on the 0.1C/0.5C records, 0.1 s during pulses, jittered stamps
%   down to 0.002 s apart); callers must not assume a regular grid. A scan of all 865 files
%   (2026-11-02) found no NaN, no repeated stamp and two files with a backward time jump.
%   Error ids: missingFile, cannotOpen, missingColumn, unexpectedUnit, badColumns, emptyRecord.

arguments
    soc_range (1, 1) string {mustBeMember(soc_range, ["0-100", "0-30", "expt4"])}
    cell_id (1, 1) string
    rpt (1, 1) double {mustBeInteger, mustBeNonnegative}
    test (1, 1) string {mustBeMember(test, ["0.1C", "0.5C", "GITT25", "GITT5", "HYB0.5C", "HYB1C"])}
    opts.Root (1, 1) string = ""
end

cell_id = upper(strtrim(cell_id));
root = opts.Root;
if root == ""
    root = default_root(soc_range);
end
[range_dir, expt, cell_prefix] = range_info(soc_range);
[test_dir, suffix] = test_info(test);
fname = sprintf("Expt %d - cell %s - RPT%d - %s.csv", expt, cell_id, rpt, suffix);
if soc_range == "expt4"
    base = fullfile(root, "Processed Timeseries Data", test_dir);
else
    base = fullfile(root, "Timeseries Data from RPTs", range_dir, test_dir);
end
file = fullfile(base, cell_prefix + " " + cell_id, fname);
if ~isfile(file)
    % the folder names differ in case between the two experiments ("Cell A" vs "cell A");
    % try the other spelling before giving up
    alt = fullfile(base, other_case(cell_prefix) + " " + cell_id, fname);
    if isfile(alt)
        file = alt;
    else
        error("bms_engine:data:missingFile", ...
            "Imperial RPT file not found: %s (soc_range %s, cell %s, RPT%d, test %s). Expected under %s", ...
            fname, soc_range, cell_id, rpt, test, base);
    end
end
file = string(strrep(char(file), "\", "/"));

% ---- header: map columns by name so that a different column order cannot go unnoticed
fid = fopen(file, "r", "n", "UTF-8");
assert(fid > 0, "bms_engine:data:cannotOpen", "cannot open %s", file);
header = string(fgetl(fid));
fclose(fid);
header = strrep(header, string(char(65279)), "");      % strip a UTF-8 BOM if present
cols = lower(strtrim(split(header, ",")));
ct = find_col(cols, "time", file);
cv = find_col(cols, "voltage", file);
ci = find_col(cols, "current", file);
cq = find_col(cols, "charge", file);
ctemp = find_col(cols, "temperature", file);
% the scaling below assumes these units: refuse a file that states different ones
units = ["(s)", "(v)", "(ma)", "(ma.h)"];
for k = 1:4
    c = [ct, cv, ci, cq];
    assert(endsWith(cols(c(k)), units(k)), "bms_engine:data:unexpectedUnit", ...
        "column '%s' of %s: expected unit %s", cols(c(k)), file, units(k));
end

m = readmatrix(file, "NumHeaderLines", 1, "OutputType", "double");
assert(size(m, 2) >= max([ct, cv, ci, cq, ctemp]), "bms_engine:data:badColumns", ...
    "%s has %d columns, header names %d", file, size(m, 2), numel(cols));
keep = ~isnan(m(:, ct)) & ~isnan(m(:, cv)) & ~isnan(m(:, ci));
n_dropped = nnz(~keep);
m = m(keep, :);
% time must advance: rows whose stamp does not exceed every earlier stamp are dropped (two of
% the 865 files, Expt 5 cells C and E RPT12 25-pulse GITT, replay 110 s / 79 s of a rest)
t = m(:, ct);
adv = [true; t(2:end) > cummax(t(1:end - 1))];
n_backstep = nnz(~adv);
if n_backstep > 0
    warning("bms_engine:data:nonMonotoneTime", "%s: %d rows with a time stamp at or before an earlier one dropped", ...
        file, n_backstep);
    m = m(adv, :);
    t = m(:, ct);
end
assert(numel(t) >= 2, "bms_engine:data:emptyRecord", "%s holds fewer than 2 valid rows", file);

rec = struct();
rec.t0_file = t(1);
rec.t = t - t(1);
rec.i = m(:, ci) / 1000;            % mA -> A, sign kept (discharge negative in the file)
rec.v = m(:, cv);
rec.q_ah = m(:, cq) / 1000;         % mAh -> Ah
rec.temp_c = m(:, ctemp);
rec.n = numel(rec.t);
rec.n_dropped = n_dropped;
rec.n_backstep = n_backstep;
rec.file = file;
rec.sha256 = sha256_file(file);
if soc_range == "expt4"
    doi = "10.5281/zenodo.10637534";
    record = "Zenodo 10637534";
else
    doi = "10.5281/zenodo.7235858";
    record = "Zenodo 7235858";
end
rec.source = struct("doi", doi, "record", record, ...
    "licence", "CC BY 4.0", "expt", expt, "cell", cell_id, "rpt", rpt, "test", test, ...
    "soc_range", soc_range);
end


function root = default_root(soc_range)
if soc_range == "expt4"
    root = fullfile(bms_engine.data.data_root(), "zenodo_10637534", "Expt 4 - Drive Cycle Aging (Control)");
else
    root = fullfile(bms_engine.data.data_root(), "zenodo_7235858", "Battery Degradation Data");
end
end


function [range_dir, expt, cell_prefix] = range_info(soc_range)
if soc_range == "0-100"
    range_dir = "0-100% SoC";
    expt = 5;
    cell_prefix = "Cell";
elseif soc_range == "expt4"
    range_dir = "";             % Expt 4 has no SoC-range level in its folder tree
    expt = 4;
    cell_prefix = "cell";
else
    range_dir = "0-30% SoC";
    expt = 1;
    cell_prefix = "cell";
end
end


function [test_dir, suffix] = test_info(test)
switch test
    case "0.1C"
        test_dir = "0.1C Voltage Curves";
        suffix = "0.1C discharge data";
    case "0.5C"
        test_dir = "0.5C Voltage Curves";
        suffix = "0.5C discharge data";
    case "GITT25"
        test_dir = "GITT Voltage Curves";
        suffix = "25-pulse GITT 0.5C discharge data";
    case "GITT5"
        test_dir = "GITT Voltage Curves";
        suffix = "5-pulse GITT 0.5C discharge data";
    case "HYB0.5C"
        test_dir = "Hybrid CC-Pulse Voltage Curves";
        suffix = "Hybrid CC-Pulse 0.5C discharge data";
    case "HYB1C"
        test_dir = "Hybrid CC-Pulse Voltage Curves";
        suffix = "Hybrid CC-Pulse 1C discharge data";
end
end


function s = other_case(prefix)
if prefix == "Cell"
    s = "cell";
else
    s = "Cell";
end
end


function k = find_col(cols, key, file)
k = find(startsWith(cols, key), 1);
assert(~isempty(k), "bms_engine:data:missingColumn", "column '%s' not found in header of %s", key, file);
end


function h = sha256_file(file)
md = java.security.MessageDigest.getInstance("SHA-256");
fid = fopen(file, "r");
assert(fid > 0, "bms_engine:data:cannotOpen", "cannot read %s", file);
cleanup = onCleanup(@() fclose(fid));
chunk = 4 * 1024 * 1024;
while true
    bytes = fread(fid, chunk, "uint8=>uint8");
    if isempty(bytes)
        break
    end
    md.update(bytes);
end
h = string(lower(reshape(dec2hex(typecast(md.digest(), "uint8"), 2)', 1, [])));
end
