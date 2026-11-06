% ECM / Simscape equivalence: bms_engine.ident.ecm_simulate must reproduce the closed-loop
% plant (Simscape Battery "Battery Equivalent Circuit" cells, library bms_pack_<np>p_rc2h)
% for every model structure the plant-file v2 contract allows in the harness:
%   rc1        n_rc 1, no hysteresis
%   rc2        n_rc 2, no hysteresis
%   rc1_hyst   n_rc 1, one-state hysteresis (SOC-dependent Mmax, scalar rate, h0 0)
%   rc2_hyst   n_rc 2, one-state hysteresis (SOC-dependent Mmax and rate, h0 -0.5 from the file)
%   rc2_hyst_dev  rc2_hyst with job deviations rc_pct +20, tau_pct -25 on every cell and the
%              job's initial_hysteresis_state +0.4 (checks the deviation and state wiring)
% Synthetic plant files (OCV/R0 with a temperature dependence, so the 25 degC column must be
% picked) are written to a temporary folder, never to engine/plant, and loaded through
% job.pack.cell_file. Each case runs one plant-mode job through bms_engine.run_job on the
% 3S4P harness, zero deviation unless stated, every cell at SOC 0.6, DUT thresholds/delays so
% wide that nothing trips, then replays the logged per-cell current (pack current / Np)
% through ecm_simulate with the same tables, SOC and hysteresis state.
%   Request profile (pack current, +charge, 1C = 5 A per cell): 120 s at -1C, 120 s rest,
%   180 s at +0.5C, 120 s rest, 60 s at -0.5C, 120 s rest, then the first 300 s of the WLTP
%   class 3 cell current profile of Zenodo 10637534 (Expt 4 Settings) scaled to Np cells
%   (skipped if the file is missing), then 60 s rest.
% A nonzero instantaneous hysteresis voltage is rejected by run_job for Np > 1 (no
% consistent cell-current split at rest); the last case checks that rejection.
% Contract: max |v_group - v_ecm| <= 1 mV on every group of every case. Numbers per case go
% to runs/ecm_simscape_equivalence/equivalence.json.
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ecm_simscape_equivalence.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
fprintf("MATLAB %s\n", version);
TOL_MAX_V = 1e-3;
ns = 3;
np = 4;
soc0 = 0.6;
ts = 0.1;
cap = 5.0;
c1_pack = np * cap;

% ---- synthetic tables (SOC refined below 0.2; the 0 and 45 degC columns differ from 25 degC)
soc_bp = [0 0.02 0.05 0.1 0.15 0.2 0.3 0.4 0.5 0.6 0.7 0.8 0.9 1];
temp_bp_k = [273.15 298.15 318.15];
s = soc_bp(:);
ocv25 = 3.0 + 1.2 * s - 0.15 * exp(-s / 0.05);
r025 = 0.020 + 0.010 * (1 - s) .^ 2;
r1 = 0.010 + 0.004 * s';
tau1 = 8 + 10 * s';
r2 = 0.015 + 0.010 * (1 - s');
tau2 = 150 + 100 * s';
mmax = 0.020 + 0.020 * (1 - s');
base = struct();
base.stage = "SYN";
base.source = "synthetic plant for test_ecm_simscape_equivalence (no measured data)";
base.capacity_ah = cap;
base.soc_bp = soc_bp;
base.temp_bp_k = temp_bp_k;
base.ocv_v = [ocv25 - 0.010, ocv25, ocv25 + 0.005];
base.r0_ohm = [1.8 * r025, r025, 0.8 * r025];
base.v_range_v = [0 inf];
base.notes = "synthetic";
base.validity = struct();

hyst_off = struct("model", "none");
hyst1 = struct("model", "oneStateModel", "max_v", mmax, "instantaneous_v", 0, "rate", 30, "initial_state", 0);
hyst2 = struct("model", "oneStateModel", "max_v", mmax, "instantaneous_v", zeros(size(mmax)), ...
    "rate", 20 + 20 * s', "initial_state", -0.5);
cases = struct("name", {}, "n_rc", {}, "hyst", {}, "dev_rc", {}, "dev_tau", {}, "h0_job", {});
cases(end + 1) = struct("name", "rc1", "n_rc", 1, "hyst", hyst_off, "dev_rc", 0, "dev_tau", 0, "h0_job", {[]});
cases(end + 1) = struct("name", "rc2", "n_rc", 2, "hyst", hyst_off, "dev_rc", 0, "dev_tau", 0, "h0_job", {[]});
cases(end + 1) = struct("name", "rc1_hyst", "n_rc", 1, "hyst", hyst1, "dev_rc", 0, "dev_tau", 0, "h0_job", {[]});
cases(end + 1) = struct("name", "rc2_hyst", "n_rc", 2, "hyst", hyst2, "dev_rc", 0, "dev_tau", 0, "h0_job", {[]});
cases(end + 1) = struct("name", "rc2_hyst_dev", "n_rc", 2, "hyst", hyst2, "dev_rc", 20, "dev_tau", -25, "h0_job", 0.4);

tmp = string(tempname);
mkdir(tmp);
cleanup_tmp = onCleanup(@() rmdir(tmp, "s"));
out_root = fullfile(repo, "runs", "ecm_simscape_equivalence");
if ~isfolder(out_root)
    mkdir(out_root);
end

% ---- request profile (zero-order hold breakpoints)
t_req = [0; 120; 240; 420; 540; 600; 720];
i_req = c1_pack * [-1.0; 0; 0.5; 0; -0.5; 0; 0];
stop_time = 720;
wltp_file = fullfile(bms_engine.data.data_root(), "zenodo_10637534", "Expt 4 - Drive Cycle Aging (Control)", ...
    "Settings", "WLTP_c3_LGM50_(av 1,62A dis, 0,53A cha),tab-delim.txt");
has_wltp = isfile(wltp_file);
if has_wltp
    w = readmatrix(wltp_file, "FileType", "text", "Delimiter", "\t", "NumHeaderLines", 1);
    w = w(w(:, 1) < 300, :);   % first 300 s, 1 s steps, A per cell (+charge)
    t_req = [t_req(1:end - 1); 720 + w(:, 1); 1020];
    i_req = [i_req(1:end - 1); np * w(:, 2); 0];
    stop_time = 1080;
    fprintf("WLTP: %d s from %s (per cell %.3f..%.3f A)\n", size(w, 1), wltp_file, min(w(:, 2)), max(w(:, 2)));
else
    fprintf("WLTP profile not found (%s): WLTP segment skipped\n", wltp_file);
end

results = struct("name", {}, "n_rc", {}, "hysteresis", {}, "rc_pct", {}, "tau_pct", {}, "h0", {}, ...
    "samples", {}, "max_abs_mv", {}, "rmse_mv", {}, "max_rc2_effect_mv", {}, "max_hyst_effect_mv", {}, ...
    "max_dev_effect_mv", {}, "h_range", {}, "sim_wall_s", {}, "job_wall_s", {}, "harness_built", {});
for c = 1:numel(cases)
    cs = cases(c);
    plant = base;
    plant.stage = "SYN_" + upper(cs.name);
    plant.n_rc = cs.n_rc;
    plant.has_rc = cs.n_rc >= 1;
    if cs.n_rc == 1
        plant.r_rc_ohm = r1;
        plant.tau_rc_s = tau1;
    else
        plant.r_rc_ohm = [r1; r2];
        plant.tau_rc_s = [tau1; tau2];
    end
    plant.r1_ohm = r1;
    plant.tau1_s = tau1;
    plant.hysteresis = cs.hyst;
    plant_file = fullfile(tmp, "m50t_" + lower(plant.stage) + ".json");
    fid = fopen(plant_file, "w", "n", "UTF-8");
    fwrite(fid, jsonencode(plant, "PrettyPrint", true), "char");
    fclose(fid);
    cell = bms_engine.m50t_cell_params(plant.stage, File = plant_file);
    assert(cell.n_rc == cs.n_rc && cell.hysteresis.model == string(cs.hyst.model), "plant file %s reloads wrongly", plant_file);

    job = struct();
    job.id = "JOB-ECM-SIMSCAPE-" + upper(cs.name);
    job.pack = struct("ns", ns, "np", np, "cell_stage", plant.stage, "cell_file", plant_file, ...
        "initial_soc", soc0, "temperature_c", 25.0, ...
        "deviation", struct("capacity_pct", 0, "r0_pct", 0, "ocv_pct", 0, "rc_pct", cs.dev_rc, "tau_pct", cs.dev_tau));
    if ~isempty(cs.h0_job)
        job.pack.initial_hysteresis_state = cs.h0_job;
    end
    job.dut = struct("entry", "bms_dut_step_v2", ...
        "sources", {{"dut/examples/protection_v2/bms_protection_v2.c"}}, ...
        "include_dirs", {{"dut/interface"}}, ...
        "params", struct("thresholds", [10 9 0.5 1 1000 1 -1000 -1 200 150 -200 -150], ...
                         "delays", 1e6 * ones(1, 12)));
    job.stimulus = struct("ts_s", ts, "stop_time_s", stop_time, "mode", "plant", ...
        "request", struct("t", t_req(:)', "i_a", i_req(:)'));
    job.faults = {};
    job.sim = struct("coverage", false);
    out_dir = fullfile(out_root, cs.name);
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
    assert(res.engine_status == "ok", "case %s: run_job failed: %s", cs.name, res.error);
    assert(res.cell_n_rc == cs.n_rc && res.cell_hysteresis_model == string(cs.hyst.model) && res.cell_file_sha256 == cell.file_sha256, ...
        "case %s: result.json does not describe the plant file simulated", cs.name);
    S = readtable(fullfile(out_dir, "signals.csv"));
    assert(all(S.status == 0) && all(S.charge_enable == 1) && all(S.discharge_enable == 1) && all(S.fault_mask == 0), ...
        "case %s: a protection tripped or the DUT reported invalid input", cs.name);

    % ---- reference
    P = readtable(fullfile(out_dir, "plant.csv"));
    t = P.t;
    i_cell = P.i_pack_a / np;
    cc = corrcoef(P.i_pack_a, P.i_cmd_a);
    assert(cc(1, 2) > 0.99, "case %s: logged pack current sign does not follow the request", cs.name);
    p = cell;
    p.temperature_k = 298.15;
    p.r_rc_ohm = cell.r_rc_ohm * (1 + cs.dev_rc / 100);
    p.tau_rc_s = cell.tau_rc_s * (1 + cs.dev_tau / 100);
    h0 = cell.hysteresis.initial_state;
    if ~isempty(cs.h0_job)
        h0 = cs.h0_job;
    end
    [v_ecm, soc_ecm, st] = bms_engine.ident.ecm_simulate(p, t, i_cell, soc0, h0);
    % sensitivity: what the test would miss without each part
    p_norc2 = p;
    if cs.n_rc == 2
        p_norc2.n_rc = 1;
        p_norc2.r_rc_ohm = p.r_rc_ohm(1, :);
        p_norc2.tau_rc_s = p.tau_rc_s(1, :);
    end
    p_nohyst = p;
    p_nohyst.hysteresis = struct("model", "none");
    p_nodev = cell;
    p_nodev.temperature_k = 298.15;
    rc2_eff = max(abs(v_ecm - bms_engine.ident.ecm_simulate(p_norc2, t, i_cell, soc0, h0)));
    hyst_eff = max(abs(v_ecm - bms_engine.ident.ecm_simulate(p_nohyst, t, i_cell, soc0)));
    dev_eff = max(abs(v_ecm - bms_engine.ident.ecm_simulate(p_nodev, t, i_cell, soc0, h0)));

    vg = [P.v_group_1, P.v_group_2, P.v_group_3];
    err = vg - v_ecm;
    r = struct("name", cs.name, "n_rc", cs.n_rc, "hysteresis", string(cs.hyst.model), "rc_pct", cs.dev_rc, ...
        "tau_pct", cs.dev_tau, "h0", h0, "samples", numel(t), "max_abs_mv", 1e3 * max(abs(err(:))), ...
        "rmse_mv", 1e3 * sqrt(mean(err(:) .^ 2)), "max_rc2_effect_mv", 1e3 * rc2_eff, ...
        "max_hyst_effect_mv", 1e3 * hyst_eff, "max_dev_effect_mv", 1e3 * dev_eff, ...
        "h_range", [min(st.h) max(st.h)], "sim_wall_s", res.sim_wall_s, "job_wall_s", wall_job, ...
        "harness_built", res.harness_built);
    results(end + 1) = r; %#ok<SAGROW>
    fprintf("CASE %-13s n_rc %d hyst %-13s dev rc %+3d%% tau %+3d%% h0 %+.2f: %d samples, SOC %.4f..%.4f, " + ...
        "max |v - ecm| %.4f mV, RMSE %.4f mV (RC2 effect %.1f mV, hysteresis effect %.1f mV, deviation effect %.1f mV, " + ...
        "h %.3f..%.3f); sim %.1f s, job %.1f s\n", cs.name, cs.n_rc, string(cs.hyst.model), cs.dev_rc, cs.dev_tau, h0, ...
        numel(t), min(soc_ecm), max(soc_ecm), r.max_abs_mv, r.rmse_mv, r.max_rc2_effect_mv, r.max_hyst_effect_mv, ...
        r.max_dev_effect_mv, r.h_range, r.sim_wall_s, r.job_wall_s);
end

% ---- rejection: instantaneous hysteresis voltage with Np > 1
plant = base;
plant.stage = "SYN_INST";
plant.n_rc = 1;
plant.r_rc_ohm = r1;
plant.tau_rc_s = tau1;
plant.hysteresis = struct("model", "oneStateModel", "max_v", mmax, "instantaneous_v", 0.005, "rate", 30, "initial_state", 0);
plant_file = fullfile(tmp, "m50t_syn_inst.json");
fid = fopen(plant_file, "w", "n", "UTF-8");
fwrite(fid, jsonencode(plant), "char");
fclose(fid);
job.id = "JOB-ECM-SIMSCAPE-INSTANTANEOUS";
job.pack = struct("ns", ns, "np", np, "cell_stage", plant.stage, "cell_file", plant_file, ...
    "initial_soc", soc0, "temperature_c", 25.0);
job.stimulus.stop_time_s = 10;
out_dir = fullfile(out_root, "instantaneous_rejected");
if ~isfolder(out_dir)
    mkdir(out_dir);
end
job_file = fullfile(out_dir, "job.json");
fid = fopen(job_file, "w", "n", "UTF-8");
fwrite(fid, jsonencode(job, "PrettyPrint", true), "char");
fclose(fid);
res_inst = bms_engine.run_job(job_file, out_dir);
assert(res_inst.engine_status == "error" && res_inst.error_identifier == "bms_engine:runJob:instantaneousHysteresis", ...
    "run_job must reject a nonzero instantaneous hysteresis voltage with np > 1");
fprintf("CASE instantaneous_rejected: run_job refused (%s)\n", res_inst.error_identifier);

summary = struct("tolerance_max_mv", 1e3 * TOL_MAX_V, "ns", ns, "np", np, "soc0", soc0, "capacity_ah", cap, ...
    "wltp_included", has_wltp, "stop_time_s", stop_time, "cases", results, ...
    "instantaneous_rejected", res_inst.error_identifier);
fid = fopen(fullfile(out_root, "equivalence.json"), "w", "n", "UTF-8");
fwrite(fid, jsonencode(summary, "PrettyPrint", true), "char");
fclose(fid);

worst = max([results.max_abs_mv]);
assert(all([results.max_abs_mv] <= 1e3 * TOL_MAX_V), "ecm_simulate differs from the closed-loop plant: worst case %.4f mV > %.1f mV", ...
    worst, 1e3 * TOL_MAX_V);
fprintf("PASS: ecm_simulate matches the Simscape plant in %d cases (worst max %.4f mV, tolerance %.1f mV) -> %s\n", ...
    numel(results), worst, 1e3 * TOL_MAX_V, out_root);
