function spread = run_m50t_spread(opts)
%RUN_M50T_SPREAD Cell-to-cell spread (S5) of capacity, R0, R1 and tau1 over the Imperial BoL cells.
%   spread = bms_engine.ident.run_m50t_spread()
%   spread = bms_engine.ident.run_m50t_spread(OutDir = "runs/ident_m50t_spread")
%
%   For every cell returned by bms_engine.data.imperial_bol_cells (17 expected: 8 in the
%   "0-100" range = Expt 5, 9 in the "0-30" range = Expt 1) the RPT0 (beginning of life) data
%   is fitted the same way as stages S1..S3 of the identification study:
%     S1  fit_ocv on the RPT0 0.1C discharge          -> capacity_ah (C/10)
%     S2  fit_pulses on the RPT0 25-pulse GITT        -> R0(SOC), interpolated at SOC 0.5
%     S3  relaxation fit of the same pulses           -> R1(SOC), tau1(SOC) at SOC 0.5
%   Imperial's own extracted values ("Extracted Data - Main", RPT0 row: C/10 Capacity (mA.h)
%   and 0.1s Resistance (Ohms), taken from the pulse near 52 % SOC) are read for comparison.
%
%   Files: OutDir/spread.json (per-cell table, summary statistics, citation), spread.csv
%   (per-cell table) and spread_hist.png (histograms of capacity, R0, R1, tau1 coloured by
%   experiment). The summary holds mean, std, min, max, n and percent deviation
%   (100 * std / mean) for capacity and R0 (also R1 and tau1), for "0-100", "0-30" and "all".
%   These numbers are the measured basis for the per-cell PercentDeviation inputs of the pack.
%
%   opts.Cells (string array of "<range>:<id>", e.g. ["0-100:D", "0-30:A"]) restricts the run.

arguments
    opts.OutDir (1, 1) string = fullfile(bms_engine.repo_root(), "runs", "ident_m50t_spread")
    opts.Root (1, 1) string = fullfile(bms_engine.data.data_root(), "zenodo_7235858", "Battery Degradation Data")
    opts.Cells string = strings(0, 1)
    opts.Soc (1, 1) double = 0.5
end

t_start = tic;
out_dir = opts.OutDir;
if ~isfolder(out_dir)
    mkdir(out_dir);
end
cells = bms_engine.data.imperial_bol_cells(Root = opts.Root);
if ~isempty(opts.Cells)
    keys = string({cells.soc_range}) + ":" + string({cells.cell_id});
    cells = cells(ismember(keys, opts.Cells));
end
n = numel(cells);
fprintf("[run_m50t_spread] %d BoL cells\n", n);

rows = struct([]);
for k = 1:n
    c = cells(k);
    tk = tic;
    r = struct("soc_range", c.soc_range, "expt", c.expt, "cell_id", c.cell_id, "ageing_temp_c", NaN);
    c10 = bms_engine.data.imperial_rpt(c.soc_range, c.cell_id, 0, "0.1C", Root = opts.Root);
    [~, ~, cap] = bms_engine.ident.fit_ocv(c10);
    r.capacity_ah = cap;
    r.c10_file_charge_ah = c10.q_ah(end);
    r.r0_mohm = NaN; r.r1_mohm = NaN; r.tau1_s = NaN; r.n_pulses = NaN; r.v_before_first = NaN;
    r.r0_min_mohm = NaN; r.r0_max_mohm = NaN; r.r1_min_mohm = NaN; r.r1_max_mohm = NaN;
    r.tau1_min_s = NaN; r.tau1_max_s = NaN; r.relax_rmse_max_mv = NaN; r.soc_near_imperial = NaN; r.r0_near_imperial_mohm = NaN;
    if c.has_gitt25
        g25 = bms_engine.data.imperial_rpt(c.soc_range, c.cell_id, 0, "GITT25", Root = opts.Root);
        [pulses, info] = bms_engine.data.imperial_gitt_pulses(g25, cap);
        fp = bms_engine.ident.fit_pulses(pulses, FitRC = true);
        r.n_pulses = info.n_pulses;
        r.v_before_first = info.v_before_first;
        r.r0_mohm = 1e3 * interp1(fp.soc_bp, fp.r0_ohm, opts.Soc, "linear", "extrap");
        r.r1_mohm = 1e3 * interp1(fp.soc_bp, fp.r1_ohm, opts.Soc, "linear", "extrap");
        r.tau1_s = interp1(fp.soc_bp, fp.tau1_s, opts.Soc, "linear", "extrap");
        r.r0_min_mohm = 1e3 * min(fp.r0_ohm); r.r0_max_mohm = 1e3 * max(fp.r0_ohm);
        r.r1_min_mohm = 1e3 * min(fp.r1_ohm); r.r1_max_mohm = 1e3 * max(fp.r1_ohm);
        r.tau1_min_s = min(fp.tau1_s); r.tau1_max_s = max(fp.tau1_s);
        r.relax_rmse_max_mv = max(fp.rmse_relax_mv);
        % Imperial's 0.1 s resistance comes from the 12th pulse (about 52 % SOC): report our R0 at the pulse nearest to that SOC
        [~, j] = min(abs(fp.soc_bp - 0.52));
        r.soc_near_imperial = fp.soc_bp(j);
        r.r0_near_imperial_mohm = 1e3 * fp.r0_ohm(j);
    end
    [r.imperial_capacity_ah, r.imperial_r0_mohm, r.ageing_temp_c] = imperial_extracted(opts.Root, c);
    r.capacity_dev_pct = 100 * (r.capacity_ah / r.imperial_capacity_ah - 1);
    r.r0_dev_pct = 100 * (r.r0_near_imperial_mohm / r.imperial_r0_mohm - 1);
    r.elapsed_s = toc(tk);
    rows = [rows, r]; %#ok<AGROW>
    fprintf("  %-5s cell %s (Expt %d, aged at %2.0f C): cap %.4f Ah (Imperial %.4f, %+.2f %%), R0(%.0f%%) %.2f mOhm, R1 %.2f mOhm, tau1 %.1f s, R0@%.2f %.2f vs Imperial %.2f mOhm (%+.1f %%), %d pulses, %.1f s\n", ...
        c.soc_range, c.cell_id, c.expt, r.ageing_temp_c, r.capacity_ah, r.imperial_capacity_ah, r.capacity_dev_pct, 100 * opts.Soc, ...
        r.r0_mohm, r.r1_mohm, r.tau1_s, r.soc_near_imperial, r.r0_near_imperial_mohm, r.imperial_r0_mohm, r.r0_dev_pct, r.n_pulses, r.elapsed_s);
end

% ---- summary statistics by experiment and overall
groups = struct("name", ["0-100", "0-30", "all"], "expt", [5, 1, NaN]);
summary = struct([]);
for g = 1:3
    if g < 3
        m = string({rows.soc_range}) == groups.name(g);
    else
        m = true(1, numel(rows));
    end
    s = struct("group", groups.name(g), "n", nnz(m));
    s.capacity_ah = stats([rows(m).capacity_ah]);
    s.r0_mohm = stats([rows(m).r0_mohm]);
    s.r1_mohm = stats([rows(m).r1_mohm]);
    s.tau1_s = stats([rows(m).tau1_s]);
    s.imperial_capacity_ah = stats([rows(m).imperial_capacity_ah]);
    s.imperial_r0_mohm = stats([rows(m).imperial_r0_mohm]);
    summary = [summary, s]; %#ok<AGROW>
    fprintf("  [%s] n=%d capacity %.4f +/- %.4f Ah (%.4f..%.4f, %.2f %%), R0 %.2f +/- %.2f mOhm (%.2f..%.2f, %.2f %%), R1 %.2f +/- %.2f mOhm (%.2f %%), tau1 %.1f +/- %.1f s (%.1f %%)\n", ...
        s.group, s.n, s.capacity_ah.mean, s.capacity_ah.std, s.capacity_ah.min, s.capacity_ah.max, s.capacity_ah.pct_dev, ...
        s.r0_mohm.mean, s.r0_mohm.std, s.r0_mohm.min, s.r0_mohm.max, s.r0_mohm.pct_dev, ...
        s.r1_mohm.mean, s.r1_mohm.std, s.r1_mohm.pct_dev, s.tau1_s.mean, s.tau1_s.std, s.tau1_s.pct_dev);
end

% ---- files
spread = struct("label", "M50T cell-to-cell spread (S5), Imperial BoL cells RPT0", ...
    "dataset", "Kirkaldy et al., Battery Degradation Data, Zenodo 7235858 (CC BY 4.0), doi 10.5281/zenodo.7235858; paper doi 10.1021/acsaem.2c02047", ...
    "method", sprintf("S1 fit_ocv(RPT0 0.1C) -> capacity; S2/S3 fit_pulses(RPT0 25-pulse GITT) -> R0, R1, tau1 interpolated at SOC %.2f; Imperial values from 'Extracted Data - Main' RPT0 row", opts.Soc), ...
    "soc_eval", opts.Soc, "n_cells", numel(rows), "cells", rows, "summary", summary, ...
    "created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")), "elapsed_s", toc(t_start));
fid = fopen(fullfile(out_dir, "spread.json"), "w", "n", "UTF-8");
fwrite(fid, jsonencode(spread, "PrettyPrint", true), "char");
fclose(fid);
writetable(struct2table(rows), fullfile(out_dir, "spread.csv"));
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


function [cap_ah, r0_mohm, temp_c] = imperial_extracted(root, c)
%IMPERIAL_EXTRACTED RPT0 C/10 capacity and 0.1 s resistance from Imperial's "Extracted Data - Main" CSV.
cap_ah = NaN;
r0_mohm = NaN;
temp_c = NaN;
if c.soc_range == "0-100"
    sub = "0-100% SoC";
else
    sub = "0-30% SoC";
end
d = dir(fullfile(root, "Extracted Data - Main", sub, sprintf("Expt %d - cell %s (*degC) - Extracted Data.csv", c.expt, c.cell_id)));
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
col = struct("e5", [42 120 214] / 255, "e1", [235 104 52] / 255);     % blue: Expt 5 (0-100), orange: Expt 1 (0-30)
fig = figure("Visible", "off", "Color", "white", "Position", [100 100 1000 640]);
try
    fig.Theme = "light";
catch
end
tl = tiledlayout(fig, 2, 2, "TileSpacing", "compact", "Padding", "compact");
title(tl, sprintf("LG M50T cell-to-cell spread at beginning of life (Imperial, %d cells, RPT0)", numel(rows)), "FontWeight", "normal");
is5 = [rows.expt] == 5;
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
    % stacked counts per bin: Expt 5 at the bottom, Expt 1 on top (two fixed colours, no blending)
    n5 = histcounts(x(is5 & ok), edges);
    n1 = histcounts(x(~is5 & ok), edges);
    centers = 0.5 * (edges(1:end - 1) + edges(2:end));
    hb = bar(ax, centers, [n5; n1]', 1, "stacked", "EdgeColor", "white", "LineWidth", 1);
    hb(1).FaceColor = col.e5;
    hb(2).FaceColor = col.e1;
    hb(1).DisplayName = "Expt 5 (0-100 % SoC range)";
    hb(2).DisplayName = "Expt 1 (0-30 % SoC range)";
    xline(ax, mean(x(ok)), "-", "Color", [0.32 0.32 0.31], "LineWidth", 1, "HandleVisibility", "off");
    title(ax, sprintf("mean %.4g, std %.3g (%.2f %% of mean), n = %d", mean(x(ok)), std(x(ok)), 100 * std(x(ok)) / mean(x(ok)), nnz(ok)), ...
        "FontWeight", "normal", "FontSize", 9);
    xlabel(ax, panels{p, 2});
    ylabel(ax, "cells");
    ax.YAxis.TickValues = 0:1:max(1, max(n5 + n1));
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
