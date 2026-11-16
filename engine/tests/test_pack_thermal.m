% TEST_PACK_THERMAL  The heat model of the pack (pack.thermal of a job).
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_pack_thermal.m')"
%
% A job without pack.thermal runs as before: every cell at pack.temperature_c. With pack.thermal every cell is one
% thermal mass that its own losses heat, with a thermal resistance to the ambient, to its neighbours in the group
% and to its neighbours in the next group (bms_engine.build_pack_library Thermal = true,
% bms_engine.build_intergroup_heat, bms_engine.build_harness Thermal = ...). The cell tables do not depend on
% temperature, so the heat model must not change any voltage or current.
%
% Part A, names only (2S2P, no model is built):
%   a job without heat model keeps the harness name it had (bms_harness_<ns>s<np>p_<DUT key>); a heat model gives
%   another name of the same form; the name depends on the paths between groups but not on their order; the DUT key
%   stays the key of the DUT; paths that name a group or a cell the pack does not have are refused.
% Part B, six short jobs in this one MATLAB session (stage S0, 16 A discharge, shared cache engine/harness):
%   1  2S2P without heat model: the reference.
%   2  2S2P with heat model, the DUT gets the temperature profile of the job: voltages, current and every DUT
%      output equal the reference within 1e-6; plant.csv has temp_cell_<k>_<j>_c and temp_amb_c; every cell starts
%      at the start temperature and warms; a cell with a larger resistance to the ambient ends warmer; the heat that
%      the cells store and give off equals the ohmic loss of the cells (stage S0 has no other loss) within 3 %.
%   3  the same, the DUT gets the hottest cell: the temperature in signals.csv is the hottest cell of plant.csv at
%      every tick; the model is the one of job 2 (the choice is a variable, not a block).
%   4  the same with an (almost) open path between the groups: the groups end further apart than in job 2, again
%      in the model of job 2.
%   5  2S2P with other paths between the groups (as a hexagonal layout has them): another model.
%   6  2S1P with heat model: the generated group of one cell has no port for heat paths, so the path the job names
%      is left out with a warning; each cell exchanges heat with the ambient only.
% Writes runs/pack_thermal/summary.json.

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
fprintf("MATLAB %s\n", version);
t_all = tic;
tmp = string(tempname);
mkdir(tmp);

% ---- Part A: names
dut = struct("entry", "bms_dut_step_v2", "sources", string(fullfile(repo, "dut", "examples", "protection_v2", "bms_protection_v2.c")), ...
    "include_dirs", string(fullfile(repo, "dut", "interface")));
k0 = bms_engine.build_harness(2, 2, dut, KeyOnly = true);
assert(k0.model == "bms_harness_2s2p_" + k0.dut_key, "A: the name of a harness without heat model changed: %s", k0.model);
for none = {struct(), struct("model", "none"), struct("model", [])}
    k = bms_engine.build_harness(2, 2, dut, KeyOnly = true, Thermal = none{1});
    assert(k.model == k0.model, "A: no heat model must give the name without one");
end
square = struct("model", "lumped", "paths", [1 1 1; 1 2 2]);
k1 = bms_engine.build_harness(2, 2, dut, KeyOnly = true, Thermal = square);
k1b = bms_engine.build_harness(2, 2, dut, KeyOnly = true, Thermal = struct("model", "lumped", "paths", [1 2 2; 1 1 1; 1 2 2]));
k2 = bms_engine.build_harness(2, 2, dut, KeyOnly = true, Thermal = struct("model", "lumped", "paths", [1 1 1; 1 2 2; 1 2 1]));
k3 = bms_engine.build_harness(2, 2, dut, KeyOnly = true, Thermal = struct("model", "lumped", "paths", []));
names = [k0.model, k1.model, k2.model, k3.model];
assert(numel(unique(names)) == 4, "A: the heat model and its paths must be part of the harness name: %s", strjoin(names, ", "));
assert(k1.model == k1b.model, "A: the order of the paths, or a path given twice, must not change the name");
assert(all(~cellfun(@isempty, regexp(cellstr(names), "^bms_harness_2s2p_[0-9a-f]{8}$", "once"))), "A: the form of the names");
assert(k1.dut_key == k0.dut_key && k1.dut_key_sha256 == k0.dut_key_sha256, "A: the DUT key is the key of the DUT");
for bad = {[2 1 1], [1 3 1], [1 1 0], [1 1.5 1], [1 1]}
    refused = false;
    try
        bms_engine.build_harness(2, 2, dut, KeyOnly = true, Thermal = struct("model", "lumped", "paths", bad{1}));
    catch err
        refused = string(err.identifier) == "bms_engine:buildHarness:thermal";
    end
    assert(refused, "A: the paths %s must be refused", mat2str(bad{1}));
end
refused = false;
try
    bms_engine.build_harness(2, 2, dut, KeyOnly = true, Thermal = struct("model", "finite_elements"));
catch err
    refused = string(err.identifier) == "bms_engine:buildHarness:thermal";
end
assert(refused, "A: an unknown heat model must be refused");
fprintf("A: names %s (none), %s (square), %s (other paths), %s (no paths)\n", names(1), names(2), names(3), names(4));

% ---- Part B: six jobs in this session
base = jsondecode(fileread(fullfile(repo, "engine", "tests", "jobs", "smoke_cov_3s4p.json")));
base.sim.coverage = false;
base.pack.ns = 2;
base.pack.np = 2;
base.pack.cell_stage = "S0";
base.pack.initial_soc = 0.8;
base.pack.deviation = struct("capacity_pct", 0, "r0_pct", 0, "ocv_pct", 0);
base.stimulus.stop_time_s = 60.0;
base.stimulus.request = struct("t", 0.0, "i_a", -16.0);
MASS = 70;
R_AMB = [8 12; 20 20];
thermal = struct("model", "lumped", "thermal_mass_j_per_k", MASS, "r_ambient_k_per_w", R_AMB, "r_intercell_k_per_w", 5, ...
    "r_intergroup_k_per_w", 5, "intergroup_paths", [1 1 1; 1 2 2], "ambient_c", 25, "initial_temperature_c", 25, ...
    "temperature_source", "stimulus");
jobs = struct("name", {"plain", "stimulus", "pack_max", "open", "other_paths", "one_cell"}, "job", cell(1, 6));
jobs(1).job = base;
jobs(2).job = with_thermal(base, thermal);
t3 = thermal;
t3.temperature_source = "pack_max";
jobs(3).job = with_thermal(base, t3);
t4 = thermal;
t4.r_intergroup_k_per_w = 1e6;
jobs(4).job = with_thermal(base, t4);
t5 = thermal;
t5.intergroup_paths = [1 1 1; 1 2 2; 1 2 1];
jobs(5).job = with_thermal(base, t5);
one = base;
one.pack.np = 1;
one.stimulus.request.i_a = -8.0;
t6 = thermal;
t6.r_ambient_k_per_w = [8; 20];
t6.intergroup_paths = [1 1 1];
jobs(6).job = with_thermal(one, t6);

runs = cell(1, numel(jobs));
models = strings(1, numel(jobs));
try
    for q = 1:numel(jobs)
        j = jobs(q).job;
        j.id = "PACK-THERMAL-" + jobs(q).name;
        job_file = fullfile(tmp, "job" + q + ".json");
        write_text(job_file, jsonencode(j, "PrettyPrint", true));
        out = fullfile(tmp, "run" + q);
        r = bms_engine.run_job(job_file, out);
        assert(r.engine_status == "ok", "B%d (%s): run_job failed: %s", q, jobs(q).name, r.error);
        models(q) = string(r.model);
        runs{q} = struct("r", r, "S", readtable(fullfile(out, "signals.csv")), ...
            "P", readtable(fullfile(out, "plant.csv"), "VariableNamingRule", "preserve"));
        fprintf("B%d %-12s %s (%s, library %s), %d ticks, simulated in %.1f s\n", q, jobs(q).name, r.model, ...
            r.harness.status, r.pack_library, r.ticks, r.sim_wall_s);
    end
catch err
    rmdir(tmp, "s");
    rethrow(err);
end

% 1: the reference has no trace of a heat model
r1 = runs{1};
assert(r1.r.model == "bms_harness_2s2p_" + r1.r.dut.dut_key && ~contains(r1.r.pack_library, "thermal"), "B1: name or library");
assert(~isfield(r1.r, "pack_thermal"), "B1: result.json names a heat model");
assert(isequal(string(r1.P.Properties.VariableNames), ["t", "v_group_1", "v_group_2", "i_pack_a", "i_cmd_a"]), "B1: plant.csv columns");

% 2: the heat model changes temperatures only
r2 = runs{2};
assert(r2.r.pack_library == "bms_thermal_pack_2p_rc2h" && r2.r.pack_library ~= r1.r.pack_library && models(2) ~= models(1), ...
    "B2: library or model");
same = ["max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c"];
worst = 0;
for c = same
    worst = max(worst, max(abs(r2.S.(c) - r1.S.(c))));
end
assert(worst <= 1e-6, "B2: the heat model changed what the DUT saw by %.3g", worst);
discrete = setdiff(string(r1.S.Properties.VariableNames), [same, "t"]);
for c = discrete
    assert(isequal(r2.S.(c), r1.S.(c)), "B2: the heat model changed the DUT output %s", c);
end
v_plain = interp1(r1.P.t, [r1.P.v_group_1, r1.P.v_group_2], r2.P.t);
assert(max(abs([r2.P.v_group_1, r2.P.v_group_2] - v_plain), [], "all") <= 1e-6, "B2: the heat model changed a group voltage");
cells = ["temp_cell_1_1_c", "temp_cell_1_2_c", "temp_cell_2_1_c", "temp_cell_2_2_c"];
assert(isequal(string(r2.P.Properties.VariableNames), ["t", "v_group_1", "v_group_2", "i_pack_a", "i_cmd_a", cells, "temp_amb_c"]), ...
    "B2: plant.csv columns: %s", strjoin(string(r2.P.Properties.VariableNames), ", "));
T2 = r2.P{:, cells};
assert(max(abs(T2(1, :) - 25)) < 1e-6 && all(r2.P.temp_amb_c == 25), "B2: start or ambient temperature");
assert(all(diff(T2) >= -1e-9, "all") && all(T2(end, :) > 25.05), "B2: every cell must warm under a constant load: %s", mat2str(T2(end, :), 6));
assert(T2(end, 2) > T2(end, 1) && min(T2(end, 3:4)) > max(T2(end, 1:2)), ...
    "B2: a larger resistance to the ambient must end warmer: %s", mat2str(T2(end, :), 6));
pt = r2.r.pack_thermal;
assert(string(pt.model) == "lumped" && string(pt.temperature_source) == "stimulus" && pt.ambient_c == 25 ...
    && pt.initial_temperature_c == 25 && pt.intergroup_paths == 2, "B2: result.pack_thermal");
assert(abs(pt.cell_temperature_max_c - max(T2, [], "all")) < 1e-9 && abs(pt.cell_temperature_min_c - 25) < 1e-6, "B2: the range in result.json");
% heat balance: what the cells store plus what they give to the ambient is the ohmic loss of the cells (stage S0
% has no RC pair and no hysteresis); the cells of a group are equal, so each carries half the pack current
cellp = bms_engine.m50t_cell_params("S0");
t = r2.P.t;
i_cell = r2.P.i_pack_a / 2;
soc = 0.8 + cumtrapz(t, i_cell) / (3600 * cellp.capacity_ah);
r0 = interp1(cellp.soc_bp(:), cellp.r0_ohm(:, 1), soc, "linear", "extrap");
loss_j = 4 * trapz(t, i_cell .^ 2 .* r0);
stored_j = MASS * sum(T2(end, :) - T2(1, :));
r_amb = reshape(R_AMB.', 1, []);
given_j = sum(trapz(t, (T2 - 25) ./ r_amb));
balance = (stored_j + given_j) / loss_j;
assert(abs(balance - 1) < 0.03, "B2: the cells store and give off %.2f J, their ohmic loss is %.2f J", stored_j + given_j, loss_j);

% 3: the DUT gets the hottest cell, in the same model
r3 = runs{3};
assert(models(3) == models(2) && r3.r.harness.status == "cached", "B3: the choice of the temperature must not need another model");
T3 = r3.P{:, cells};
hottest = interp1(r3.P.t, max(T3, [], 2), r3.S.t);
gap = max(abs(r3.S.temperature_c - hottest));
assert(gap < 0.02, "B3: the DUT temperature is off the hottest cell by %.4f K", gap);
assert(max(abs(T3 - T2), [], "all") < 1e-6 && string(r3.r.pack_thermal.temperature_source) == "pack_max", "B3: cell temperatures or result");
assert(r3.S.temperature_c(end) > 25.05, "B3: the DUT must see the pack warm");

% 4: an open path between the groups leaves them further apart
r4 = runs{4};
assert(models(4) == models(2), "B4: a resistance is a variable, not a block");
T4 = r4.P{:, cells};
apart = @(T) mean(T(end, 3:4)) - mean(T(end, 1:2));
assert(apart(T4) > apart(T2) + 1e-4, "B4: groups %.4f K apart with the open path, %.4f K with it", apart(T4), apart(T2));

% 5: other paths between the groups are another model
assert(models(5) ~= models(2) && models(5) ~= models(1), "B5: other paths need a model of their own");
T5 = runs{5}.P{:, cells};
assert(apart(T5) < apart(T2), "B5: one more path between the groups must bring them closer: %.4f K against %.4f K", apart(T5), apart(T2));

% 6: one cell per group
r6 = runs{6};
assert(r6.r.pack_library == "bms_thermal_pack_1p_rc2h", "B6: library");
T6 = r6.P{:, ["temp_cell_1_1_c", "temp_cell_2_1_c"]};
assert(all(T6(end, :) > 25.05) && T6(end, 2) > T6(end, 1), "B6: both cells warm, the one with the larger resistance more: %s", mat2str(T6(end, :), 6));
assert(r6.r.pack_thermal.intergroup_paths == 0 && isfield(r6.r, "warnings") ...
    && any(contains(string(r6.r.warnings), "one cell per group")), "B6: the path that was left out must be named in warnings");
assert(~isfield(r2.r, "warnings"), "B2: a pack with its paths has no warning");

summary = struct("matlab", string(version), "models", models, "worst_electrical_difference", worst, ...
    "heat_balance_ratio", balance, "loss_j", loss_j, "end_temperatures_c", T2(end, :), ...
    "dut_temperature_gap_k", gap, "groups_apart_k", struct("paths", apart(T2), "open", apart(T4), "more_paths", apart(T5)), ...
    "one_cell_end_c", T6(end, :), "wall_s", toc(t_all));
out_dir = fullfile(repo, "runs", "pack_thermal");
if ~isfolder(out_dir)
    mkdir(out_dir);
end
write_text(fullfile(out_dir, "summary.json"), jsonencode(summary, "PrettyPrint", true));
rmdir(tmp, "s");
fprintf("heat balance %.4f (stored and given off %.1f J of %.1f J lost); electrical difference %.2g; DUT temperature gap %.4f K\n", ...
    balance, stored_j + given_j, loss_j, worst, gap);
fprintf("test_pack_thermal: all checks passed in %.0f s\n", toc(t_all));


function job = with_thermal(job, thermal)
job.pack.thermal = thermal;
end


function write_text(file, text)
fid = fopen(file, "w", "n", "UTF-8");
fwrite(fid, unicode2native(char(text), "UTF-8"));
fclose(fid);
end
