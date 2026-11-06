% Plant / identification consistency: the closed loop must simulate the model that was
% identified. Runs one plant-mode job on the 3S4P harness with the SHIPPED stage (the stage
% named by engine/plant/shipped_stage.json, fallback S3; engine/plant/m50t_<stage>.json read
% at run time: OCV + R0 + n_rc RC pairs [+ one-state hysteresis]), zero cell deviation,
% every cell at SOC 0.6 and DUT thresholds/delays so wide that nothing trips, then replays
% the logged per-cell current (pack current / Np) through bms_engine.ident.ecm_simulate on
% the same tables from the same SOC (and hysteresis state) and compares the logged group
% voltages (plant.csv) with it.
%   Request profile (pack current, +charge): 60 s at -1C, 120 s rest, 60 s at +0.3C,
%   120 s rest, then the first 300 s of the WLTP class 3 cell current profile of
%   Zenodo 10637534 (Expt 4 Settings) scaled to Np cells (skipped if the file is missing).
% Contract: max |v_group - v_ecm| <= 3 mV on every group; RMSE and max are reported per
% segment and written to runs/plant_rc_consistency/consistency.json (+ overlay PNG), with
% the stage, the plant file and its SHA-256 (the exact bytes simulated).
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_plant_rc_consistency.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
fprintf("MATLAB %s\n", version);
TOL_MAX_V = 3e-3;
stage = "S3";
stage_basis = "fallback S3 (engine/plant/shipped_stage.json absent)";
shipped_file = fullfile(repo, "engine", "plant", "shipped_stage.json");
if isfile(shipped_file)
    shipped = jsondecode(fileread(shipped_file));
    assert(isfield(shipped, "stage") && strlength(string(shipped.stage)) > 0, "%s names no stage", shipped_file);
    stage = upper(string(shipped.stage));
    stage_basis = "engine/plant/shipped_stage.json";
end
ns = 3;
np = 4;
soc0 = 0.6;
ts = 0.1;

cell = bms_engine.m50t_cell_params(stage);
assert(isfield(cell, "file_sha256"), "stage %s is not an identified plant file", stage);
fprintf("stage %s (%s): n_rc %d, hysteresis %s, plant file %s, SHA-256 %s\n", stage, stage_basis, ...
    cell.n_rc, cell.hysteresis.model, cell.file, cell.file_sha256);
cap = cell.capacity_ah;
c1_pack = np * cap;   % 1C of the pack [A]

% ---- request profile (zero-order hold breakpoints)
t_req = [0; 60; 180; 240; 360];
i_req = [-1.0 * c1_pack; 0; 0.3 * c1_pack; 0; 0];
segments = struct("name", {"discharge_1C", "rest_1", "charge_0p3C", "rest_2"}, ...
    "t0", {0, 60, 180, 240}, "t1", {60, 180, 240, 360});
stop_time = 360;
wltp_file = fullfile(bms_engine.data.data_root(), "zenodo_10637534", "Expt 4 - Drive Cycle Aging (Control)", ...
    "Settings", "WLTP_c3_LGM50_(av 1,62A dis, 0,53A cha),tab-delim.txt");
has_wltp = isfile(wltp_file);
if has_wltp
    w = readmatrix(wltp_file, "FileType", "text", "Delimiter", "\t", "NumHeaderLines", 1);
    w = w(w(:, 1) < 300, :);   % first 300 s, 1 s steps, A per cell (+charge)
    t_req = [t_req(1:end - 1); 360 + w(:, 1); 360 + 300];
    i_req = [i_req(1:end - 1); np * w(:, 2); 0];
    segments(end + 1) = struct("name", "wltp_300s", "t0", 360, "t1", 660);
    stop_time = 660;
    fprintf("WLTP: %d s from %s (per cell %.3f..%.3f A)\n", size(w, 1), wltp_file, min(w(:, 2)), max(w(:, 2)));
else
    fprintf("WLTP profile not found (%s): WLTP segment skipped\n", wltp_file);
end

% ---- job: nothing may trip (wide thresholds, ~1e6-tick delays)
job = struct();
job.id = "JOB-PLANT-RC-CONSISTENCY";
job.pack = struct("ns", ns, "np", np, "cell_stage", stage, "initial_soc", soc0, "temperature_c", 25.0, ...
    "deviation", struct("capacity_pct", 0, "r0_pct", 0, "ocv_pct", 0, "rc_pct", 0, "tau_pct", 0));
job.dut = struct("entry", "bms_dut_step_v2", ...
    "sources", {{"dut/examples/protection_v2/bms_protection_v2.c"}}, ...
    "include_dirs", {{"dut/interface"}}, ...
    "params", struct("thresholds", [10 9 0.5 1 1000 1 -1000 -1 200 150 -200 -150], ...
                     "delays", 1e6 * ones(1, 12)));
job.stimulus = struct("ts_s", ts, "stop_time_s", stop_time, "mode", "plant", ...
    "request", struct("t", t_req(:)', "i_a", i_req(:)'));
job.faults = {};
job.sim = struct("coverage", false);
out_dir = fullfile(repo, "runs", "plant_rc_consistency");
if ~isfolder(out_dir)
    mkdir(out_dir);
end
job_file = fullfile(out_dir, "job.json");
fid = fopen(job_file, "w", "n", "UTF-8");
fwrite(fid, jsonencode(job, "PrettyPrint", true), "char");
fclose(fid);

t_job = tic;
res = bms_engine.run_job(job_file, out_dir);
wall_job = toc(t_job);
assert(res.engine_status == "ok", "run_job failed: %s", res.error);
assert(res.cell_stage == stage && res.cell_n_rc == cell.n_rc, "result.json: stage %s, n_rc %d", res.cell_stage, res.cell_n_rc);
% the run simulated the same plant-file bytes the reference below is built from
assert(isfield(res, "cell_file_sha256") && res.cell_file_sha256 == cell.file_sha256, ...
    "plant file %s changed between the reference and the run", cell.file);

% ---- the harness really wires the RC and hysteresis tables
h = res.model;
g1 = h + "/Group 1";
wiring = ["R1ThermalCell", "cell_r1_ohm"; "Tau1ThermalCell", "cell_tau1_s"; "R2ThermalCell", "cell_r2_ohm"; ...
    "Tau2ThermalCell", "cell_tau2_s"; "MaximumHysteresisVoltageThermalCell", "cell_hyst_max_v"; ...
    "InstantaneousHysteresisVoltageThermalCell", "cell_hyst_inst_v"; "HysteresisRateThermalCell", "cell_hyst_rate"; ...
    "hysteresisState", "pack_hyst_1"; "R1ThermalCellPercentDeviation", "pack_dev_rc_1"; "Tau2ThermalCellPercentDeviation", "pack_dev_tau_1"];
for w = 1:size(wiring, 1)
    assert(string(get_param(g1, wiring(w, 1))) == wiring(w, 2), "harness %s: %s is not wired to %s", h, wiring(w, 1), wiring(w, 2));
end

S = readtable(fullfile(out_dir, "signals.csv"));
assert(all(S.status == 0), "DUT reported invalid input");
assert(all(S.charge_enable == 1) && all(S.discharge_enable == 1) && all(S.fault_mask == 0), "a protection tripped");

% ---- reference: ECM driven by the logged per-cell current, same SOC and hysteresis state,
% the stage tables at 25 C (the plant-file struct goes to ecm_simulate as it is)
P = readtable(fullfile(out_dir, "plant.csv"));
t = P.t;
i_pack = P.i_pack_a;
% logged pack current is +charge (same sign as the request): check before using it
cc = corrcoef(i_pack, P.i_cmd_a);
assert(cc(1, 2) > 0.99,"logged pack current sign does not follow the request");
p = cell;
p.temperature_k = 298.15;
[v_ecm, soc_ecm] = bms_engine.ident.ecm_simulate(p, t, i_pack / np, soc0);
p0 = p;                                   % no dynamics: OCV + R0 only
p0.n_rc = 0;
p0.hysteresis = struct("model", "none");
v_ecm_norc = bms_engine.ident.ecm_simulate(p0, t, i_pack / np, soc0);

vg = [P.v_group_1, P.v_group_2, P.v_group_3];
err = vg - v_ecm;
rmse_all = sqrt(mean(err(:) .^ 2));
max_all = max(abs(err(:)));
rc_effect = max(abs(v_ecm - v_ecm_norc));
fprintf("samples %d, t 0..%.1f s, SOC %.4f -> %.4f (min %.4f), per-cell current %.3f..%.3f A\n", ...
    numel(t), t(end), soc_ecm(1), soc_ecm(end), min(soc_ecm), min(i_pack / np), max(i_pack / np));
fprintf("ALL: RMSE %.4f mV, max |err| %.4f mV (tolerance %.1f mV); RC + hysteresis effect in the reference: max %.1f mV\n", ...
    1e3 * rmse_all, 1e3 * max_all, 1e3 * TOL_MAX_V, 1e3 * rc_effect);
seg_out = struct("name", {}, "t0", {}, "t1", {}, "rmse_mv", {}, "max_abs_mv", {}, "max_rc_effect_mv", {});
for k = 1:numel(segments)
    m = t >= segments(k).t0 & t <= segments(k).t1;
    e = err(m, :);
    s = struct("name", segments(k).name, "t0", segments(k).t0, "t1", segments(k).t1, ...
        "rmse_mv", 1e3 * sqrt(mean(e(:) .^ 2)), "max_abs_mv", 1e3 * max(abs(e(:))), ...
        "max_rc_effect_mv", 1e3 * max(abs(v_ecm(m) - v_ecm_norc(m))));
    seg_out(end + 1) = s; %#ok<SAGROW>
    fprintf("  %-14s %6.1f..%6.1f s  RMSE %.4f mV  max %.4f mV  (RC effect %.1f mV)\n", ...
        s.name, s.t0, s.t1, s.rmse_mv, s.max_abs_mv, s.max_rc_effect_mv);
end
for g = 1:ns
    fprintf("  group %d: RMSE %.4f mV, max %.4f mV\n", g, 1e3 * sqrt(mean(err(:, g) .^ 2)), 1e3 * max(abs(err(:, g))));
end

summary = struct("stage", stage, "stage_basis", stage_basis, "cell_source", string(cell.source), "capacity_ah", cap, ...
    "n_rc", cell.n_rc, "hysteresis_model", string(cell.hysteresis.model), ...
    "soc0", soc0, "ns", ns, "np", np, "wltp_included", has_wltp, "samples", numel(t), ...
    "rmse_mv", 1e3 * rmse_all, "max_abs_mv", 1e3 * max_all, "tolerance_max_mv", 1e3 * TOL_MAX_V, ...
    "max_rc_effect_mv", 1e3 * rc_effect, "segments", seg_out, ...
    "job_wall_s", wall_job, "sim_wall_s", res.sim_wall_s, "harness_built", res.harness_built, ...
    "pack_library", string(res.pack_library), "model_sha256", res.model_sha256, ...
    "plant_file", string(cell.file), "plant_file_sha256", cell.file_sha256);
fid = fopen(fullfile(out_dir, "consistency.json"), "w", "n", "UTF-8");
fwrite(fid, jsonencode(summary, "PrettyPrint", true), "char");
fclose(fid);

% ---- overlay (one colour per series, the same in both panels)
try
    fig = figure("Visible", "off", "Position", [100 100 1100 650]);
    try
        fig.Theme = "light";
    catch
    end
    c_plant = [0 0.447 0.741];
    c_ecm = [0.85 0.325 0.098];
    ax1 = subplot(2, 1, 1);
    plot(ax1, t, vg(:, 1), "-", "Color", c_plant, "LineWidth", 1.2, "DisplayName", "closed loop (group 1)");
    hold(ax1, "on");
    plot(ax1, t, v_ecm, "--", "Color", c_ecm, "LineWidth", 1.0, "DisplayName", "ecm\_simulate (" + stage + ")");
    ylabel(ax1, "Group voltage [V]");
    legend(ax1, "Location", "best");
    grid(ax1, "on");
    title(ax1, sprintf("Plant vs identified model, stage %s: RMSE %.3f mV, max %.3f mV", stage, 1e3 * rmse_all, 1e3 * max_all));
    ax2 = subplot(2, 1, 2);
    plot(ax2, t, 1e3 * err(:, 1), "-", "Color", c_plant, "DisplayName", "closed loop - ecm\_simulate (group 1)");
    grid(ax2, "on");
    ylabel(ax2, "Difference [mV]");
    xlabel(ax2, "t [s]");
    legend(ax2, "Location", "best");
    exportgraphics(fig, fullfile(out_dir, "consistency_overlay.png"), "Resolution", 110);
    close(fig);
catch perr
    fprintf("overlay figure skipped: %s\n", perr.message);
end

assert(max_all <= TOL_MAX_V, "closed loop differs from the identified model: max |err| %.3f mV > %.1f mV", 1e3 * max_all, 1e3 * TOL_MAX_V);
fprintf("PASS: closed loop matches the identified %s model (max %.4f mV, RMSE %.4f mV); job wall %.1f s -> %s\n", ...
    stage, 1e3 * max_all, 1e3 * rmse_all, wall_job, out_dir);
