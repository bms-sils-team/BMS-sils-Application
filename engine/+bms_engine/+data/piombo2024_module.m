function rec = piombo2024_module(record, opts)
%PIOMBO2024_MODULE Load one module record of Piombo et al. (2024), Mendeley Data zh58byr53c.
%   rec = bms_engine.data.piombo2024_module("M1_NMC_Unaged_R0_T25")
%   rec = bms_engine.data.piombo2024_module("M1_NMC_Unaged_R0_T25", CsvFile = "D:/out/M1_NMC_Unaged_R0_T25.csv")
%   names = bms_engine.data.piombo2024_module("list")     % records of the NMC modules, "Aged" and "Unaged"
%
%   Data (full citation: bms_engine.data.citation("zh58byr53c")): four cells in parallel in a
%   ladder (the module terminals at one end; position 1 is the closest to them), with 0, 1 or
%   3 mOhm between the cells, in a chamber at 10, 25 or 40 degC. This loader reads the processed
%   records of the modules of NMC cells (LG INR21700-M50T; folder
%   3_Module_level_experiments/Processed_data/NMC_cells). The single-cell records of the same
%   cells: bms_engine.data.piombo2024. The files are read in place and never modified.
%
%   A record name is M<k>_NMC_<Aged|Unaged>_R<0|1|3>_T<10|25|40>. "Unaged" in a name is not
%   enough to know the cells: M2_NMC_Unaged_R1_T25 names the aged cell Y1 at position 4 in its
%   own table of cells. rec.cells is that table; a caller that needs new cells has to check it.
%
%   One record: rest 90 min (step 1), charge at C/3 to 4.2 V (2) held until the module current
%   is below 200 mA (3), rest 30 min (4), discharge at 0.75C to 2.5 V (5), rest 60 min (6),
%   charge (7, 8). One sample per second.
%
%   record         the record name, or "list"
%   opts.DataRoot  folder that holds mendeley_zh58byr53c/ (default bms_engine.data.data_root())
%   opts.Hash      SHA-256 of the file (default true)
%   opts.CsvFile   when given: the table of the file is written there as it is (every row and
%                  column, the column names of the file), and next to it <name>.json with the
%                  record name, the cells, the number of rows and the source file with its
%                  SHA-256. This is a full copy of a published record: write it outside the
%                  repository (raw data never goes into the repository, runs/ included).
%
%   rec (column vectors of length rec.n unless said otherwise; repository conventions):
%     t          test time [s] as in the file (not rebased: the steps of a record are found by
%                rec.step)
%     step, cycle   the cycler's step index (1..8) and cycle index
%     v          module voltage [V]
%     i          module current [A], +charge / -discharge (the cycler's own measurement; the
%                file uses the same sign, checked on the data: negative in step 5)
%     i_cell     n x 4, the branch currents [A] of positions 1..4 as the authors computed them
%                from the Hall sensors, +charge / -discharge
%     temp_cell_c   n x 4, the surface temperatures of the cells [degC]
%     ambient_c  ambient temperature [degC]
%     cells      1 x 4 string, the cell at each position (the file's own table)
%     n, record, columns (the column names of the file), file (full path), member (path inside
%     the data set folder, the same on every machine), sha256, source
%
%   What the data does not give (see docs/module_blind_check.md): during the discharge the four
%   branch currents do not add up to the module current (by 1.5 to 1.7 A of 14.6 A in the two
%   records at 25 degC without an aged cell; within 0.1 A at rest and in the charge). The loader
%   returns the data as published.
%   Error ids: missingFolder, missingFile, badRecord, missingColumn, emptyRecord, sign.

arguments
    record (1, 1) string
    opts.DataRoot (1, 1) string = ""
    opts.Hash (1, 1) logical = true
    opts.CsvFile (1, 1) string = ""
end

root = opts.DataRoot;
if strlength(root) == 0
    root = bms_engine.data.data_root();
end
set_dir = "mendeley_zh58byr53c";
parts = ["Full factorial design of experiments dataset for parallel-connected lithium-ion cells imbalanced performance investigation", ...
    "Parallel-connected module experimental campaign", "3_Module_level_experiments", "Processed_data", "NMC_cells"];
base = fullfile(root, set_dir, parts(1), parts(2), parts(3), parts(4), parts(5));
if ~isfolder(base)
    error("bms_engine:data:missingFolder", ...
        "piombo2024_module: module folder not found: %s. Get the data set (Mendeley Data, https://doi.org/10.17632/zh58byr53c.2) " + ...
        "and extract it to %s under the data root %s (the environment variable BMS_SILS_DATA overrides the data root)", ...
        base, set_dir, root);
end

if record == "list"
    d = dir(fullfile(base, "*", "R_*", "T_*", "M*_NMC_*.mat"));
    rec = sort(string(erase({d.name}, ".mat")));
    return
end

tok = regexp(record, "^M(\d+)_NMC_(Aged|Unaged)_R(\d+)_T(\d+)$", "tokens", "once");
if isempty(tok)
    error("bms_engine:data:badRecord", "piombo2024_module: %s is not a record name of the form M<k>_NMC_<Aged|Unaged>_R<r>_T<t>", record);
end
sub = [tok(2), "R_" + tok(3), "T_" + tok(4)];
fname = record + ".mat";
file = fullfile(base, sub(1), sub(2), sub(3), fname);
if ~isfile(file)
    error("bms_engine:data:missingFile", "piombo2024_module: %s not found under %s", fname, fullfile(base, sub(1), sub(2), sub(3)));
end

s = load(file, "Data_processed");
tab = s.Data_processed.Data;
need = ["Test_Times", "Step_Index", "Cycle_Index", "VoltageV", "CurrentA", "CurrentA_Cell_" + (1:4), "TemperatureC_Cell_" + (1:4), "Ambient_TemperatureC"];
have = string(tab.Properties.VariableNames);
missing = setdiff(need, have);
if ~isempty(missing)
    error("bms_engine:data:missingColumn", "piombo2024_module: %s has no column %s (columns: %s)", fname, strjoin(missing, ", "), strjoin(have, ", "));
end
if height(tab) < 2
    error("bms_engine:data:emptyRecord", "piombo2024_module: %s holds %d rows", fname, height(tab));
end

names = s.Data_processed.Cells_name;
cells = strings(1, 4);
for c = 1:4
    v = names{1, c};
    if iscell(v)
        v = v{1};
    end
    cells(c) = string(v);
end

rec = struct();
rec.t = double(tab.Test_Times);
rec.step = double(tab.Step_Index);
rec.cycle = double(tab.Cycle_Index);
rec.v = double(tab.VoltageV);
rec.i = double(tab.CurrentA);
rec.i_cell = double([tab.CurrentA_Cell_1, tab.CurrentA_Cell_2, tab.CurrentA_Cell_3, tab.CurrentA_Cell_4]);
rec.temp_cell_c = double([tab.TemperatureC_Cell_1, tab.TemperatureC_Cell_2, tab.TemperatureC_Cell_3, tab.TemperatureC_Cell_4]);
rec.ambient_c = double(tab.Ambient_TemperatureC);
rec.cells = cells;
rec.n = height(tab);
rec.record = record;
rec.columns = have;
dis = rec.step == 5;
assert(any(dis) && mean(rec.i(dis)) < 0 && mean(sum(rec.i_cell(dis, :), 2)) < 0, "bms_engine:data:sign", ...
    "piombo2024_module: the currents of step 5 of %s are not negative (+charge / -discharge expected)", fname);

sha = "";
if opts.Hash
    sha = bms_engine.sha256_files(file);
end
rec.file = string(strrep(char(file), "\", "/"));
rec.member = strjoin([parts, sub, fname], "/");
rec.sha256 = sha;
rec.source = struct("doi", "10.17632/zh58byr53c.2", "record", "Mendeley Data zh58byr53c, version 2", "licence", "CC BY 4.0", ...
    "article", "Data in Brief 53 (2024) 110227", "part", "3_Module_level_experiments/Processed_data/NMC_cells", ...
    "citation", bms_engine.data.citation("zh58byr53c", "module-level records of the modules of NMC cells; article: Data in Brief 53 (2024) 110227"));

if strlength(opts.CsvFile) > 0
    csv = opts.CsvFile;
    folder = fileparts(csv);
    if strlength(folder) > 0 && ~isfolder(folder)
        mkdir(folder);
    end
    writetable(tab, csv);
    [folder, stem] = fileparts(csv);
    meta = struct("record", record, "cells", {cellstr(cells)}, "n_rows", rec.n, "columns", {cellstr(have)}, ...
        "member", rec.member, "sha256", sha, "citation", rec.source.citation);
    fid = fopen(fullfile(folder, stem + ".json"), "w", "n", "UTF-8");
    cleanup = onCleanup(@() fclose(fid));
    fwrite(fid, [jsonencode(meta, PrettyPrint = true), newline], "char");
end
end
