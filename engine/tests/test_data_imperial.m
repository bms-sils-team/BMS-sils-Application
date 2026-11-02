% Checks of the Imperial M50T loaders (bms_engine.data.*) against the real Zenodo 7235858
% files for Expt 5 cell A: RPT0 0.1C, 0.5C, 25-pulse and 5-pulse GITT, RPT1 hybrid pulse.
% Asserts the loader sign/units, the C/10 capacity against Imperial's extracted value, the
% pulse count and the 0.1 s resistance, the charge segment, and the BoL cell inventory.
% Writes a 2x2 diagnostic figure to runs/data_checks/imperial_cellA_rpt0.png.
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_data_imperial.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
out_dir = fullfile(repo, "runs", "data_checks");
if ~isfolder(out_dir)
    mkdir(out_dir);
end

root = bms_engine.data.data_root();
fprintf("data root: %s\n", root);
assert(isfolder(fullfile(root, "zenodo_7235858")), "dataset folder not found under %s", root);

% ---- load the five records
tic;
c10 = bms_engine.data.imperial_rpt("0-100", "A", 0, "0.1C");
c2 = bms_engine.data.imperial_rpt("0-100", "A", 0, "0.5C");
g25 = bms_engine.data.imperial_rpt("0-100", "A", 0, "GITT25");
g5 = bms_engine.data.imperial_rpt("0-100", "A", 0, "GITT5");
hyb = bms_engine.data.imperial_rpt("0-100", "A", 1, "HYB0.5C");
fprintf("loaded 5 records in %.1f s\n", toc);
recs = {c10, c2, g25, g5, hyb};
names = ["0.1C", "0.5C", "GITT25", "GITT5", "HYB0.5C"];
for k = 1:numel(recs)
    r = recs{k};
    assert(r.t(1) == 0 && all(diff(r.t) > 0), "%s: time not rebased or not monotone", names(k));
    assert(iscolumn(r.t) && iscolumn(r.i) && iscolumn(r.v) && iscolumn(r.q_ah) && iscolumn(r.temp_c), "%s: columns expected", names(k));
    assert(~any(isnan(r.v)) && ~any(isnan(r.t)), "%s: NaN left in t or v", names(k));
    assert(strlength(r.sha256) == 64, "%s: sha256 must be 64 hex chars", names(k));
    assert(r.source.doi == "10.5281/zenodo.7235858" && r.source.expt == 5, "%s: source metadata", names(k));
    fprintf("  %-8s n=%7d dropped=%d dur=%9.1f s  i=[%7.3f %7.3f] A  v=[%.4f %.4f] V  T=[%.1f %.1f] degC  sha=%s\n", ...
        names(k), r.n, r.n_dropped, r.t(end), min(r.i), max(r.i), min(r.v), max(r.v), min(r.temp_c), max(r.temp_c), extractBefore(r.sha256, 13));
end

% (a) discharge current negative, 0.1C mean within 2 % of 0.5 A
assert(all(c10.i < 0), "(a) 0.1C record must be pure discharge (negative current)");
assert(all(c2.i < 0), "(a) 0.5C record must be pure discharge");
assert(abs(abs(mean(c10.i)) / 0.5 - 1) < 0.02, "(a) 0.1C mean current %.4f A not within 2 %% of 0.5 A", mean(c10.i));
assert(abs(abs(mean(c2.i)) / 2.5 - 1) < 0.02, "(a) 0.5C mean current %.4f A not within 2 %% of 2.5 A", mean(c2.i));
assert(abs(abs(mean(hyb.i)) / 2.5 - 1) < 0.02 && min(hyb.i) < -3.5 && max(hyb.i) > -1.5, "(a) hybrid baseline/pulse currents unexpected");
fprintf("(a) PASS  mean i: 0.1C %.4f A, 0.5C %.4f A, HYB0.5C %.4f A\n", mean(c10.i), mean(c2.i), mean(hyb.i));

% (b) capacity from fit_ocv against Imperial's extracted C/10 capacity and the file Charge column
[soc_bp, ocv_v, cap_c10] = bms_engine.ident.fit_ocv(c10);
q_file = c10.q_ah(end);
assert(abs(cap_c10 / 4.87888 - 1) < 0.003, "(b) C/10 capacity %.5f Ah not within 0.3 %% of 4.87888 Ah", cap_c10);
assert(abs(cap_c10 / q_file - 1) < 0.005, "(b) C/10 capacity %.5f Ah not within 0.5 %% of file charge %.5f Ah", cap_c10, q_file);
assert(ocv_v(end) > 4.1 && ocv_v(1) < 2.6, "(b) OCV table ends unexpected: %.3f .. %.3f V", ocv_v(1), ocv_v(end));
[~, ~, cap_c2] = bms_engine.ident.fit_ocv(c2);
fprintf("(b) PASS  C/10 capacity %.5f Ah (Imperial 4.87888, file %.5f); C/2 capacity %.5f Ah (file %.5f)\n", cap_c10, q_file, cap_c2, c2.q_ah(end));

% (c) pulse counts
[p25, info25] = bms_engine.data.imperial_gitt_pulses(g25, cap_c10);
[p5, info5] = bms_engine.data.imperial_gitt_pulses(g5, cap_c10);
assert(info25.n_pulses == 25, "(c) expected 25 pulses in GITT25, found %d", info25.n_pulses);
assert(info5.n_pulses == 5, "(c) expected 5 pulses in GITT5, found %d", info5.n_pulses);
assert(isequal(sort(fieldnames(p25)), sort(["soc"; "i_pulse"; "v_before"; "v_step"; "t_relax"; "v_relax"; "duration_s"])), "(c) pulse fields");
assert(isequal([p25.duration_s], info25.duration_s(:)'), "(c) pulse duration_s must equal info.duration_s");
assert(all([p25.i_pulse] < -2.4 & [p25.i_pulse] > -2.6), "(c) GITT25 pulse currents not about -2.5 A");
assert(all(diff([p25.soc]) < 0) && p25(1).soc == 1, "(c) GITT25 SOC must start at 1 and fall");
assert(all([p25.soc] > -0.02), "(c) GITT25 SOC fell below 0: %.3f (capacity mismatch?)", min([p25.soc]));
fprintf("(c) PASS  GITT25: %d pulses, durations %.1f..%.1f s (last %.1f s), dt last-rest->onset %.3f..%.3f s, SOC %.3f..%.3f\n", ...
    info25.n_pulses, min(info25.duration_s(1:end-1)), max(info25.duration_s(1:end-1)), info25.duration_s(end), ...
    min(info25.dt_step_s), max(info25.dt_step_s), max(info25.soc), min(info25.soc));
fprintf("          GITT5 : %d pulses, durations %s s, SOC %s\n", info5.n_pulses, mat2str(round(info5.duration_s', 1)), mat2str(round(info5.soc', 3)));

% (d) R0 at the pulse nearest 52 % SOC vs Imperial's 0.1 s resistance 0.025899 Ohm
fit25 = bms_engine.ident.fit_pulses(p25, FitRC = false);
[~, k52] = min(abs(fit25.soc_bp - 0.52));
r0_52 = fit25.r0_ohm(k52);
r0_ref = 0.025898870;
% independent re-derivation (2026-11-02, Python) gives +0.18 % for this cell and |dev| < 0.2 %
% for all 17 BoL cells at the GITT25 pulse nearest SOC 0.52, so 2 % is a loose bound
assert(abs(r0_52 / r0_ref - 1) < 0.02, "(d) R0 at SOC %.3f = %.5f Ohm, not within 2 %% of %.6f Ohm", fit25.soc_bp(k52), r0_52, r0_ref);
fprintf("(d) PASS  R0 at SOC %.3f = %.5f Ohm (Imperial 0.1 s resistance %.6f, %+.1f %%); R0 range %.4f..%.4f Ohm\n", ...
    fit25.soc_bp(k52), r0_52, r0_ref, 100 * (r0_52 / r0_ref - 1), min(fit25.r0_ohm), max(fit25.r0_ohm));

% (e) v_before of the first GITT25 pulse (rested after the CC-CV charge)
assert(info25.v_before_first > 4.15 && info25.v_before_first < 4.20, "(e) first pulse v_before %.4f V outside 4.15..4.20 V", info25.v_before_first);
fprintf("(e) PASS  GITT25 first pulse v_before %.4f V, v_step %.4f V; GITT5 first pulse v_before %.4f V\n", ...
    info25.v_before_first, p25(1).v_step, info5.v_before_first);

% (f) charge segment of GITT5
seg5 = bms_engine.data.imperial_charge_segment(g5);
assert(seg5.v_end > 4.18 && seg5.v_end < 4.21, "(f) GITT5 charge segment ends at %.4f V, outside 4.18..4.21 V", seg5.v_end);
assert(abs(seg5.i_end) < 0.05, "(f) GITT5 charge segment must end with |i| < 0.05 A, got %.4f A", seg5.i_end);
assert(seg5.i_cv_cutoff < 0.1 && seg5.i_cv_cutoff >= 0.05, "(f) CV cut-off current %.4f A not in [0.05, 0.1) A", seg5.i_cv_cutoff);
assert(seg5.ah_charged > 4.2 && seg5.ah_charged < 5.0, "(f) GITT5 Ah charged %.4f outside 4.2..5.0 Ah", seg5.ah_charged);
assert(seg5.t(1) == 0 && max(seg5.i) > 1.4 && max(seg5.i) < 1.6, "(f) charge segment must start at 0 with a 1.5 A CC phase");
seg25 = bms_engine.data.imperial_charge_segment(g25);
fprintf("(f) PASS  GITT5 charge: %.4f Ah, %.0f s, CV cut-off %.4f A at %.4f V, rest %.0f s, end %.4f V / %.4f A; GITT25 charge %.4f Ah from %.4f V\n", ...
    seg5.ah_charged, seg5.t(end), seg5.i_cv_cutoff, seg5.v_cv_cutoff, seg5.rest_s, seg5.v_end, seg5.i_end, seg25.ah_charged, g25.v(1));

% (g) BoL cell inventory
cells = bms_engine.data.imperial_bol_cells();
assert(numel(cells) == 17, "(g) expected 17 BoL cells, found %d", numel(cells));
assert(nnz([cells.soc_range] == "0-100") == 8 && nnz([cells.soc_range] == "0-30") == 9, "(g) expected 8 + 9 cells");
assert(all([cells.has_gitt25]) && all([cells.has_gitt5]) && all([cells.has_0p5c]), "(g) every BoL cell should have RPT0 GITT25, GITT5 and 0.5C files");
fprintf("(g) PASS  %d BoL cells: 0-100 %s; 0-30 %s\n", numel(cells), strjoin([cells([cells.soc_range] == "0-100").cell_id], ""), strjoin([cells([cells.soc_range] == "0-30").cell_id], ""));

% missing file must raise a clear error
try
    bms_engine.data.imperial_rpt("0-100", "A", 0, "HYB0.5C");    % hybrid tests exist on odd RPTs only
    error("test:unreachable", "missing file did not raise");
catch err
    assert(err.identifier == "bms_engine:data:missingFile", "unexpected error for a missing file: %s", err.message);
end
fprintf("missing-file error OK: %s\n", "bms_engine:data:missingFile");

% (h) loader robustness on a synthetic file: columns mapped by header name (shuffled order, BOM),
% NaN rows dropped, 0.002 s jitter kept, backward time jump dropped with a warning, units checked
syn_root = string(tempname);
syn_dir = fullfile(syn_root, "Timeseries Data from RPTs", "0-30% SoC", "0.1C Voltage Curves", "cell Z");
mkdir(syn_dir);
syn = fullfile(syn_dir, "Expt 1 - cell Z - RPT0 - 0.1C discharge data.csv");
fid = fopen(syn, "w", "n", "UTF-8");
fprintf(fid, "%s", char(65279));
fprintf(fid, "Temperature (degC),Current (mA),Time (s),Charge (mA.h),Voltage (V)\n");
fprintf(fid, "25,-500,100.0,0,4.1\n25,-500,101.0,0.1,4.09\n25,-500,101.002,0.1,4.089\n25,,102.0,0.2,4.08\n");
fprintf(fid, "25,-500,103.0,0.3,NaN\n25,-500,104.0,0.4,4.07\n25,-500,103.5,0.4,4.069\n25,-500,104.0,0.4,4.068\n25,-500,105.0,0.5,4.06\n");
fclose(fid);
w_state = warning("off", "bms_engine:data:nonMonotoneTime");
lastwarn("");
rs = bms_engine.data.imperial_rpt("0-30", "z", 0, "0.1C", Root = syn_root);
[~, wid] = lastwarn();
warning(w_state);
assert(max(abs(rs.t' - [0 1 1.002 4 5])) < 1e-9 && rs.t0_file == 100, "(h) time rebasing / backstep removal wrong: %s", mat2str(rs.t'));
assert(isequal(rs.i', -0.5 * ones(1, 5)) && isequal(rs.v', [4.1 4.09 4.089 4.07 4.06]) && all(rs.temp_c == 25), "(h) columns not mapped by name");
assert(rs.n_dropped == 2 && rs.n_backstep == 2 && wid == "bms_engine:data:nonMonotoneTime", "(h) dropped %d / backstep %d / warning '%s'", rs.n_dropped, rs.n_backstep, wid);
fid = fopen(syn, "w", "n", "UTF-8");
fprintf(fid, "Time (s),Voltage (V),Current (A),Charge (mA.h),Temperature (degC)\n1,4,-0.5,0,25\n2,4,-0.5,0,25\n");
fclose(fid);
try
    bms_engine.data.imperial_rpt("0-30", "Z", 0, "0.1C", Root = syn_root);
    error("test:unreachable", "a current column in A did not raise");
catch err
    assert(err.identifier == "bms_engine:data:unexpectedUnit", "(h) unexpected error for a wrong unit: %s", err.message);
end
rmdir(syn_root, "s");
% sha256 against Python hashlib.sha256 of the same file (computed independently, 2026-11-02)
assert(c10.sha256 == "d6bbda2cac6fea39f3ac6b328765f45ffcfa7dac682e3a5fd8e13ac869dd48bc", "(h) sha256 of the 0.1C file differs from hashlib");
fprintf("(h) PASS  column mapping by name, NaN rows, backward time jump, unit check, sha256 = hashlib\n");

% ---- diagnostic figure (2x2): 0.1C curve, GITT25 with onsets, first pulse zoom, R0 vs SOC
blue = [42 120 214] / 255;
orange = [235 104 52] / 255;
ink = [11 11 11] / 255;
fig = figure("Visible", "off", "Color", "white", "Position", [100 100 1100 760]);
try
    fig.Theme = "light";
catch
end
tl = tiledlayout(fig, 2, 2, "TileSpacing", "compact", "Padding", "compact");
title(tl, sprintf("Imperial M50T, Expt 5 cell A RPT0 (C/10 %.3f Ah, R0@%.0f%% SOC %.1f mOhm)", cap_c10, 100 * fit25.soc_bp(k52), 1e3 * r0_52), "Color", ink);

ax = nexttile(tl);
plot(ax, -cumtrapz(c10.t, c10.i) / 3600, c10.v, "Color", blue, "LineWidth", 1.5);
grid(ax, "on");
xlabel(ax, "discharged (Ah)");
ylabel(ax, "voltage (V)");
title(ax, "0.1C discharge, 4.17 -> 2.50 V");
ax.GridColor = [0.85 0.85 0.85];

ax = nexttile(tl);
plot(ax, g25.t / 3600, g25.v, "Color", blue, "LineWidth", 1);
hold(ax, "on");
plot(ax, g25.t(info25.onset_idx) / 3600, g25.v(info25.onset_idx), "o", "Color", orange, "MarkerSize", 6, "LineWidth", 1.2);
hold(ax, "off");
grid(ax, "on");
xlabel(ax, "time (h)");
ylabel(ax, "voltage (V)");
title(ax, sprintf("25-pulse GITT 0.5C, %d onsets marked", info25.n_pulses));
legend(ax, ["voltage", "pulse onset"], "Location", "southwest", "Box", "off");
ax.GridColor = [0.85 0.85 0.85];

ax = nexttile(tl);
k = info25.onset_idx(1);
w = (k - 30):(k + 60);
plot(ax, g25.t(w) - g25.t(k), g25.v(w), ".-", "Color", blue, "LineWidth", 1, "MarkerSize", 8);
hold(ax, "on");
plot(ax, g25.t(info25.before_idx(1)) - g25.t(k), p25(1).v_before, "s", "Color", orange, "MarkerSize", 9, "LineWidth", 1.5);
plot(ax, 0, p25(1).v_step, "d", "Color", orange, "MarkerSize", 9, "LineWidth", 1.5);
text(ax, g25.t(info25.before_idx(1)) - g25.t(k), p25(1).v_before + 0.004, sprintf("v_{before} %.4f V", p25(1).v_before), "Color", ink, "HorizontalAlignment", "right");
text(ax, 0.3, p25(1).v_step, sprintf("v_{step} %.4f V (dt %.2f s)", p25(1).v_step, info25.dt_step_s(1)), "Color", ink);
hold(ax, "off");
grid(ax, "on");
xlabel(ax, "time from onset (s)");
ylabel(ax, "voltage (V)");
title(ax, "first pulse onset, 0.1 s samples");
ax.GridColor = [0.85 0.85 0.85];

ax = nexttile(tl);
plot(ax, 100 * fit25.soc_bp, 1e3 * fit25.r0_ohm, "o-", "Color", blue, "LineWidth", 1.5, "MarkerSize", 5, "MarkerFaceColor", "white");
hold(ax, "on");
plot(ax, 52, 1e3 * r0_ref, "d", "Color", orange, "MarkerSize", 9, "LineWidth", 1.5);
text(ax, 54, 1e3 * r0_ref, "Imperial 0.1 s R, 25.9 mOhm", "Color", ink);
hold(ax, "off");
grid(ax, "on");
xlabel(ax, "SOC (%)");
ylabel(ax, "R0 (mOhm)");
title(ax, "R0 from the pulse step (v_{step} - v_{before}) / i");
ax.GridColor = [0.85 0.85 0.85];
xlim(ax, [0 100]);

png = fullfile(out_dir, "imperial_cellA_rpt0.png");
exportgraphics(fig, png, "Resolution", 130);
close(fig);
fprintf("figure -> %s\n", png);
fprintf("imperial data loader test PASS\n");
