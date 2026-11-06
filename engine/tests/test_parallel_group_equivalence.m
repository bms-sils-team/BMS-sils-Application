% Heterogeneous parallel group: the closed-loop plant (Simscape Battery cells in the harness
% parallel assembly, bms_engine.run_job) against an independent group solver written here,
% outside Simscape. The existing equivalence and consistency tests use identical cells, so
% there i_cell = I_pack / Np by construction; here every cell of every group differs.
%   Plant: the identified S6 stage (engine/plant/m50t_s6.json, read only): two RC pairs and
%   the one-state hysteresis (Simscape oneStateModel, instantaneous term 0), 3S4P.
%   Per cell: initial SOC 0.12..0.62 (all four SOCs 0.12 / 0.30 / 0.45 / 0.62 inside group 1),
%   initial hysteresis state -1..+1, capacity (-5..+5 %), R0, OCV, RC resistance and time
%   constant deviations, each large enough that leaving it out moves a group voltage by more
%   than the tolerance. Request (pack current, +charge, 1C = Np x capacity): 40 s rest, 120 s
%   at -1C, 80 s rest, 120 s at +0.5C, 60 s rest, 60 s at -2C, 120 s rest (600 s). DUT
%   thresholds and delays so wide that nothing trips.
%   Reference (local function group_sim): at each step of at most 2 ms the cell currents of
%   a group solve "equal terminal voltage, sum = group current" with the exact zero-order-hold
%   step of each RC pair, the exact one-state hysteresis step (the equations of
%   bms_engine.ident.ecm_simulate: dh/dt = rate / Q (i - |i| h), h(k) = s + (h(k-1) - s)
%   exp(-rate |i| dt / Q), rate at the mid-step SOC) and the OCV table linearised over the
%   step; deviations scale capacity, R0, OCV, R_rc and tau_rc by (1 + pct / 100). The logged
%   pack current holds over each output interval (left value). Convergence: the same
%   reference with steps of at most 10 ms. The reference tables are read from the plant JSON
%   itself (jsondecode, local function raw_tables), not through bms_engine.m50t_cell_params
%   that feeds the plant, and the loader's tables are asserted equal to them (orientation,
%   every temperature column, RC rows, hysteresis vectors), so a loader defect cannot hide in
%   both sides.
% Contract: max |v_group - v_ref| <= 1 mV on every group voltage of plant.csv (the only
% per-group signals it logs; it logs no per-cell quantity). Discrimination (asserted): an
% equal-split reference (I / Np per cell, group voltage = mean cell voltage) differs by more
% than 1 mV, a reference without the hysteresis by more than 5 mV, and a reference that
% leaves out any one deviation type (capacity, OCV, R0, RC resistance, RC time constant) by
% more than the 1 mV tolerance, so a plant that dropped one of them would fail the contract.
% Also: (1) the instantaneous hysteresis rejection of run_job holds for a heterogeneous group
% (a temporary copy of the S6 plant file with instantaneous_v 5 mV must be refused for
% Np > 1); (2) a job that gives pack.initial_hysteresis_state for a stage without hysteresis
% (S5) runs and result.json records pack_initial_hysteresis_state_ignored = true and a
% warnings JSON array. Outputs: runs/parallel_group_equivalence (gitignored) and a temporary
% folder; engine/plant is only read.
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_parallel_group_equivalence.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
fprintf("MATLAB %s\n", version);
t_test = tic;
TOL_MAX_V = 1e-3;
MIN_EQUAL_SPLIT_V = 1e-3;
MIN_NO_HYST_V = 5e-3;
DT_REF_S = 2e-3;
ns = 3;
np = 4;
stage = "S6";

cell = bms_engine.m50t_cell_params(stage);
assert(isfield(cell, "file_sha256") && cell.n_rc == 2 && cell.hysteresis.model == "oneStateModel" && all(cell.hysteresis.instantaneous_v == 0), ...
    "stage %s must be an identified plant file with two RC pairs and the one-state hysteresis (instantaneous term 0)", stage);
fprintf("stage %s: plant file %s, SHA-256 %s, capacity %.4f Ah, rate %.3f, Mmax %.1f..%.1f mV\n", stage, cell.file, cell.file_sha256, ...
    cell.capacity_ah, cell.hysteresis.rate(1), 1e3 * min(cell.hysteresis.max_v), 1e3 * max(cell.hysteresis.max_v));
cap = cell.capacity_ah;
c1_pack = np * cap;

% ---- heterogeneous pack (rows = series groups, columns = parallel cells)
soc0 = [0.12 0.30 0.45 0.62; 0.55 0.58 0.60 0.62; 0.15 0.20 0.18 0.12];
h0 = [-1 -0.3 0.4 1; 1 -1 0.5 -0.5; 0 1 -1 0.8];
dev = struct();
% capacity -5..+5 %: at the measured spread (0.39 %) leaving the capacity deviation out would move
% the group voltages by only about 0.3 mV, under the 1 mV tolerance (reviewer finding 2026-11-03)
dev.capacity_pct = [5 -5 2.5 -2.5; 4 -1.5 0 2; -5 5 1 -1];
dev.r0_pct = [3 -3 1 -2; 2 0 -1 1; -3 3 0 2];
dev.ocv_pct = [0.3 -0.3 0.1 -0.1; 0 0.2 -0.2 0; 0.1 -0.1 0.3 -0.3];
dev.rc_pct = [10 -10 5 -5; 8 -8 0 4; -10 10 3 -3];
dev.tau_pct = [-10 10 -5 5; 6 -6 2 0; 10 -10 -3 3];
t_req = [0; 40; 160; 240; 360; 420; 480];
i_req = c1_pack * [0; -1; 0; 0.5; 0; -2; 0];
stop_time = 600;

out_root = fullfile(repo, "runs", "parallel_group_equivalence");
if ~isfolder(out_root)
    mkdir(out_root);
end
tmp = string(tempname);
mkdir(tmp);
cleanup_tmp = onCleanup(@() rmdir(tmp, "s"));
dut = struct("entry", "bms_dut_step_v2", "sources", {{"dut/examples/protection_v2/bms_protection_v2.c"}}, ...
    "include_dirs", {{"dut/interface"}}, ...
    "params", struct("thresholds", [10 9 0.5 1 1000 1 -1000 -1 200 150 -200 -150], "delays", 1e6 * ones(1, 12)));

% ---- closed loop
job = struct();
job.id = "JOB-PARALLEL-GROUP-HETERO-S6";
job.pack = struct("ns", ns, "np", np, "cell_stage", stage, "initial_soc", soc0, "temperature_c", 25.0, ...
    "initial_hysteresis_state", h0, "deviation", dev);
job.dut = dut;
job.stimulus = struct("ts_s", 0.1, "stop_time_s", stop_time, "mode", "plant", "request", struct("t", t_req(:)', "i_a", i_req(:)'));
job.faults = {};
job.sim = struct("coverage", false);
out_dir = fullfile(out_root, "hetero_s6");
res = run_one(job, out_dir);
assert(res.engine_status == "ok", "run_job failed: %s", res.error);
assert(res.cell_stage == stage && res.cell_n_rc == 2 && res.cell_hysteresis_model == "oneStateModel" && res.cell_file_sha256 == cell.file_sha256, ...
    "result.json does not describe the plant file of the reference");
assert(~isfield(res, "pack_initial_hysteresis_state_ignored") && ~isfield(res, "warnings"), ...
    "a stage with hysteresis must apply initial_hysteresis_state (no ignored flag, no warning)");
S = readtable(fullfile(out_dir, "signals.csv"));
assert(all(S.status == 0) && all(S.charge_enable == 1) && all(S.discharge_enable == 1) && all(S.fault_mask == 0), ...
    "a protection tripped or the DUT reported invalid input");
P = readtable(fullfile(out_dir, "plant.csv"));
t = P.t;
i_pack = P.i_pack_a;
cc = corrcoef(i_pack, P.i_cmd_a);
assert(cc(1, 2) > 0.99, "logged pack current sign does not follow the request");
vg = [P.v_group_1, P.v_group_2, P.v_group_3];
assert(min(vg(:)) > 2.5 && max(vg(:)) < 4.2, "group voltage %.4f..%.4f V leaves the cell voltage range 2.5..4.2 V", min(vg(:)), max(vg(:)));
fprintf("closed loop: %d samples, t 0..%.1f s, group voltage %.4f..%.4f V, sim %.1f s, job %.1f s\n", ...
    numel(t), t(end), min(vg(:)), max(vg(:)), res.sim_wall_s, res.wall_s);

% ---- references (independent of Simscape and of the loader that feeds it): the tables come
% from the plant JSON; the loader's tables must equal them
tab = raw_tables(cell.file);
loader_check = loader_matches_raw(cell, cell.file);
fprintf("loader check: %s\n", loader_check);
t_ref = tic;
[v_ref, aux] = group_sim(tab, t, i_pack, soc0, h0, dev, np, DT_REF_S, "group", true);
ref_s = toc(t_ref);
v_ref10 = group_sim(tab, t, i_pack, soc0, h0, dev, np, 1e-2, "group", true);
v_eq = group_sim(tab, t, i_pack, soc0, h0, dev, np, DT_REF_S, "equal", true);
v_noh = group_sim(tab, t, i_pack, soc0, h0, dev, np, DT_REF_S, "group", false);
err = vg - v_ref;
max_mv = 1e3 * max(abs(err(:)));
rmse_mv = 1e3 * sqrt(mean(err(:) .^ 2));
conv_mv = 1e3 * max(abs(v_ref(:) - v_ref10(:)));
eq_mv = 1e3 * max(abs(vg(:) - v_eq(:)));
noh_mv = 1e3 * max(abs(vg(:) - v_noh(:)));
% each deviation type left out of the reference: the plant must be further from that than the tolerance
dev_keys = ["capacity_pct", "ocv_pct", "r0_pct", "rc_pct", "tau_pct"];
dev_out_mv = struct();
for dk = dev_keys
    d0 = dev;
    d0.(dk) = zeros(size(dev.(dk)));
    v_d = group_sim(tab, t, i_pack, soc0, h0, d0, np, DT_REF_S, "group", true);
    dev_out_mv.(dk) = 1e3 * max(abs(vg(:) - v_d(:)));
end
rest = abs(i_pack) < 1e-9;
circ_a = max(abs(aux.i_cell(rest, :)), [], "all");
fprintf("reference (steps <= %.0f ms, %.1f s): max |v_group - v_ref| %.4f mV, RMSE %.4f mV; per group max %s mV\n", ...
    1e3 * DT_REF_S, ref_s, max_mv, rmse_mv, mat2str(1e3 * max(abs(err), [], 1), 4));
fprintf("convergence: reference with steps <= 10 ms differs by %.4f mV\n", conv_mv);
fprintf("discrimination: equal split (I/Np) %.3f mV (must be > %.1f), no hysteresis %.3f mV (must be > %.1f)\n", ...
    eq_mv, 1e3 * MIN_EQUAL_SPLIT_V, noh_mv, 1e3 * MIN_NO_HYST_V);
fprintf("discrimination, one deviation type left out (each must be > %.1f mV): %s\n", 1e3 * TOL_MAX_V, ...
    strjoin(string(arrayfun(@(k) sprintf("%s %.3f mV", k, dev_out_mv.(k)), dev_keys, "UniformOutput", false)), ", "));
fprintf("reference cells: SOC %.4f..%.4f, current %.3f..%.3f A, circulating current at rest up to %.3f A, h %.3f..%.3f\n", ...
    min(aux.soc(:)), max(aux.soc(:)), min(aux.i_cell(:)), max(aux.i_cell(:)), circ_a, min(aux.h(:)), max(aux.h(:)));
assert(min(aux.soc(:)) > 0.02 && max(aux.soc(:)) < 0.98, "reference SOC must stay inside the tables");

% ---- (1) instantaneous hysteresis rejection, heterogeneous group (unchanged behaviour)
pj = jsondecode(fileread(cell.file));
pj.hysteresis.instantaneous_v = 0.005;
inst_file = fullfile(tmp, "m50t_s6_inst.json");
write_json(inst_file, pj);
job_i = job;
job_i.id = "JOB-PARALLEL-GROUP-HETERO-INSTANTANEOUS";
job_i.pack.cell_file = inst_file;
job_i.stimulus.stop_time_s = 10;
res_i = run_one(job_i, fullfile(out_root, "instantaneous_rejected"));
assert(res_i.engine_status == "error" && res_i.error_identifier == "bms_engine:runJob:instantaneousHysteresis", ...
    "run_job must reject a nonzero instantaneous hysteresis voltage for a heterogeneous group with np > 1");
fprintf("instantaneous hysteresis (5 mV) on the heterogeneous 3S4P pack: refused (%s)\n", res_i.error_identifier);

% ---- (2) initial_hysteresis_state on a stage without hysteresis: runs, recorded as ignored
job_n = job;
job_n.id = "JOB-PARALLEL-GROUP-HYST-IGNORED-S5";
job_n.pack.cell_stage = "S5";
job_n.pack.initial_soc = 0.5;
job_n.pack.initial_hysteresis_state = 0.5;
job_n.pack = rmfield(job_n.pack, "deviation");
job_n.stimulus = struct("ts_s", 0.1, "stop_time_s", 5, "mode", "plant", "request", struct("t", [0 1], "i_a", [0 -c1_pack]));
out_n = fullfile(out_root, "hysteresis_state_ignored");
res_n = run_one(job_n, out_n);
assert(res_n.engine_status == "ok", "a job with initial_hysteresis_state on S5 must run: %s", res_n.error);
rj_txt = fileread(fullfile(out_n, "result.json"));
rj = jsondecode(rj_txt);
assert(isfield(rj, "pack_initial_hysteresis_state_ignored") && rj.pack_initial_hysteresis_state_ignored == true, ...
    "result.json must record pack_initial_hysteresis_state_ignored = true");
assert(~isempty(regexp(rj_txt, """warnings"":\s*\[", "once")) && iscell(rj.warnings) && numel(rj.warnings) == 1 && ...
    contains(string(rj.warnings{1}), "initial_hysteresis_state"), "result.json warnings must be a JSON array naming initial_hysteresis_state");
fprintf("S5 job with initial_hysteresis_state: ran (engine ok), ignored flag recorded, warnings = [""%s""]\n", string(rj.warnings{1}));

% ---- summary and verdict
summary = struct("stage", stage, "plant_file_sha256", cell.file_sha256, "ns", ns, "np", np, "soc0", soc0, "h0", h0, ...
    "deviation", dev, "request_t_s", t_req', "request_i_a", i_req', "stop_time_s", stop_time, "samples", numel(t), ...
    "tolerance_max_mv", 1e3 * TOL_MAX_V, "max_abs_mv", max_mv, "rmse_mv", rmse_mv, ...
    "max_abs_mv_per_group", 1e3 * max(abs(err), [], 1), "reference_dt_s", DT_REF_S, ...
    "convergence_10ms_vs_2ms_mv", conv_mv, "equal_split_max_mv", eq_mv, "no_hysteresis_max_mv", noh_mv, ...
    "min_equal_split_mv", 1e3 * MIN_EQUAL_SPLIT_V, "min_no_hysteresis_mv", 1e3 * MIN_NO_HYST_V, ...
    "deviation_left_out_max_mv", dev_out_mv, "min_deviation_left_out_mv", 1e3 * TOL_MAX_V, ...
    "reference_tables", "read from the plant JSON (raw_tables), not through bms_engine.m50t_cell_params", ...
    "loader_check", loader_check, ...
    "circulating_current_at_rest_max_a", circ_a, "soc_range", [min(aux.soc(:)) max(aux.soc(:))], ...
    "cell_current_range_a", [min(aux.i_cell(:)) max(aux.i_cell(:))], "group_voltage_range_v", [min(vg(:)) max(vg(:))], ...
    "sim_wall_s", res.sim_wall_s, "job_wall_s", res.wall_s, "reference_wall_s", ref_s, ...
    "instantaneous_rejected", res_i.error_identifier, "hysteresis_state_ignored_warning", string(rj.warnings{1}), ...
    "test_wall_s", toc(t_test));
write_json(fullfile(out_root, "summary.json"), summary);

assert(max_mv <= 1e3 * TOL_MAX_V, "closed loop differs from the group reference: max %.4f mV > %.1f mV", max_mv, 1e3 * TOL_MAX_V);
assert(eq_mv > 1e3 * MIN_EQUAL_SPLIT_V, "the equal-split reference must differ by more than %.1f mV (got %.4f mV): the test would not see a wrong current split", ...
    1e3 * MIN_EQUAL_SPLIT_V, eq_mv);
assert(noh_mv > 1e3 * MIN_NO_HYST_V, "the reference without hysteresis must differ by more than %.1f mV (got %.4f mV)", 1e3 * MIN_NO_HYST_V, noh_mv);
for dk = dev_keys
    assert(dev_out_mv.(dk) > 1e3 * TOL_MAX_V, "the reference without the %s deviation must differ by more than the %.1f mV tolerance " + ...
        "(got %.4f mV): the test would not see a plant that drops it", dk, 1e3 * TOL_MAX_V, dev_out_mv.(dk));
end
fprintf("PASS: heterogeneous 3S4P S6 group matches the independent group solver (max %.4f mV, RMSE %.4f mV, tolerance %.1f mV; " + ...
    "equal split %.2f mV, no hysteresis %.2f mV, each deviation type left out >= %.2f mV; %.0f s) -> %s\n", max_mv, rmse_mv, ...
    1e3 * TOL_MAX_V, eq_mv, noh_mv, min(cellfun(@(k) dev_out_mv.(k), cellstr(dev_keys))), toc(t_test), out_root);


function res = run_one(job, out_dir)
if ~isfolder(out_dir)
    mkdir(out_dir);
end
job_file = fullfile(out_dir, "job.json");
write_json(job_file, job);
res = bms_engine.run_job(job_file, out_dir);
end


function write_json(file, s)
fid = fopen(file, "w", "n", "UTF-8");
assert(fid > 0, "cannot write %s", file);
fwrite(fid, jsonencode(s, "PrettyPrint", true), "char");
fclose(fid);
end


function tab = raw_tables(file)
% the 25 degC column of the stage tables read from the plant JSON itself (layout of
% engine/plant/m50t_<stage>.json: soc_bp N, temp_bp_k M, ocv_v / r0_ohm N x M, r_rc_ohm /
% tau_rc_s n_rc x N, hysteresis.max_v N or scalar, hysteresis.rate scalar or N), one row per
% SOC breakpoint: [OCV, R0, R1, tau1, R2, tau2, Mmax, rate]. Independent of
% bms_engine.m50t_cell_params, which builds the plant's tables.
d = jsondecode(fileread(file));
bp = d.soc_bp(:);
n = numel(bp);
tk = d.temp_bp_k(:)';
k = find(abs(tk - 298.15) < 1e-9, 1);
assert(~isempty(k), "the plant file has no 25 degC column");
assert(isequal(size(d.ocv_v), [n, numel(tk)]) && isequal(size(d.r0_ohm), [n, numel(tk)]), "ocv_v / r0_ohm must be N x M in the plant JSON");
assert(d.n_rc == 2 && isequal(size(d.r_rc_ohm), [2, n]) && isequal(size(d.tau_rc_s), [2, n]), "r_rc_ohm / tau_rc_s must be 2 x N in the plant JSON");
hy = d.hysteresis;
assert(string(hy.model) == "oneStateModel" && all(hy.instantaneous_v(:) == 0), "the group reference needs the one-state hysteresis with instantaneous term 0");
tab = struct();
tab.capacity_ah = d.capacity_ah;
tab.bp = bp;
tab.V = [d.ocv_v(:, k), d.r0_ohm(:, k), d.r_rc_ohm(1, :)', d.tau_rc_s(1, :)', d.r_rc_ohm(2, :)', d.tau_rc_s(2, :)', ...
    hy.max_v(:) .* ones(n, 1), hy.rate(:) .* ones(n, 1)];
end


function txt = loader_matches_raw(cell, file)
% the tables bms_engine.m50t_cell_params handed to the plant equal the plant JSON (every
% temperature column, the RC rows, the hysteresis vectors expanded over the SOC breakpoints)
d = jsondecode(fileread(file));
n = numel(d.soc_bp);
m = numel(d.temp_bp_k);
same = @(a, b) isequal(size(a), size(b)) && all(abs(a(:) - b(:)) <= 1e-12 * max(1, abs(b(:))));
assert(same(cell.soc_bp(:), d.soc_bp(:)) && same(cell.temp_bp_k(:), d.temp_bp_k(:)), "loader: breakpoints differ from the plant JSON");
assert(abs(cell.capacity_ah - d.capacity_ah) <= 1e-12, "loader: capacity differs from the plant JSON");
assert(same(cell.ocv_v, d.ocv_v) && same(cell.r0_ohm, d.r0_ohm), "loader: ocv_v / r0_ohm (N x M) differ from the plant JSON");
assert(same(cell.r_rc_ohm, d.r_rc_ohm) && same(cell.tau_rc_s, d.tau_rc_s), "loader: r_rc_ohm / tau_rc_s differ from the plant JSON");
hy = d.hysteresis;
assert(string(cell.hysteresis.model) == string(hy.model) && cell.hysteresis.initial_state == hy.initial_state, "loader: hysteresis model / initial state");
assert(same(cell.hysteresis.max_v(:), hy.max_v(:) .* ones(n, 1)) && same(cell.hysteresis.rate(:), hy.rate(:) .* ones(n, 1)) && ...
    same(cell.hysteresis.instantaneous_v(:), hy.instantaneous_v(:) .* ones(n, 1)), "loader: hysteresis vectors differ from the plant JSON");
txt = sprintf("bms_engine.m50t_cell_params tables equal the plant JSON (%d SOC x %d T, 2 RC rows, hysteresis vectors)", n, m);
end


function [y, dy] = lookup(tab, s)
% linear interpolation of every table column at the column of SOC values s (clamped to the
% breakpoints); dy = slope of the segment that holds s
s = min(max(s, tab.bp(1)), tab.bp(end));
k = discretize(s, tab.bp);
x0 = tab.bp(k);
x1 = tab.bp(k + 1);
w = (s - x0) ./ (x1 - x0);
v0 = tab.V(k, :);
v1 = tab.V(k + 1, :);
y = v0 + w .* (v1 - v0);
if nargout > 1
    dy = (v1 - v0) ./ (x1 - x0);
end
end


function [v_out, aux] = group_sim(tab, t, i_pack, soc0, h0, dev, np, dt_max, split, with_hyst)
% Series groups of np parallel cells driven by the pack current (+charge). split "group":
% equal terminal voltage inside a group, cell currents summing to the group current; "equal":
% I / np per cell, group voltage = mean cell voltage. Output: group voltages at t (n x ns).
ns = size(soc0, 1);
n = numel(t);
Q = 3600 * tab.capacity_ah * (1 + dev.capacity_pct / 100);     % A s, ns x np
q = soc0 .* Q;
v1 = zeros(ns, np);
v2 = zeros(ns, np);
h = h0;
f_ocv = 1 + dev.ocv_pct / 100;
f_r0 = 1 + dev.r0_pct / 100;
f_rc = 1 + dev.rc_pct / 100;
f_tau = 1 + dev.tau_pct / 100;
hy = double(with_hyst);
rate_const = all(tab.V(:, 8) == tab.V(1, 8));                   % a scalar rate needs no mid-step lookup
v_out = zeros(n, ns);
aux = struct("i_cell", zeros(n, ns * np), "soc", zeros(n, ns * np), "h", zeros(n, ns * np));
[v_out(1, :), ic, s] = group_out(tab, q, Q, v1, v2, h, f_ocv, f_r0, hy, i_pack(1), split);
aux.i_cell(1, :) = ic(:)';
aux.soc(1, :) = s(:)';
aux.h(1, :) = h(:)';
for j = 2:n
    I = i_pack(j - 1);                                  % held over (t(j-1), t(j)]
    span = t(j) - t(j - 1);
    nsub = max(1, ceil(span / dt_max - 1e-9));
    dt = span / nsub;
    for kk = 1:nsub
        s = q ./ Q;
        [y, dy] = lookup(tab, s(:));
        ocv = reshape(y(:, 1), ns, np) .* f_ocv;
        docv = reshape(dy(:, 1), ns, np) .* f_ocv;
        r0 = reshape(y(:, 2), ns, np) .* f_r0;
        R1 = reshape(y(:, 3), ns, np) .* f_rc;
        T1 = reshape(y(:, 4), ns, np) .* f_tau;
        R2 = reshape(y(:, 5), ns, np) .* f_rc;
        T2 = reshape(y(:, 6), ns, np) .* f_tau;
        mmax = hy * reshape(y(:, 7), ns, np);
        a1 = exp(-dt ./ T1);
        a2 = exp(-dt ./ T2);
        E = ocv + v1 .* a1 + v2 .* a2 + h .* mmax;        % cell voltage at zero current at the step end
        Z = r0 + R1 .* (1 - a1) + R2 .* (1 - a2) + docv .* dt ./ Q;
        if split == "group"
            V = (I + sum(E ./ Z, 2)) ./ sum(1 ./ Z, 2);   % equal terminal voltage, sum of currents = I
            i = (V - E) ./ Z;
        else
            i = (I / np) * ones(ns, np);
        end
        v1 = a1 .* v1 + R1 .* (1 - a1) .* i;
        v2 = a2 .* v2 + R2 .* (1 - a2) .* i;
        if with_hyst
            if rate_const
                rate = tab.V(1, 8);
            else
                ym = lookup(tab, reshape(s + 0.5 * i * dt ./ Q, [], 1));     % rate at the mid-step SOC
                rate = reshape(ym(:, 8), ns, np);
            end
            sg = sign(i);
            h = sg + (h - sg) .* exp(-rate .* abs(i) * dt ./ Q);
        end
        q = q + i * dt;
    end
    [v_out(j, :), ic, s] = group_out(tab, q, Q, v1, v2, h, f_ocv, f_r0, hy, i_pack(j), split);
    aux.i_cell(j, :) = ic(:)';
    aux.soc(j, :) = s(:)';
    aux.h(j, :) = h(:)';
end
end


function [vrow, ic, s] = group_out(tab, q, Q, v1, v2, h, f_ocv, f_r0, hy, I, split)
% group voltages (1 x ns) at the present states with the (post-step) current I, the cell
% currents and the cell SOCs
[ns, np] = size(q);
s = q ./ Q;
y = lookup(tab, s(:));
e = reshape(y(:, 1), ns, np) .* f_ocv + v1 + v2 + h .* (hy * reshape(y(:, 7), ns, np));
r0 = reshape(y(:, 2), ns, np) .* f_r0;
if split == "group"
    V = (I + sum(e ./ r0, 2)) ./ sum(1 ./ r0, 2);
    ic = (V - e) ./ r0;
else
    ic = (I / np) * ones(ns, np);
    V = mean(e + r0 .* ic, 2);
end
vrow = V';
end
