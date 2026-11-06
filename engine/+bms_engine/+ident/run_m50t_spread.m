function spread = run_m50t_spread(opts)
%RUN_M50T_SPREAD Cell-to-cell spread of capacity, R0 and the RC pairs over the Imperial BoL cells.
%   spread = bms_engine.ident.run_m50t_spread()
%   spread = bms_engine.ident.run_m50t_spread(OutDir = "runs/ident_m50t_spread")
%
%   For every cell returned by bms_engine.data.imperial_bol_cells(IncludeExpt4 = true) (25
%   expected: 8 in the "0-100" range = Expt 5 and 9 in the "0-30" range = Expt 1 of Zenodo
%   7235858, 8 of Expt 4 = soc_range "expt4" of Zenodo 10637534) the RPT0 (beginning of life)
%   data is fitted the same way as stages S1..S3 of the identification study:
%     S1  fit_ocv on the RPT0 0.1C discharge          -> capacity_ah (C/10)
%     S2  fit_pulses on the RPT0 25-pulse GITT        -> R0(onset SOC), interpolated at SOC 0.5
%     S3  relaxation fit of the same pulses           -> R1, tau1 (relaxation SOC, saturation
%                                                        factor) interpolated at SOC 0.5
%     S5  two-pair relaxation fit (whole rest)        -> R1, tau1, R2, tau2 of the two-pair
%                                                        model at SOC 0.5 (used pulses only),
%                                                        rc_total = R1 + R2 and the
%                                                        R-weighted time constant
%                                                        tau_mean = (R1 tau1 + R2 tau2) / (R1 + R2)
%   Imperial's own extracted values (RPT0 row: C/10 Capacity and 0.1s Resistance, from the
%   pulse near 52 % SOC) are read for comparison: Expt 1/5 from "Extracted Data - Main",
%   Expt 4 from "Summary Data/Performance Summary/Expt 4 - cell X (<T>degC) - Processed
%   Data.csv".
%
%   Files: OutDir/spread.json (per-cell table, summary statistics, citations, input file
%   SHA-256s, created_utc), spread.csv (per-cell table) and spread_hist.png (histograms of
%   capacity, R0, R1, tau1 coloured by experiment). The summary holds mean, std, min, max, n
%   and percent deviation (100 * std / mean) for capacity and R0 (also R1 and tau1), for the
%   groups "Expt 5 (0-100)", "Expt 1 (0-30)", "Expt 4" and "all". With opts.PlantFile (default
%   engine/plant/m50t_spread.json; "" to skip) the "all" percent deviations are written as the
%   plant spread file {n_cells, capacity_pct_std, r0_pct_std, r1_pct_std, tau1_pct_std,
%   rc_pct_std, tau_pct_std, two_rc {r1_pct_std, r2_pct_std, tau1_pct_std, tau2_pct_std},
%   rc_definition, source, citation, identified_from, groups}. The plant spread file is
%   deterministic: no creation time and no machine-dependent path (identified_from names the
%   generator, its options, the default output folder runs/ident_m50t_spread and the SHA-256
%   of every RPT0 C/10 and GITT file used), so a regeneration from unchanged code and data
%   gives the same bytes; the creation time stays in spread.json.
%   rc_pct_std / tau_pct_std are the spreads the job deviation
%   fields rc_pct / tau_pct draw from: ONE percent deviation scales every RC resistance (every
%   time constant) of a cell, so rc_pct_std is the percent spread of the two-pair total
%   resistance R1 + R2 and tau_pct_std that of the R-weighted time constant, both at SOC 0.5;
%   r1_pct_std / tau1_pct_std stay the one-pair (S3) values. These numbers are the measured basis for the per-cell
%   PercentDeviation inputs of the pack.
%
%   opts.Cells (string array of "<range>:<id>", e.g. ["0-100:D", "expt4:E"]) restricts the run.
%   opts.IncludeExpt4 (default true) adds the Expt 4 cells.

arguments
    opts.OutDir (1, 1) string = fullfile(bms_engine.repo_root(), "runs", "ident_m50t_spread")
    opts.Root (1, 1) string = fullfile(bms_engine.data.data_root(), "zenodo_7235858", "Battery Degradation Data")
    opts.Cells string = strings(0, 1)
    opts.Soc (1, 1) double = 0.5
    opts.IncludeExpt4 (1, 1) logical = true
    opts.RootExpt4 (1, 1) string = fullfile(bms_engine.data.data_root(), "zenodo_10637534", "Expt 4 - Drive Cycle Aging (Control)")
    opts.PlantFile (1, 1) string = fullfile(bms_engine.repo_root(), "engine", "plant", "m50t_spread.json")
end

t_start = tic;
out_dir = opts.OutDir;
if ~isfolder(out_dir)
    mkdir(out_dir);
end
cells = bms_engine.data.imperial_bol_cells(Root = opts.Root, IncludeExpt4 = opts.IncludeExpt4, RootExpt4 = opts.RootExpt4);
if ~isempty(opts.Cells)
    keys = string({cells.soc_range}) + ":" + string({cells.cell_id});
    cells = cells(ismember(keys, opts.Cells));
end
n = numel(cells);
fprintf("[run_m50t_spread] %d BoL cells\n", n);

rows = struct([]);
inputs = cell(1, n);
for k = 1:n
    c = cells(k);
    tk = tic;
    r = struct("soc_range", c.soc_range, "expt", c.expt, "cell_id", c.cell_id, "ageing_temp_c", NaN);
    root_c = opts.Root;
    if c.soc_range == "expt4"
        root_c = opts.RootExpt4;
    end
    c10 = bms_engine.data.imperial_rpt(c.soc_range, c.cell_id, 0, "0.1C", Root = root_c);
    inputs{k} = struct("cell", string(c.soc_range) + ":" + string(c.cell_id), "c10_sha256", string(c10.sha256), "gitt25_sha256", "");
    [~, ~, cap] = bms_engine.ident.fit_ocv(c10);
    r.capacity_ah = cap;
    r.c10_file_charge_ah = c10.q_ah(end);
    r.r0_mohm = NaN; r.r1_mohm = NaN; r.tau1_s = NaN; r.n_pulses = NaN; r.v_before_first = NaN;
    r.r0_min_mohm = NaN; r.r0_max_mohm = NaN; r.r1_min_mohm = NaN; r.r1_max_mohm = NaN;
    r.tau1_min_s = NaN; r.tau1_max_s = NaN; r.relax_rmse_max_mv = NaN; r.soc_near_imperial = NaN; r.r0_near_imperial_mohm = NaN;
    r.r1_2rc_mohm = NaN; r.r2_mohm = NaN; r.tau1_2rc_s = NaN; r.tau2_s = NaN; r.rc_total_mohm = NaN; r.tau_mean_s = NaN; r.two_rc_relax_rmse_max_mv = NaN;
    if c.has_gitt25
        g25 = bms_engine.data.imperial_rpt(c.soc_range, c.cell_id, 0, "GITT25", Root = root_c);
        inputs{k}.gitt25_sha256 = string(g25.sha256);
        [pulses, info] = bms_engine.data.imperial_gitt_pulses(g25, cap);
        fp = bms_engine.ident.fit_pulses(pulses, FitRC = true, FitRC2 = true, CapacityAh = cap);
        r.n_pulses = info.n_pulses;
        r.v_before_first = info.v_before_first;
        r.r0_mohm = 1e3 * interp1(fp.soc_bp, fp.r0_ohm, opts.Soc, "linear", "extrap");
        r.r1_mohm = 1e3 * interp1(fp.soc_rc_bp, fp.r1_ohm, opts.Soc, "linear", "extrap");
        r.tau1_s = interp1(fp.soc_rc_bp, fp.tau1_s, opts.Soc, "linear", "extrap");
        r.r0_min_mohm = 1e3 * min(fp.r0_ohm); r.r0_max_mohm = 1e3 * max(fp.r0_ohm);
        r.r1_min_mohm = 1e3 * min(fp.r1_ohm); r.r1_max_mohm = 1e3 * max(fp.r1_ohm);
        r.tau1_min_s = min(fp.tau1_s); r.tau1_max_s = max(fp.tau1_s);
        r.relax_rmse_max_mv = max(fp.rmse_relax_mv);
        tw = fp.two_rc;
        u = fp.rc_used & all(isfinite(tw.r_ohm), 1) & all(isfinite(tw.tau_s), 1);
        if tw.fitted && nnz(u) >= 2
            x = fp.soc_rc_bp(u);
            r.r1_2rc_mohm = 1e3 * interp1(x, tw.r_ohm(1, u), opts.Soc, "linear", "extrap");
            r.r2_mohm = 1e3 * interp1(x, tw.r_ohm(2, u), opts.Soc, "linear", "extrap");
            r.tau1_2rc_s = interp1(x, tw.tau_s(1, u), opts.Soc, "linear", "extrap");
            r.tau2_s = interp1(x, tw.tau_s(2, u), opts.Soc, "linear", "extrap");
            r.rc_total_mohm = r.r1_2rc_mohm + r.r2_mohm;
            r.tau_mean_s = (r.r1_2rc_mohm * r.tau1_2rc_s + r.r2_mohm * r.tau2_s) / r.rc_total_mohm;
            r.two_rc_relax_rmse_max_mv = max(tw.rmse_relax_mv(u));
        end
        % Imperial's 0.1 s resistance comes from the 12th pulse (about 52 % SOC): report our R0 at the pulse nearest to that SOC
        [~, j] = min(abs(fp.soc_bp - 0.52));
        r.soc_near_imperial = fp.soc_bp(j);
        r.r0_near_imperial_mohm = 1e3 * fp.r0_ohm(j);
    end
    [r.imperial_capacity_ah, r.imperial_r0_mohm, r.ageing_temp_c] = imperial_extracted(opts.Root, opts.RootExpt4, c);
    r.capacity_dev_pct = 100 * (r.capacity_ah / r.imperial_capacity_ah - 1);
    r.r0_dev_pct = 100 * (r.r0_near_imperial_mohm / r.imperial_r0_mohm - 1);
    r.elapsed_s = toc(tk);
    rows = [rows, r]; %#ok<AGROW>
    fprintf("  %-5s cell %s (Expt %d, aged at %2.0f C): cap %.4f Ah (Imperial %.4f, %+.2f %%), R0(%.0f%%) %.2f mOhm, R1 %.2f mOhm, tau1 %.1f s, R0@%.2f %.2f vs Imperial %.2f mOhm (%+.1f %%), %d pulses, %.1f s\n", ...
        c.soc_range, c.cell_id, c.expt, r.ageing_temp_c, r.capacity_ah, r.imperial_capacity_ah, r.capacity_dev_pct, 100 * opts.Soc, ...
        r.r0_mohm, r.r1_mohm, r.tau1_s, r.soc_near_imperial, r.r0_near_imperial_mohm, r.imperial_r0_mohm, r.r0_dev_pct, r.n_pulses, r.elapsed_s);
end

% ---- summary statistics by experiment and overall
groups = struct("name", ["Expt 5 (0-100)", "Expt 1 (0-30)", "Expt 4", "all"], "expt", [5, 1, 4, NaN]);
summary = struct([]);
for g = 1:numel(groups.name)
    if ~isnan(groups.expt(g))
        m = [rows.expt] == groups.expt(g);
    else
        m = true(1, numel(rows));
    end
    if ~any(m)
        continue
    end
    s = struct("group", groups.name(g), "expt", groups.expt(g), "n", nnz(m));
    s.capacity_ah = stats([rows(m).capacity_ah]);
    s.r0_mohm = stats([rows(m).r0_mohm]);
    s.r1_mohm = stats([rows(m).r1_mohm]);
    s.tau1_s = stats([rows(m).tau1_s]);
    s.r1_2rc_mohm = stats([rows(m).r1_2rc_mohm]);
    s.r2_mohm = stats([rows(m).r2_mohm]);
    s.tau1_2rc_s = stats([rows(m).tau1_2rc_s]);
    s.tau2_s = stats([rows(m).tau2_s]);
    s.rc_total_mohm = stats([rows(m).rc_total_mohm]);
    s.tau_mean_s = stats([rows(m).tau_mean_s]);
    s.imperial_capacity_ah = stats([rows(m).imperial_capacity_ah]);
    s.imperial_r0_mohm = stats([rows(m).imperial_r0_mohm]);
    summary = [summary, s]; %#ok<AGROW>
    fprintf("  [%s] n=%d capacity %.4f +/- %.4f Ah (%.4f..%.4f, %.2f %%), R0 %.2f +/- %.2f mOhm (%.2f..%.2f, %.2f %%), R1 %.2f +/- %.2f mOhm (%.2f %%), tau1 %.1f +/- %.1f s (%.1f %%)\n", ...
        s.group, s.n, s.capacity_ah.mean, s.capacity_ah.std, s.capacity_ah.min, s.capacity_ah.max, s.capacity_ah.pct_dev, ...
        s.r0_mohm.mean, s.r0_mohm.std, s.r0_mohm.min, s.r0_mohm.max, s.r0_mohm.pct_dev, ...
        s.r1_mohm.mean, s.r1_mohm.std, s.r1_mohm.pct_dev, s.tau1_s.mean, s.tau1_s.std, s.tau1_s.pct_dev);
    fprintf("      two pairs: R1 %.2f mOhm (%.2f %%), R2 %.2f mOhm (%.2f %%), tau1 %.1f s (%.2f %%), tau2 %.0f s (%.2f %%); R1 + R2 %.2f mOhm (%.2f %%), R-weighted tau %.0f s (%.2f %%)\n", ...
        s.r1_2rc_mohm.mean, s.r1_2rc_mohm.pct_dev, s.r2_mohm.mean, s.r2_mohm.pct_dev, s.tau1_2rc_s.mean, s.tau1_2rc_s.pct_dev, ...
        s.tau2_s.mean, s.tau2_s.pct_dev, s.rc_total_mohm.mean, s.rc_total_mohm.pct_dev, s.tau_mean_s.mean, s.tau_mean_s.pct_dev);
end

% ---- files
cite = bms_engine.data.citation("7235858", "RPT0 records of the Expt 1 (0-30 % SoC range) and Expt 5 (0-100 % SoC range) cells of the spread; paper doi 10.1021/acsaem.2c02047");
if opts.IncludeExpt4
    cite = cite + " " + bms_engine.data.citation("10637534", "RPT0 records of the Expt 4 cells of the spread; paper doi 10.1016/j.jpowsour.2024.234185");
end
spread = struct("label", "M50T cell-to-cell spread (S5), Imperial BoL cells RPT0", ...
    "dataset", "Kirkaldy et al., Zenodo 7235858 (doi 10.5281/zenodo.7235858, CC BY 4.0; paper doi 10.1021/acsaem.2c02047)" + ...
        "; Expt 4 cells: Kirkaldy et al., Zenodo 10637534 (doi 10.5281/zenodo.10637534, CC BY 4.0; paper doi 10.1016/j.jpowsour.2024.234185); full citations in citation", ...
    "method", sprintf("S1 fit_ocv(RPT0 0.1C) -> capacity; S2/S3 fit_pulses(RPT0 25-pulse GITT, saturation factor and relaxation SOC) -> R0, R1, tau1 interpolated at SOC %.2f; S5 two-pair fit (whole rest, used pulses only) -> R1, tau1, R2, tau2, R1 + R2 and the R-weighted tau at the same SOC; Imperial values from the RPT0 row of 'Extracted Data - Main' (Expt 1/5) or the Performance Summary (Expt 4)", opts.Soc), ...
    "citation", cite, ...
    "soc_eval", opts.Soc, "n_cells", numel(rows), "cells", rows, "summary", summary, "inputs", {inputs}, ...
    "created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")), "elapsed_s", toc(t_start));
fid = fopen(fullfile(out_dir, "spread.json"), "w", "n", "UTF-8");
fwrite(fid, jsonencode(spread, "PrettyPrint", true), "char");
fclose(fid);
writetable(struct2table(rows), fullfile(out_dir, "spread.csv"));
if strlength(opts.PlantFile) > 0
    a = summary(string({summary.group}) == "all");
    gs = struct([]);
    for s = summary
        gs = [gs, struct("group", s.group, "n", s.n, "capacity_pct_std", s.capacity_ah.pct_dev, "r0_pct_std", s.r0_mohm.pct_dev, ...
            "r1_pct_std", s.r1_mohm.pct_dev, "tau1_pct_std", s.tau1_s.pct_dev, ...
            "rc_pct_std", s.rc_total_mohm.pct_dev, "tau_pct_std", s.tau_mean_s.pct_dev)]; %#ok<AGROW>
    end
    pf = struct("n_cells", a.n, "capacity_pct_std", a.capacity_ah.pct_dev, "r0_pct_std", a.r0_mohm.pct_dev, ...
        "r1_pct_std", a.r1_mohm.pct_dev, "tau1_pct_std", a.tau1_s.pct_dev, ...
        "rc_pct_std", a.rc_total_mohm.pct_dev, "tau_pct_std", a.tau_mean_s.pct_dev, ...
        "two_rc", struct("r1_pct_std", a.r1_2rc_mohm.pct_dev, "r2_pct_std", a.r2_mohm.pct_dev, "tau1_pct_std", a.tau1_2rc_s.pct_dev, ...
            "tau2_pct_std", a.tau2_s.pct_dev, "n", a.rc_total_mohm.n), ...
        "rc_definition", "rc_pct_std = 100 * std / mean of R1 + R2 (two-pair fit) at the SOC below; tau_pct_std = the same for (R1 tau1 + R2 tau2) / (R1 + R2); one job percent deviation scales every RC resistance (time constant) of a cell", ...
        "source", sprintf("RPT0 spread of %d Imperial LG M50T BoL cells (Kirkaldy et al.: Expt 1, 5: Zenodo 7235858, doi 10.5281/zenodo.7235858; Expt 4: Zenodo 10637534, doi 10.5281/zenodo.10637534; CC BY 4.0), 100 * std / mean, R0/R1/tau1 (one pair) and R1 + R2 / R-weighted tau (two pairs) at SOC %.2f, bms_engine.ident.run_m50t_spread", a.n, opts.Soc), ...
        "citation", spread.citation, ...
        "identified_from", struct("generator", "bms_engine.ident.run_m50t_spread", "study_folder", "runs/ident_m50t_spread", ...
            "options", struct("Soc", opts.Soc, "IncludeExpt4", opts.IncludeExpt4, "Cells", {cellstr(reshape(opts.Cells, 1, []))}), ...
            "inputs", {inputs}, ...
            "note", "Deterministic: this file holds no creation time and no machine-dependent path. study_folder is the default OutDir of run_m50t_spread (repo-relative), where the canonical regeneration keeps spread.json (with its created_utc); inputs are the SHA-256 of the RPT0 C/10 and 25-pulse GITT files of every cell; a regeneration from unchanged code and data gives the same bytes whatever OutDir and PlantFile are."), ...
        "groups", {num2cell(gs)});
    plant_folder = fileparts(char(opts.PlantFile));
    if ~isempty(plant_folder) && ~isfolder(plant_folder)
        mkdir(plant_folder);
    end
    fid = fopen(opts.PlantFile, "w", "n", "UTF-8");
    assert(fid > 0, "run_m50t_spread: cannot write %s", opts.PlantFile);
    fwrite(fid, jsonencode(pf, "PrettyPrint", true), "char");
    fclose(fid);
    fprintf("[run_m50t_spread] plant spread file -> %s\n", opts.PlantFile);
end
plot_hist(rows, fullfile(out_dir, "spread_hist.png"), opts.Soc);
fprintf("[run_m50t_spread] %d cells in %.1f s -> %s\n", numel(rows), spread.elapsed_s, out_dir);
end


function s = stats(x)
x = x(~isnan(x));
if isempty(x)
    s = struct("mean", NaN, "std", NaN, "min", NaN, "max", NaN, "pct_dev", NaN, "n", 0);
    return
end
s = struct("mean", mean(x), "std", std(x), "min", min(x), "max", max(x), "pct_dev", 100 * std(x) / mean(x), "n", numel(x));
end


function [cap_ah, r0_mohm, temp_c] = imperial_extracted(root, root4, c)
%IMPERIAL_EXTRACTED RPT0 C/10 capacity and 0.1 s resistance from Imperial's extracted-data CSV
%   ("Extracted Data - Main" for Expt 1/5, the Performance Summary for Expt 4).
cap_ah = NaN;
r0_mohm = NaN;
temp_c = NaN;
if c.soc_range == "expt4"
    d = dir(fullfile(root4, "Summary Data", "Performance Summary", sprintf("Expt 4 - cell %s (*degC) - Processed Data.csv", c.cell_id)));
else
    if c.soc_range == "0-100"
        sub = "0-100% SoC";
    else
        sub = "0-30% SoC";
    end
    d = dir(fullfile(root, "Extracted Data - Main", sub, sprintf("Expt %d - cell %s (*degC) - Extracted Data.csv", c.expt, c.cell_id)));
end
if isempty(d)
    return
end
tok = regexp(d(1).name, "\((\d+)degC\)", "tokens", "once");
if ~isempty(tok)
    temp_c = str2double(tok{1});
end
T = readtable(fullfile(d(1).folder, d(1).name), "VariableNamingRule", "preserve");
names = string(T.Properties.VariableNames);
k_cap = find(contains(names, "C/10 Capacity"), 1);
k_r = find(contains(names, "0.1s Resistance"), 1);
k_set = find(names == "Ageing Sets", 1);
if isempty(k_set)
    row = 1;
else
    row = find(T.(names(k_set)) == 0, 1);
end
if ~isempty(k_cap) && ~isempty(row)
    cap_ah = T.(names(k_cap))(row) / 1000;
end
if ~isempty(k_r) && ~isempty(row)
    r0_mohm = 1e3 * T.(names(k_r))(row);
end
end


function plot_hist(rows, file, soc)
%PLOT_HIST Small multiples: capacity, R0, R1, tau1 histograms, one fixed colour per experiment.
col = struct("e5", [42 120 214] / 255, "e1", [235 104 52] / 255, "e4", [46 160 110] / 255);     % blue: Expt 5, orange: Expt 1, green: Expt 4
fig = figure("Visible", "off", "Color", "white", "Position", [100 100 1000 640]);
try
    fig.Theme = "light";
catch
end
tl = tiledlayout(fig, 2, 2, "TileSpacing", "compact", "Padding", "compact");
title(tl, sprintf("LG M50T cell-to-cell spread at beginning of life (Imperial, %d cells, RPT0)", numel(rows)), "FontWeight", "normal");
is5 = [rows.expt] == 5;
is4 = [rows.expt] == 4;
is1 = [rows.expt] == 1;
panels = {"capacity_ah", "C/10 capacity [Ah]"; "r0_mohm", sprintf("R0 at %.0f %% SOC [mOhm]", 100 * soc); ...
    "r1_mohm", sprintf("R1 at %.0f %% SOC [mOhm]", 100 * soc); "tau1_s", sprintf("tau1 at %.0f %% SOC [s]", 100 * soc)};
for p = 1:4
    ax = nexttile(tl);
    x = [rows.(panels{p, 1})];
    ok = ~isnan(x);
    edges = linspace(min(x(ok)), max(x(ok)), 9);
    if edges(1) == edges(end)
        edges = edges(1) + [-0.5 0.5];
    end
    hold(ax, "on");
    % stacked counts per bin: Expt 5, Expt 1, Expt 4 (three fixed colours, no blending)
    n5 = histcounts(x(is5 & ok), edges);
    n1 = histcounts(x(is1 & ok), edges);
    n4 = histcounts(x(is4 & ok), edges);
    centers = 0.5 * (edges(1:end - 1) + edges(2:end));
    hb = bar(ax, centers, [n5; n1; n4]', 1, "stacked", "EdgeColor", "white", "LineWidth", 1);
    hb(1).FaceColor = col.e5;
    hb(2).FaceColor = col.e1;
    hb(3).FaceColor = col.e4;
    hb(1).DisplayName = "Expt 5 (0-100 % SoC range)";
    hb(2).DisplayName = "Expt 1 (0-30 % SoC range)";
    hb(3).DisplayName = "Expt 4 (WLTP drive cycle)";
    xline(ax, mean(x(ok)), "-", "Color", [0.32 0.32 0.31], "LineWidth", 1, "HandleVisibility", "off");
    title(ax, sprintf("mean %.4g, std %.3g (%.2f %% of mean), n = %d", mean(x(ok)), std(x(ok)), 100 * std(x(ok)) / mean(x(ok)), nnz(ok)), ...
        "FontWeight", "normal", "FontSize", 9);
    xlabel(ax, panels{p, 2});
    ylabel(ax, "cells");
    ax.YAxis.TickValues = 0:1:max(1, max(n5 + n1 + n4));
    ax.XLim = [edges(1) - 0.5 * (edges(2) - edges(1)), edges(end) + 0.5 * (edges(2) - edges(1))];
    grid(ax, "on");
    ax.GridAlpha = 0.15;
    box(ax, "off");
    if p == 1
        legend(ax, "Location", "northeast", "FontSize", 8, "Box", "off");
    end
end
exportgraphics(fig, file, "Resolution", 130);
close(fig);
end
