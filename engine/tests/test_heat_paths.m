% TEST_HEAT_PATHS  The Simscape component with the heat paths of a thermal network file (bms_engine.build_heat_paths).
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_heat_paths.m')"
%
% A thermal network file of the pack repository's layout editor (schema bms-sils/thermal-network/draft; the three
% files of tests/fixtures/pack_layout, written by its command export_thermal_network.py) names pairs of cells with a
% resistance each and, with a base plate, one resistance from every cell to the plate. The component of
% bms_engine.build_heat_paths holds all of them; the values are parameters of its block.
%
% Part A, the file (no model runs): the same arguments give the same name and the same bytes, and the file holds no
%   resistance of the network; another set of pairs or another plate flag gives another name; pairs that name a cell
%   outside the pack, a first cell that is not before the second, rows out of order or twice, and a component without
%   path and plate are refused; a component with the plate only is written.
% Part B, the numbers, for each of the three files: a model in which every cell is a thermal mass
%   (thermal_mass_j_per_k) with a constant 1 W of heat and its own resistance to an ambient at 25 degC
%   (r_ambient_k_per_w), the cells joined by the component with the file's resistances (block parameters from the
%   model workspace) and, with a base plate, the plate at 25 degC. It runs for 40 times the slowest time constant of
%   the network. The end temperatures are at most 1e-3 K from reference.temp_cell_c of the file and at most 1e-6 K
%   from the steady state that MATLAB solves from the file's numbers; the heat that leaves through the resistances to
%   the ambient and to the plate equals the heat put in within 1e-6 of it.
% Part C: the model of the plate file with every path resistance halved and the plate resistance doubled (block
%   parameters only: the component is the same file): the end temperatures are at most 1e-6 K from the steady state
%   MATLAB solves for these values and differ from those of part B.
% Part D, the harness (bms_engine.build_harness Thermal model "network", bms_engine.run_job with pack.thermal of the
%   model "network"; 3S4P, stage S0, 24 A discharge for 900 s, below the discharge trip of the example DUT):
%   names: the pairs and the plate name the model (no heat model, lumped, network with plate, network without plate:
%   four names; the same pairs and plate: the same name), the DUT key stays; pairs out of order, twice, out of the
%   pack or with the first cell after the second are refused.
%   D1 without heat model, D2 with the network of the plate file: what the DUT saw and did is the same within 1e-6;
%   every cell starts at 25 degC; result.pack_thermal names the model "network" and the paths between groups. Every
%   cell carries the same current and has the same resistance, so every cell is heated alike: the heat each cell
%   stored plus what it gave off through the file's network (to its neighbours, the ambient and the plate) is the same
%   for every cell within 0.5 %, and at least three times less alike when the paths are left out of that sum (the
%   paths matter); the sum is the ohmic loss of the cells within 3 %.
%   D3 the same, the DUT gets the hottest cell: the same model, from the cache. D4 the network without the plate:
%   another model, and every cell ends warmer than in D2. D5 the same as D2, the DUT gets one cell (temperature_source
%   "sensor", temperature_cell [1 1], as for a sensor of the layout on that cell): the same model, from the cache; the
%   DUT temperature follows cell (1, 1) within 0.02 K and ends more than 0.1 K below the hottest cell.
%   D6 the network without the plate, sensors on cells (1, 1) and (2, 2) (temperature_cells), the air at 60 degC for
%   420 s and then at 30 degC (ambient_profile), 1200 s: plant.csv has that air; the DUT gets the hotter of the two
%   sensors at every tick (all above the split) within 0.02 K; OT trips while the air is hot, and recovers after the
%   air has cooled, and the current flows again. D7 the same sensors in air at 0 degC, 120 s: the DUT gets the colder
%   of the two (all below the split) within 0.02 K, and not the hotter one.

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
fprintf("MATLAB %s\n", version);
t_all = tic;
tmp = string(tempname);
mkdir(tmp);
fixtures = fullfile(repo, "tests", "fixtures", "pack_layout");
load_system("nesl_utility");

% ---- Part A: the file
net = read_network(fullfile(fixtures, "3s4p_grid_plate.thermal.json"));
pairs = net.paths(:, 1:4);
n1 = bms_engine.build_heat_paths(3, 4, pairs, true, tmp);
f1 = component_file(tmp, n1);
t1 = fileread(f1);
n2 = bms_engine.build_heat_paths(3, 4, pairs, true, tmp);
assert(n2 == n1 && strcmp(fileread(f1), t1), "A: the same arguments must give the same name and the same bytes");
assert(~isempty(regexp(n1, "^bms_thermal_net_3s4p\.HeatPaths_[0-9a-f]{8}$", "once")), "A: the form of the name: %s", n1);
for r = unique(net.paths(:, 5)).'
    assert(~contains(t1, sprintf("%.9g", r)), "A: the file must not hold a resistance of the network (%.9g)", r);
end
assert(count(t1, "foundation.thermal.elements.resistance") == size(pairs, 1) + 3, ...
    "A: one resistance per path and one per group to the plate (a loop over its cells)");
n3 = bms_engine.build_heat_paths(3, 4, pairs, false, tmp);
n4 = bms_engine.build_heat_paths(3, 4, pairs(2:end, :), true, tmp);
assert(numel(unique([n1, n3, n4])) == 3, "A: the pairs and the plate flag must be part of the name");
assert(~contains(fileread(component_file(tmp, n3)), "Plate"), "A: a component without the plate has no plate");
refusals = {
    [4 1 4 2], true, "pairs"          % a group the pack has not
    [1 1 1 5], true, "pairs"          % a cell the groups have not
    [1 2 1 1], true, "pairs"          % the first cell after the second
    [1 1 1 1], true, "pairs"          % a cell with itself
    [1 1 2 1; 1 1 1 2], true, "pairs" % rows out of order
    [1 1 1 2; 1 1 1 2], true, "pairs" % a pair twice
    zeros(0, 4), false, "empty"       % nothing to hold
    };
for i = 1:size(refusals, 1)
    refused = "";
    try
        bms_engine.build_heat_paths(3, 4, refusals{i, 1}, refusals{i, 2}, tmp);
    catch err
        refused = string(err.identifier);
    end
    assert(refused == "bms_engine:buildHeatPaths:" + refusals{i, 3}, ...
        "A: refusal %d must raise bms_engine:buildHeatPaths:%s (it raised '%s')", i, refusals{i, 3}, refused);
end
n5 = bms_engine.build_heat_paths(3, 4, zeros(0, 4), true, tmp);
t5 = fileread(component_file(tmp, n5));
assert(contains(t5, "PlateResistance") && ~contains(t5, "        Resistance = {"), "A: a component with the plate only");
fprintf("A: the component file: all checks passed\n");

% ---- Part B: the numbers of the three files
cases = ["3s4p_grid", "4s3p_staggered", "3s4p_grid_plate"];
summary = struct("release", string(version("-release")), "cases", struct([]));
for c = cases
    net = read_network(fullfile(fixtures, c + ".thermal.json"));
    r = run_network(net, net.paths(:, 5).', net.r_plate, tmp, c);
    d_ref = max(abs(r.temp_c - net.reference), [], "all");
    d_solve = max(abs(r.temp_c - r.solved_c), [], "all");
    d_file = max(abs(r.solved_c - net.reference), [], "all");
    fprintf("B: %-16s %d paths, plate %d, %6.0f s simulated: end vs reference %.2e K, vs MATLAB solve %.2e K, " + ...
        "solve vs reference %.2e K, heat out / in %.9f\n", c, size(net.paths, 1), r.plate, r.stop_s, d_ref, d_solve, ...
        d_file, r.heat_out_w / r.heat_in_w);
    assert(d_ref <= 1e-3, "B %s: the end temperatures are %.3g K from the reference of the file", c, d_ref);
    assert(d_solve <= 1e-6, "B %s: the end temperatures are %.3g K from the steady state of the numbers", c, d_solve);
    assert(abs(r.heat_out_w - r.heat_in_w) <= 1e-6 * r.heat_in_w, "B %s: heat out %.9g W, heat in %.9g W", c, ...
        r.heat_out_w, r.heat_in_w);
    summary.cases = [summary.cases, struct("file", c + ".thermal.json", "component", r.component, ...
        "paths", size(net.paths, 1), "plate", r.plate, "simulated_s", r.stop_s, ...
        "max_diff_reference_k", d_ref, "max_diff_matlab_solve_k", d_solve, "heat_out_over_in", r.heat_out_w / r.heat_in_w, ...
        "temp_cell_c", r.temp_c)];
    if c == "3s4p_grid_plate"
        base = r;
    end
end

% ---- Part C: other values, the same component
net = read_network(fullfile(fixtures, "3s4p_grid_plate.thermal.json"));
r = run_network(net, 0.5 * net.paths(:, 5).', 2 * net.r_plate, tmp, "3s4p_grid_plate_c");
d_solve = max(abs(r.temp_c - r.solved_c), [], "all");
moved = max(abs(r.temp_c - base.temp_c), [], "all");
fprintf("C: halved paths, doubled plate: same component %d, end vs MATLAB solve %.2e K, moved %.3f K\n", ...
    r.component == base.component, d_solve, moved);
assert(r.component == base.component, "C: other values must use the same component");
assert(d_solve <= 1e-6, "C: the end temperatures are %.3g K from the steady state of the values", d_solve);
assert(moved > 0.1, "C: the values of the block must change the temperatures");
summary.part_c = struct("max_diff_matlab_solve_k", d_solve, "max_change_k", moved);

% ---- Part D: the harness (bms_engine.build_harness Thermal model "network", bms_engine.run_job pack.thermal)
dut = struct("entry", "bms_dut_step_v2", "sources", string(fullfile(repo, "dut", "examples", "protection_v2", "bms_protection_v2.c")), ...
    "include_dirs", string(fullfile(repo, "dut", "interface")));
plate_net = read_network(fullfile(fixtures, "3s4p_grid_plate.thermal.json"));
grid_net = read_network(fullfile(fixtures, "3s4p_grid.thermal.json"));
k_none = bms_engine.build_harness(3, 4, dut, KeyOnly = true);
k_lumped = bms_engine.build_harness(3, 4, dut, KeyOnly = true, Thermal = struct("model", "lumped", "paths", [1 1 1; 2 1 1]));
k_plate = bms_engine.build_harness(3, 4, dut, KeyOnly = true, ...
    Thermal = struct("model", "network", "pairs", plate_net.paths(:, 1:4), "plate", true));
k_plate2 = bms_engine.build_harness(3, 4, dut, KeyOnly = true, ...
    Thermal = struct("model", "network", "pairs", plate_net.paths(:, 1:4), "plate", true));
k_grid = bms_engine.build_harness(3, 4, dut, KeyOnly = true, ...
    Thermal = struct("model", "network", "pairs", grid_net.paths(:, 1:4), "plate", false));
names = [k_none.model, k_lumped.model, k_plate.model, k_grid.model];
assert(numel(unique(names)) == 4 && k_plate2.model == k_plate.model, "D: the pairs and the plate must name the model: %s", ...
    strjoin(names, ", "));
assert(k_plate.dut_key == k_none.dut_key, "D: the DUT key is the key of the DUT");
for bad = {plate_net.paths([2 1], 1:4), [1 1 4 1], [1 2 1 1], [1 1 1 2; 1 1 1 2]}
    refused = false;
    try
        bms_engine.build_harness(3, 4, dut, KeyOnly = true, Thermal = struct("model", "network", "pairs", bad{1}, "plate", false));
    catch err
        refused = string(err.identifier) == "bms_engine:buildHarness:thermal";
    end
    assert(refused, "D: the pairs %s must be refused", mat2str(bad{1}));
end

base = jsondecode(fileread(fullfile(repo, "engine", "tests", "jobs", "smoke_cov_3s4p.json")));
base.sim.coverage = false;
base.pack.initial_soc = 0.9;
base.pack.deviation = struct("capacity_pct", 0, "r0_pct", 0, "ocv_pct", 0);
base.stimulus.stop_time_s = 900.0;
base.stimulus.request = struct("t", 0.0, "i_a", -24.0);   % 6 A per cell; the discharge trip of the DUT is at -26.19 A
djobs = struct("name", {"plain", "plate", "plate_max", "grid", "plate_cell", "air_profile", "cold_air"}, "job", cell(1, 7));
djobs(1).job = base;
djobs(2).job = base;
djobs(2).job.pack.thermal = network_section(plate_net, "stimulus");
djobs(3).job = base;
djobs(3).job.pack.thermal = network_section(plate_net, "pack_max");
djobs(4).job = base;
djobs(4).job.pack.thermal = network_section(grid_net, "stimulus");
djobs(5).job = base;
djobs(5).job.pack.thermal = network_section(plate_net, "sensor");
djobs(5).job.pack.thermal.temperature_cell = [1 1];
djobs(6).job = base;
djobs(6).job.stimulus.stop_time_s = 1200.0;
djobs(6).job.pack.thermal = network_section(grid_net, "sensor");
djobs(6).job.pack.thermal.temperature_cells = [1 1; 2 2];
djobs(6).job.pack.thermal.temperature_split_c = 17.5;
djobs(6).job.pack.thermal.ambient_c = 60;
djobs(6).job.pack.thermal.initial_temperature_c = 44;   % the cells start at 44 degC, the air is at 60 degC
djobs(6).job.pack.thermal.ambient_profile = struct("t", [0 420 421], "c", [60 60 30]);
djobs(7).job = base;
djobs(7).job.stimulus.stop_time_s = 120.0;
djobs(7).job.pack.temperature_c = 0;
djobs(7).job.pack.thermal = network_section(grid_net, "sensor");
djobs(7).job.pack.thermal.temperature_cells = [1 1; 2 2];
djobs(7).job.pack.thermal.temperature_split_c = 17.5;
djobs(7).job.pack.thermal.ambient_c = 0;
djobs(7).job.pack.thermal.initial_temperature_c = 0;
druns = cell(1, numel(djobs));
for q = 1:numel(djobs)
    j = djobs(q).job;
    j.id = "JOB-HEAT-PATHS-" + djobs(q).name;
    job_file = fullfile(tmp, "djob" + q + ".json");
    write_text(job_file, jsonencode(j, "PrettyPrint", true));
    out = fullfile(tmp, "drun" + q);
    r = bms_engine.run_job(job_file, out);
    assert(r.engine_status == "ok", "D%d (%s): run_job failed: %s", q, djobs(q).name, r.error);
    druns{q} = struct("r", r, "S", readtable(fullfile(out, "signals.csv")), ...
        "P", readtable(fullfile(out, "plant.csv"), "VariableNamingRule", "preserve"));
    fprintf("D%d %-10s %s (%s, library %s), %d ticks, simulated in %.1f s\n", q, djobs(q).name, r.model, ...
        r.harness.status, r.pack_library, r.ticks, r.sim_wall_s);
end
d1 = druns{1};
d2 = druns{2};
assert(d2.r.model == k_plate.model && d2.r.pack_library == "bms_thermal_pack_4p_rc2h", "D2: model or library");
% the heat model changes temperatures only
same = ["max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c"];
worst = 0;
for c = same
    worst = max(worst, max(abs(d2.S.(c) - d1.S.(c))));
end
assert(worst <= 1e-6, "D2: the heat model changed what the DUT saw by %.3g", worst);
for c = setdiff(string(d1.S.Properties.VariableNames), [same, "t"])
    assert(isequal(d2.S.(c), d1.S.(c)), "D2: the heat model changed the DUT output %s", c);
end
assert(d1.S.charge_enable(end) == 1 && d1.S.discharge_enable(end) == 1, "D1: the DUT must not trip in this load");
cells = strings(1, 12);
for k = 1:3
    for j = 1:4
        cells((k - 1) * 4 + j) = sprintf("temp_cell_%d_%d_c", k, j);
    end
end
T2 = d2.P{:, cells};
assert(max(abs(T2(1, :) - 25)) < 1e-6 && all(d2.P.temp_amb_c == 25), "D2: start or ambient temperature");
pt = d2.r.pack_thermal;
assert(string(pt.model) == "network" && pt.intergroup_paths == nnz(plate_net.paths(:, 1) ~= plate_net.paths(:, 3)), ...
    "D2: result.pack_thermal: model %s, %d paths between groups", string(pt.model), pt.intergroup_paths);
% every cell carries the same current and has the same resistance, so every cell is heated alike: with the paths of
% the file, the heat each cell stored plus what it gave to its neighbours, the ambient and the plate is the same for
% every cell; without the paths it is not. Their sum is the ohmic loss of the cells (stage S0: no RC pair, no
% hysteresis), within 3 %.
t = d2.P.t;
[g_net, ~] = conductance(plate_net, plate_net.paths(:, 5).', plate_net.r_plate);
g_open = diag(1 ./ reshape(plate_net.r_ambient.', [], 1)) + eye(12) / plate_net.r_plate;
heat = @(g) plate_net.c * (T2(end, :) - T2(1, :)) + trapz(t, (T2 - 25) * g.');
e_net = heat(g_net);
e_open = heat(g_open);
spread = (max(e_net) - min(e_net)) / mean(e_net);
spread_open = (max(e_open) - min(e_open)) / mean(e_open);
cellp = bms_engine.m50t_cell_params("S0");
i_cell = d2.P.i_pack_a / 4;
soc = 0.9 + cumtrapz(t, i_cell) / (3600 * cellp.capacity_ah);
r0 = interp1(cellp.soc_bp(:), cellp.r0_ohm(:, 1), soc, "linear", "extrap");
loss_j = 12 * trapz(t, i_cell .^ 2 .* r0);
balance = sum(e_net) / loss_j;
fprintf("D2: heat per cell %.1f J, spread %.4f %% with the paths, %.2f %% without them; heat balance %.4f; " + ...
    "cells %.2f to %.2f degC\n", mean(e_net), 100 * spread, 100 * spread_open, balance, min(T2(end, :)), max(T2(end, :)));
assert(spread <= 0.005, "D2: with the paths of the file the cells were not heated alike (spread %.3g)", spread);
assert(spread_open >= 3 * max(spread, 1e-4), "D2: the paths must matter (spread %.3g without them)", spread_open);
assert(abs(balance - 1) < 0.03, "D2: the cells store and give off %.1f J, their ohmic loss is %.1f J", sum(e_net), loss_j);
% the DUT gets the hottest cell, in the same model
d3 = druns{3};
assert(d3.r.model == d2.r.model && d3.r.harness.status == "cached", "D3: the choice of the temperature must not need another model");
hottest = interp1(d3.P.t, max(d3.P{:, cells}, [], 2), d3.S.t);
gap = max(abs(d3.S.temperature_c - hottest));
assert(gap < 0.02 && string(d3.r.pack_thermal.temperature_source) == "pack_max", "D3: DUT temperature off the hottest cell by %.4f K", gap);
% without the plate: another model, and the cells end warmer
d4 = druns{4};
T4 = d4.P{:, cells};
assert(d4.r.model == k_grid.model && d4.r.model ~= d2.r.model, "D4: a network without the plate is another model");
assert(min(T4(end, :) - T2(end, :)) > 0.1, "D4: without the plate every cell must end warmer");
% the DUT gets one cell (a sensor of the layout on cell (1, 1)), in the same model
d5 = druns{5};
assert(d5.r.model == d2.r.model && d5.r.harness.status == "cached", "D5: the choice of the cell must not need another model");
T5 = d5.P{:, cells};
corner = interp1(d5.P.t, T5(:, 1), d5.S.t);
gap5 = max(abs(d5.S.temperature_c - corner));
below = max(T5(end, :)) - d5.S.temperature_c(end);
assert(gap5 < 0.02 && string(d5.r.pack_thermal.temperature_source) == "sensor", "D5: DUT temperature off cell (1, 1) by %.4f K", gap5);
assert(below > 0.1, "D5: the DUT must get cell (1, 1), not the hottest cell (%.3f K below it)", below);
fprintf("D5: DUT temperature off cell (1, 1) by %.4f K, %.2f K below the hottest cell at the end\n", gap5, below);
% the air changes during the run; the DUT gets the hotter of two sensors, trips while the air is hot and recovers after
d6 = druns{6};
assert(d6.r.model == k_grid.model && d6.r.harness.status == "cached", "D6: the sensors and the air must not need another model");
P6 = d6.P;
assert(all(abs(P6.temp_amb_c(P6.t <= 420) - 60) < 1e-9) && all(abs(P6.temp_amb_c(P6.t >= 421) - 30) < 1e-9), ...
    "D6: plant.csv must have the air of the profile");
hot6 = interp1(P6.t, max(P6{:, ["temp_cell_1_1_c", "temp_cell_2_2_c"]}, [], 2), d6.S.t);
gap6 = max(abs(d6.S.temperature_c - hot6));
assert(gap6 < 0.02, "D6: the DUT temperature is %.4f K off the hotter sensor", gap6);
k_trip6 = find(d6.S.trip_ot == 1, 1);
k_back6 = find(d6.S.t > 421 & d6.S.trip_ot == 0, 1);
assert(~isempty(k_trip6) && d6.S.t(k_trip6) < 420, "D6: OT must trip while the air is hot");
assert(~isempty(k_back6) && d6.S.temperature_c(k_back6) < 50, "D6: OT must recover after the air has cooled");
assert(any(abs(P6.i_pack_a(P6.t > d6.S.t(k_back6) + 1)) > 20), "D6: the current must flow again after the recovery");
fprintf("D6: the hotter sensor within %.4f K; OT trips at %.1f s (air 60 degC) and recovers at %.1f s (air 30 degC, DUT %.2f degC)\n", ...
    gap6, d6.S.t(k_trip6), d6.S.t(k_back6), d6.S.temperature_c(k_back6));
% cold air: below the split the DUT gets the colder sensor
d7 = druns{7};
P7 = d7.P;
pair7 = P7{:, ["temp_cell_1_1_c", "temp_cell_2_2_c"]};
cold7 = interp1(P7.t, min(pair7, [], 2), d7.S.t);
warm7 = interp1(P7.t, max(pair7, [], 2), d7.S.t);
gap7 = max(abs(d7.S.temperature_c - cold7));
assert(gap7 < 0.02, "D7: the DUT temperature is %.4f K off the colder sensor", gap7);
assert(warm7(end) - d7.S.temperature_c(end) > 0.01, "D7: the DUT must get the colder sensor, not the hotter one");
fprintf("D7: the colder sensor within %.4f K, %.3f K below the hotter one at the end\n", gap7, warm7(end) - d7.S.temperature_c(end));
summary.part_d = struct("models", [d1.r.model, d2.r.model, d4.r.model], "worst_electrical_difference", worst, ...
    "heat_per_cell_j", mean(e_net), "spread_with_paths", spread, "spread_without_paths", spread_open, ...
    "heat_balance_ratio", balance, "end_temperatures_c", T2(end, :), "end_temperatures_no_plate_c", T4(end, :), ...
    "dut_temperature_gap_k", gap, "dut_cell_gap_k", gap5, "dut_cell_below_hottest_k", below, ...
    "air_profile_sensor_gap_k", gap6, "air_profile_trip_s", d6.S.t(k_trip6), "air_profile_recovery_s", d6.S.t(k_back6), ...
    "cold_air_sensor_gap_k", gap7);

out = fullfile(repo, "runs", "heat_paths");
if ~isfolder(out)
    mkdir(out);
end
write_text(fullfile(out, "summary.json"), jsonencode(summary, PrettyPrint = true));
rmpath(char(tmp));
rmdir(tmp, "s");
fprintf("test_heat_paths: all checks passed in %.0f s\n", toc(t_all));


function net = read_network(file)
% The numbers of a thermal network file: ns, np, C, r_ambient (ns x np), paths (M x 5), r_plate ([] without a
% plate) and the reference (ns x np, degC).
raw = jsondecode(fileread(file));
assert(string(raw.schema) == "bms-sils/thermal-network/draft", "%s is no thermal network file", file);
net.ns = double(raw.ns);
net.np = double(raw.np);
net.c = double(raw.thermal_mass_j_per_k);
net.r_ambient = reshape(double(raw.r_ambient_k_per_w), net.ns, net.np);
net.paths = reshape(double(raw.paths), [], 5);
net.r_plate = double(raw.r_plate_k_per_w);
net.reference = reshape(double(raw.reference.temp_cell_c), net.ns, net.np);
end


function th = network_section(net, source)
% pack.thermal of a job with the model "network", from the numbers of a thermal network file (what
% bms_core.pack_thermal.network_job_section writes; the keys run_job.m does not read are left out here).
th = struct("model", "network", "thermal_mass_j_per_k", net.c, "r_ambient_k_per_w", net.r_ambient, ...
    "heat_paths", net.paths, "r_plate_k_per_w", net.r_plate, "ambient_c", 25, "initial_temperature_c", 25, ...
    "temperature_source", source);
end


function file = component_file(directory, name)
parts = split(name, ".");
file = fullfile(directory, "+" + parts(1), parts(2) + ".ssc");
end


function r = run_network(net, r_paths, r_plate, tmp, tag)
% The network with the given path and plate resistances: the cells of a generated bench component (thermal masses,
% 1 W each, a resistance to 25 degC each), joined by the component of bms_engine.build_heat_paths.
ns = net.ns;
np = net.np;
plate = ~isempty(r_plate);
r.plate = plate;
r.component = bms_engine.build_heat_paths(ns, np, net.paths(:, 1:4), plate, tmp);
bench = bench_component(tmp, net, plate);
[g, n] = conductance(net, r_paths, r_plate);
r.solved_c = reshape(25 + g \ ones(n, 1), np, ns).';
r.stop_s = 40 * net.c / min(eig(g));

model = "heat_bench_" + regexprep(tag, "[^A-Za-z0-9]", "_");
new_system(model);
cleanup = onCleanup(@() close_system(model, 0));
add_block("nesl_utility/Simscape Component", model + "/Net", "Position", [100, 100, 200, 200]);
simscape.setBlockComponent(model + "/Net", char(r.component));
add_block("nesl_utility/Simscape Component", model + "/Cells", "Position", [100, 300, 200, 400]);
simscape.setBlockComponent(model + "/Cells", char(bench));
slv = model + "/Solver";
add_block("nesl_utility/Solver Configuration", slv, "Position", [300, 300, 360, 340]);
for k = 1:ns
    simscape.addConnection(model + "/Net", "G" + k, model + "/Cells", "G" + k);
end
if plate
    simscape.addConnection(model + "/Net", "Plate", model + "/Cells", "Plate");
end
simscape.addConnection(model + "/Cells", "Ref", slv, "port");
mws = get_param(model, "ModelWorkspace");
assignin(mws, "r_paths", r_paths);
set_param(model + "/Net", "Resistance", "r_paths");
if plate
    assignin(mws, "r_plate", r_plate);
    set_param(model + "/Net", "PlateResistance", "r_plate");
end
set_param(model, "SolverType", "Variable-step", "Solver", "daessc", "RelTol", "1e-10", "AbsTol", "1e-10", ...
    "StopTime", sprintf("%.17g", r.stop_s), "SimscapeLogType", "all", "SimscapeLogName", "simlog", ...
    "ReturnWorkspaceOutputs", "on");
out = sim(model);
log = out.get("simlog");
r.temp_c = zeros(ns, np);
heat_out = 0;
for k = 1:ns
    for j = 1:np
        cell_log = log.Cells.child(sprintf("C_%d_%d", k, j));
        t = cell_log.T.series.values("K") - 273.15;
        r.temp_c(k, j) = t(end);
        q = log.Cells.child(sprintf("A_%d_%d", k, j)).Q.series.values("W");
        heat_out = heat_out + q(end);
        if plate
            heat_out = heat_out + (t(end) - 25) / r_plate;
        end
    end
end
r.heat_out_w = heat_out;
r.heat_in_w = ns * np * 1.0;
end


function [g, n] = conductance(net, r_paths, r_plate)
% The conductance matrix of the network: cell (k, j) is row (k - 1) * np + j.
n = net.ns * net.np;
g = diag(1 ./ reshape(net.r_ambient.', [], 1));
for m = 1:size(net.paths, 1)
    a = (net.paths(m, 1) - 1) * net.np + net.paths(m, 2);
    b = (net.paths(m, 3) - 1) * net.np + net.paths(m, 4);
    y = 1 / r_paths(m);
    g([a b], [a b]) = g([a b], [a b]) + [y -y; -y y];
end
if ~isempty(r_plate)
    g = g + eye(n) / r_plate;
end
end


function name = bench_component(directory, net, plate)
% A Simscape component with the cells of the network: nodes G1..G<ns> (np thermal nodes each), Plate (a temperature
% source at 25 degC) and Ref (for the solver configuration); every cell a thermal mass with 1 W of heat and its
% resistance to the ambient at 25 degC. The numbers are written into the file: it is a test bench.
ns = net.ns;
np = net.np;
comp = sprintf("Bench_%ds%dp_%s_%s", ns, np, extractBefore(string(sha_text(mat2str(net.r_ambient, 17))), 9), ...
    string(plate));
groups = "G" + string(1:ns);
lines = [
    "component " + comp
    "% Test bench of test_heat_paths"
    "    nodes"
    "        " + groups.' + " = repmat(foundation.thermal.thermal, 1, " + np + "); % " + groups.'
    ];
if plate
    lines(end + 1) = "        Plate = foundation.thermal.thermal; % Plate";
end
lines = [lines
    "        Ref = foundation.thermal.thermal; % Ref"
    "    end"
    "    annotations"
    "        [" + join(groups, ", ") + "] : Side = top;"
    "        [" + string(ifelse(plate, "Plate, ", "")) + "Ref] : Side = bottom;"
    "    end"
    "    components(ExternalAccess=observe)"
    "        Zero = foundation.thermal.elements.reference;"
    "        Air = foundation.thermal.sources.temperature(temperature = {298.15, 'K'});"
    ];
if plate
    lines(end + 1) = "        PlateSource = foundation.thermal.sources.temperature(temperature = {298.15, 'K'});";
end
for k = 1:ns
    for j = 1:np
        lines = [lines
            sprintf("        C_%d_%d = foundation.thermal.elements.mass(mass = {%.17g, 'kg'}, sp_heat = {1, 'J/(kg*K)'}, T = {value = {298.15, 'K'}, priority = priority.high});", k, j, net.c)
            sprintf("        H_%d_%d = foundation.thermal.sources.heat_flow(heat_flow = {1, 'W'});", k, j)
            sprintf("        A_%d_%d = foundation.thermal.elements.resistance(resistance = {%.17g, 'K/W'});", k, j, net.r_ambient(k, j))]; %#ok<AGROW>
    end
end
lines = [lines
    "    end"
    "    connections"
    "        connect(Ref, Air.A);"
    ];
if plate
    lines(end + 1) = "        connect(Plate, PlateSource.A);";
end
for k = 1:ns
    for j = 1:np
        lines = [lines
            sprintf("        connect(H_%d_%d.A, Zero.H);", k, j)
            sprintf("        connect(H_%d_%d.B, C_%d_%d.M, A_%d_%d.A, G%d(%d));", k, j, k, j, k, j, k, j)
            sprintf("        connect(A_%d_%d.B, Air.A);", k, j)]; %#ok<AGROW>
    end
end
lines = [lines; "    end"; "end"];
folder = fullfile(directory, "+bms_heat_bench");
if ~isfolder(folder)
    mkdir(folder);
end
write_text(fullfile(folder, comp + ".ssc"), join(lines, newline) + newline);
rehash;
addpath(char(directory));
name = "bms_heat_bench." + comp;
end


function h = sha_text(text)
md = java.security.MessageDigest.getInstance("SHA-256");
md.update(unicode2native(char(text), "UTF-8"));
h = lower(reshape(dec2hex(typecast(md.digest(), "uint8"))', 1, []));
end


function out = ifelse(condition, a, b)
if condition
    out = a;
else
    out = b;
end
end


function write_text(file, text)
fid = fopen(file, "w", "n", "UTF-8");
fwrite(fid, unicode2native(char(text), "UTF-8"));
fclose(fid);
end
