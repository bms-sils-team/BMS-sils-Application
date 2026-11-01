function cells = imperial_bol_cells(opts)
%IMPERIAL_BOL_CELLS Cells of the Imperial M50T dataset that have a beginning-of-life RPT0.
%   cells = bms_engine.data.imperial_bol_cells()
%   cells = bms_engine.data.imperial_bol_cells(Root = "...")
%
%   Scans both SoC ranges ("0-100" = Expt 5, "0-30" = Expt 1) and returns a struct array
%   with one element per cell whose RPT0 0.1C discharge file exists (17 expected: 8 + 9):
%     soc_range   "0-100" | "0-30"
%     cell_id     cell letter
%     expt        5 | 1
%     has_gitt25  RPT0 25-pulse GITT file present
%     has_gitt5   RPT0 5-pulse GITT file present
%     has_0p5c    RPT0 0.5C discharge file present
%   opts.Root as in imperial_rpt. Elements are ordered 0-100 first, then 0-30, cells A..Z.

arguments
    opts.Root (1, 1) string = fullfile(bms_engine.data.data_root(), "zenodo_7235858", "Battery Degradation Data")
end

ranges = ["0-100", "0-30"];
range_dirs = ["0-100% SoC", "0-30% SoC"];
expts = [5, 1];
cells = struct("soc_range", {}, "cell_id", {}, "expt", {}, "has_gitt25", {}, "has_gitt5", {}, "has_0p5c", {});
for r = 1:numel(ranges)
    base = fullfile(opts.Root, "Timeseries Data from RPTs", range_dirs(r));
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
        cells(end + 1) = c; %#ok<AGROW>
    end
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
