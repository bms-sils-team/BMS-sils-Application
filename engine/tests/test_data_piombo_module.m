% Module records of Piombo et al. (2024), Mendeley Data zh58byr53c: the loader
% bms_engine.data.piombo2024_module. Structure only: no model is compared with a record here
% (that comparison and its criteria: docs/module_blind_check.md).
%   Part 1: the error for a missing data folder (needs no data).
%   Part 2: the records of the modules of NMC cells: the list, the two records of the module
%           check with their cells, steps, sampling and current signs, the record whose name
%           says "Unaged" and whose table holds the aged cell, and the CSV copy (written to a
%           temporary folder that is removed at the end). SKIPPED with a message when the data
%           folder is absent.
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_data_piombo_module.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
t_test = tic;
tmp = string(tempname);
mkdir(tmp);
cleanup_tmp = onCleanup(@() rmdir(tmp, "s"));

% ======================================================================================
% Part 1: no data folder
% ======================================================================================
id = "";
try
    bms_engine.data.piombo2024_module("M1_NMC_Unaged_R0_T25", DataRoot = tmp);
catch err
    id = string(err.identifier);
end
assert(id == "bms_engine:data:missingFolder", "a data root without the data set must give missingFolder, got '%s'", id);
fprintf("Part 1: missing data folder PASS\n");

% ======================================================================================
% Part 2: the records
% ======================================================================================
have_data = true;
try
    names = bms_engine.data.piombo2024_module("list");
catch err
    if string(err.identifier) ~= "bms_engine:data:missingFolder"
        rethrow(err);
    end
    have_data = false;
    fprintf("Part 2 SKIPPED: the data set is not under %s (Mendeley Data zh58byr53c; tools/get_data.py)\n", bms_engine.data.data_root());
end

if have_data
    assert(numel(names) == 18 && nnz(contains(names, "_Unaged_")) == 9 && nnz(contains(names, "_Aged_")) == 9, ...
        "18 records of NMC modules expected (9 aged, 9 not), found %d", numel(names));

    id = "";
    try
        bms_engine.data.piombo2024_module("M1_NCA_Unaged_R0_T25");
    catch err
        id = string(err.identifier);
    end
    assert(id == "bms_engine:data:badRecord", "a record of another cell family must give badRecord, got '%s'", id);

    % the two records of the module check: cells, steps, sampling, signs
    want = struct("record", {"M1_NMC_Unaged_R0_T25", "M1_NMC_Unaged_R3_T25"}, "cells", {["P7", "P17", "P19", "P13"], ["P17", "P4", "P10", "P16"]});
    for k = 1:numel(want)
        r = bms_engine.data.piombo2024_module(want(k).record);
        assert(isequal(r.cells, want(k).cells), "%s: cells %s, expected %s", want(k).record, strjoin(r.cells, " "), strjoin(want(k).cells, " "));
        assert(isequal(unique(r.step)', 1:8), "%s: the steps 1..8 are expected", want(k).record);
        assert(all(diff(r.step) >= 0) && all(diff(r.t) > 0) && abs(median(diff(r.t)) - 1) < 0.01, "%s: steps in order, time increasing, one sample per second", want(k).record);
        assert(isequal(size(r.i_cell), [r.n, 4]) && isequal(size(r.temp_cell_c), [r.n, 4]) && numel(r.v) == r.n && strlength(r.sha256) == 64, "%s: shapes", want(k).record);
        dis = r.step == 5;
        chg = r.step == 2;
        rest = r.step == 4 | r.step == 6;
        assert(abs(mean(r.i(dis)) + 14.55) < 0.1 && abs(mean(r.i(chg)) - 6.47) < 0.05 && max(abs(r.i(rest))) < 0.01, ...
            "%s: module current -14.55 A in step 5, +6.47 A in step 2, zero in the rests", want(k).record);
        % what docs/module_blind_check.md says about the branch currents: they add up at rest and
        % in the charge, and miss the module current by 1.5 to 1.7 A in the discharge
        gap = sum(r.i_cell, 2) - r.i;
        assert(abs(mean(gap(rest))) < 0.1 && abs(mean(gap(chg))) < 0.15 && abs(mean(gap(dis))) > 1.4 && abs(mean(gap(dis))) < 1.8, ...
            "%s: sum of the branch currents minus the module current: rest %+.3f A, charge %+.3f A, discharge %+.3f A", ...
            want(k).record, mean(gap(rest)), mean(gap(chg)), mean(gap(dis)));
        assert(all(r.ambient_c > 20 & r.ambient_c < 30), "%s: a chamber at 25 degC is expected", want(k).record);
        fprintf("Part 2: %s: %d rows, cells %s, discharge %d s; branch currents minus module current: rest %+.3f A, charge %+.3f A, discharge %+.3f A\n", ...
            want(k).record, r.n, strjoin(r.cells, " "), nnz(dis), mean(gap(rest)), mean(gap(chg)), mean(gap(dis)));
    end

    % "Unaged" in the name, the aged cell in the table
    r = bms_engine.data.piombo2024_module("M2_NMC_Unaged_R1_T25", Hash = false);
    assert(r.cells(4) == "Y1", "M2_NMC_Unaged_R1_T25: the aged cell Y1 is expected at position 4, found %s", strjoin(r.cells, " "));

    % the CSV copy: every row and column, the column names of the file
    csv = fullfile(tmp, "copy", "M1_NMC_Unaged_R0_T25.csv");
    r = bms_engine.data.piombo2024_module("M1_NMC_Unaged_R0_T25", CsvFile = csv);
    lines = readlines(csv);
    lines = lines(strlength(lines) > 0);
    assert(numel(lines) == r.n + 1 && lines(1) == strjoin(r.columns, ","), "CSV: %d lines for %d rows, header %s", numel(lines), r.n, lines(1));
    back = readtable(csv, VariableNamingRule = "preserve");
    assert(max(abs(back.VoltageV - r.v)) < 1e-9 && max(abs(back.CurrentA - r.i)) < 1e-9 && max(abs(back.CurrentA_Cell_4 - r.i_cell(:, 4))) < 1e-9 && ...
        isequal(back.Step_Index, r.step), "CSV: the values must come back");
    meta = jsondecode(fileread(fullfile(tmp, "copy", "M1_NMC_Unaged_R0_T25.json")));
    assert(isequal(string(meta.cells)', r.cells) && meta.n_rows == r.n && string(meta.sha256) == r.sha256 && string(meta.record) == "M1_NMC_Unaged_R0_T25", "CSV: the note next to it");
    fprintf("Part 2: records, cells and CSV copy PASS\n");
end

fprintf("Piombo module record loader test PASS (%.0f s)\n", toc(t_test));
