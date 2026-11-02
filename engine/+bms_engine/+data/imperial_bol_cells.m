function cells = imperial_bol_cells(opts)
%IMPERIAL_BOL_CELLS Cells of the Imperial M50T dataset that have a beginning-of-life RPT0.
%   cells = bms_engine.data.imperial_bol_cells()
%   cells = bms_engine.data.imperial_bol_cells(Root = "...")
%   cells = bms_engine.data.imperial_bol_cells(IncludeExpt4 = true)
%
%   Scans both SoC ranges of Zenodo 7235858 ("0-100" = Expt 5, "0-30" = Expt 1) and returns a
%   struct array with one element per cell whose RPT0 0.1C discharge file exists (17 expected:
%   8 + 9). With IncludeExpt4 the 8 cells of Zenodo 10637534 Expt 4 (WLTP drive-cycle ageing,
%   soc_range "expt4") follow:
%     soc_range   "0-100" | "0-30" | "expt4"
%     cell_id     cell letter
%     expt        5 | 1 | 4
%     has_gitt25  RPT0 25-pulse GITT file present
%     has_gitt5   RPT0 5-pulse GITT file present
%     has_0p5c    RPT0 0.5C discharge file present
%     ageing_temperature_c  chamber temperature of the ageing cycles [degC] (RPTs are at
%                 25 degC). Expt 4: from the Performance Summary file name "Expt 4 - cell X
%                 (<T>degC) - Processed Data.csv" (NaN when that file is absent). Expt 1 / 5:
%                 from experiment_metadata.xlsx of Zenodo 10637534 (columns Cell, Temp),
%                 transcribed below.
%   opts.Root as in imperial_rpt (7235858 root). opts.IncludeExpt4 (default false) adds the
%   Expt 4 cells found under opts.RootExpt4 (default data_root()/zenodo_10637534/Expt 4 -
%   Drive Cycle Aging (Control)). Elements are ordered 0-100, 0-30, expt4, cells A..Z.

arguments
    opts.Root (1, 1) string = fullfile(bms_engine.data.data_root(), "zenodo_7235858", "Battery Degradation Data")
    opts.IncludeExpt4 (1, 1) logical = false
    opts.RootExpt4 (1, 1) string = fullfile(bms_engine.data.data_root(), "zenodo_10637534", "Expt 4 - Drive Cycle Aging (Control)")
end

ranges = ["0-100", "0-30"];
range_dirs = ["0-100% SoC", "0-30% SoC"];
expts = [5, 1];
bases = [fullfile(opts.Root, "Timeseries Data from RPTs", range_dirs(1)), ...
    fullfile(opts.Root, "Timeseries Data from RPTs", range_dirs(2))];
if opts.IncludeExpt4
    ranges(end + 1) = "expt4";
    expts(end + 1) = 4;
    bases(end + 1) = fullfile(opts.RootExpt4, "Processed Timeseries Data");
end
% ageing temperatures of Expt 5 and Expt 1 (experiment_metadata.xlsx, Zenodo 10637534)
meta_temp = dictionary(["5A" "5B" "5C" "5D" "5E" "5F" "5G" "5H" "1A" "1B" "1J" "1D" "1E" "1F" "1K" "1L" "1M"], ...
    [10 10 10 25 25 40 40 40 10 10 10 25 25 25 40 40 40]);
cells = struct("soc_range", {}, "cell_id", {}, "expt", {}, "has_gitt25", {}, "has_gitt5", {}, "has_0p5c", {}, ...
    "ageing_temperature_c", {});
for r = 1:numel(ranges)
    base = bases(r);
    d = dir(fullfile(base, "0.1C Voltage Curves"));
    names = string({d([d.isdir]).name});
    names = names(~ismember(names, [".", ".."]));
    % folder "Cell A" or "cell A": take the trailing token as the cell letter
    ids = regexp(names, "^[Cc]ell\s+([A-Za-z]+)$", "tokens", "once");
    letters = strings(0, 1);
    for k = 1:numel(ids)
        if ~isempty(ids{k})
            letters(end + 1, 1) = upper(string(ids{k}{1})); %#ok<AGROW>
        end
    end
    letters = sort(unique(letters));
    for k = 1:numel(letters)
        id = letters(k);
        f01 = find_file(base, "0.1C Voltage Curves", expts(r), id, "0.1C discharge data");
        if f01 == ""
            continue
        end
        c = struct();
        c.soc_range = ranges(r);
        c.cell_id = id;
        c.expt = expts(r);
        c.has_gitt25 = find_file(base, "GITT Voltage Curves", expts(r), id, "25-pulse GITT 0.5C discharge data") ~= "";
        c.has_gitt5 = find_file(base, "GITT Voltage Curves", expts(r), id, "5-pulse GITT 0.5C discharge data") ~= "";
        c.has_0p5c = find_file(base, "0.5C Voltage Curves", expts(r), id, "0.5C discharge data") ~= "";
        if expts(r) == 4
            c.ageing_temperature_c = expt4_temperature(opts.RootExpt4, id);
        elseif isKey(meta_temp, expts(r) + id)
            c.ageing_temperature_c = meta_temp(expts(r) + id);
        else
            c.ageing_temperature_c = NaN;
        end
        cells(end + 1) = c; %#ok<AGROW>
    end
end
end


function temp_c = expt4_temperature(root4, id)
% chamber temperature from "Summary Data/Performance Summary/Expt 4 - cell X (<T>degC) - Processed Data.csv"
temp_c = NaN;
d = dir(fullfile(root4, "Summary Data", "Performance Summary", "Expt 4 - cell " + id + " (*degC) - Processed Data.csv"));
if ~isempty(d)
    tok = regexp(string(d(1).name), "\((\d+)degC\)", "tokens", "once");
    temp_c = str2double(tok(1));
end
end


function f = find_file(base, test_dir, expt, id, suffix)
% full path of the RPT0 file of the given test, or "" when absent (either folder spelling)
fname = sprintf("Expt %d - cell %s - RPT0 - %s.csv", expt, id, suffix);
f = "";
for prefix = ["Cell", "cell"]
    cand = fullfile(base, test_dir, prefix + " " + id, fname);
    if isfile(cand)
        f = string(cand);
        return
    end
end
end
