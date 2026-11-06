function h = build_harness(ns, np, dut, opts)
%BUILD_HARNESS Build (or reuse) the static Ns x Np closed-loop SIL harness model.
%   h = bms_engine.build_harness(3, 4, dut)
%
%   dut: struct with sources (string array, absolute .c paths), include_dirs (string
%        array, absolute), entry ("bms_dut_step_v2").
%
%   The model is STATIC: every run-specific value is a workspace variable, set through
%   Simulink.SimulationInput.setVariable by run_job (no set_param at run time), which
%   keeps a later MATLAB Compiler packaging cheap. Variables the model references:
%     cell_capacity_ah, cell_soc_bp, cell_temp_bp_k, cell_ocv_v, cell_r0_ohm, cell_r1_ohm,
%     cell_tau1_s, cell_r2_ohm, cell_tau2_s, cell_hyst_max_v, cell_hyst_inst_v,
%     cell_hyst_rate, cell_v_range, sim_temperature_k,
%     pack_soc_<k>, pack_hyst_<k>, pack_dev_cap_<k>, pack_dev_r0_<k>, pack_dev_ocv_<k>,
%     pack_dev_rc_<k>, pack_dev_tau_<k>
%     (k = 1..ns, np x 1 vectors), temp_ts (timeseries, degC), dut_thresholds (1x12 single),
%     dut_delays (1x12 uint32), i_request_ts (timeseries, +charge), use_plant (0/1),
%     syn_<s>_ts (timeseries), inj_<s>_type/_t0/_t1/_value/_step, inj_<s>_noise_ts
%     for s in {vmax, vmin, i, temp}, stop_time_s, ts_s.
%   cell_ocv_v, cell_r0_ohm, cell_r1_ohm, cell_tau1_s, cell_r2_ohm, cell_tau2_s,
%   cell_hyst_max_v, cell_hyst_inst_v, cell_hyst_rate are N x M tables over cell_soc_bp
%   (N) and cell_temp_bp_k (M); the same SOC/temperature breakpoints serve the OCV, the
%   hysteresis and the resistance/time-constant tables. Every cell has two RC pairs and
%   the one-state hysteresis model (library bms_pack_<np>p_rc2h); parts a stage does not
%   use get electrically negligible values (R = 1e-7 Ohm, tau = 1 s; hysteresis voltages
%   0 V, rate 1; see m50t_cell_params). pack_dev_rc_<k> (percent) drives
%   R1ThermalCellPercentDeviation and R2ThermalCellPercentDeviation, pack_dev_tau_<k>
%   drives Tau1/Tau2ThermalCellPercentDeviation; pack_hyst_<k> is the per-cell initial
%   hysteresis state (hysteresisState, in [-1, 1]). The hysteresis percent deviations are
%   not wired (library default zeros).
%
%   Zero-crossing detection is disabled for the whole model (ZeroCrossControl DisableAll):
%   the hysteresis equations contain sign(i_cell) and abs(i_cell), whose zero crossings
%   chatter while the cells of a parallel group rest at (numerically) zero current, and the
%   default detection then stops the simulation (verified on R2026a, 2P assembly). With
%   detection off the plant matches bms_engine.ident.ecm_simulate within 0.001 mV; the
%   Simulink blocks of the harness are all discrete (tick rate), so no other block relies
%   on zero-crossing location. A nonzero instantaneous hysteresis voltage cannot be
%   simulated with np > 1 (no consistent cell-current split exists at rest: transient
%   initialisation fails); run_job rejects it.
%
%   Signal path per DUT input: plant measurement (or synthetic) -> ZOH(ts_s) ->
%   fault injector (tick rate) -> logged (exactly what the DUT saw) -> single -> C Caller.
%   FET model: i_cmd = max(req,0)*charge_enable_d + min(req,0)*discharge_enable_d with a
%   one-tick actuator delay (REQ-ACT-DELAY-01).

arguments
    ns (1, 1) double {mustBeInteger, mustBePositive}
    np (1, 1) double {mustBeInteger, mustBePositive}
    dut struct
    opts.Directory string = fullfile(bms_engine.repo_root(), "engine", "harness")
    opts.Rebuild (1, 1) logical = false
end

model = sprintf("bms_harness_%ds%dp", ns, np);
file = fullfile(opts.Directory, model + ".slx");
side = fullfile(opts.Directory, model + ".json");
if ~isfolder(opts.Directory)
    mkdir(opts.Directory);
end
lib = bms_engine.build_pack_library(np, bms_engine.m50t_cell_params("S0"));

sig = struct("ns", ns, "np", np, "entry", string(dut.entry), ...
    "sources", string(dut.sources(:)'), "include_dirs", string(dut.include_dirs(:)'), ...
    "source_sha256", bms_engine.sha256_files(dut.sources), "builder_version", "0.3.0", ...
    "pack_library", lib.name);
if isfile(file) && isfile(side) && ~opts.Rebuild
    old = jsondecode(fileread(side));
    if isequal(jsonencode(old), jsonencode(sig))
        if ~bdIsLoaded(model)
            load_system(lib.name + "_lib");
            load_system(file);
        end
        h = struct("model", model, "file", file, "ns", ns, "np", np, "lib", lib, "built", false);
        return
    end
end

t0 = tic;
if bdIsLoaded(model)
    close_system(model, 0);
end
if isfile(file)
    delete(file);
end
load_system(lib.name + "_lib");
load_system("fl_lib");
load_system("nesl_utility");
new_system(model);
save_system(model, file);
cleanup = onCleanup(@() close_if_dirty(model));
assign_defaults(model, ns, np);

% ---- solver and custom code (absolute paths: no dependence on the model folder)
set_param(model, "SolverType", "Variable-step", "Solver", "ode23t", "MaxStep", "0.05", ...
    "StopTime", "stop_time_s", "SignalLogging", "off");
% sign()/abs() of the cell currents in the hysteresis model chatter at rest (see header)
set_param(model, "ZeroCrossControl", "DisableAll");
set_param(model, "SimAnalyzeCustomCode", "on");   % lets Simulink Coverage instrument the DUT source (spike S8)
set_param(model, "SimCustomHeaderCode", "#include ""bms_dut_v2.h""", ...
    "SimUserSources", strjoin("""" + string(dut.sources(:)') + """", " "), ...
    "SimUserIncludeDirs", strjoin("""" + string(dut.include_dirs(:)') + """", " "));

% ---- plant: ns parallel assemblies in series, a voltage sensor per group
y0 = 100;
groups = strings(1, ns);
for k = 1:ns
    g = sprintf("%s/Group %d", model, k);
    groups(k) = g;
    add_block(lib.block, g, "Position", [150, y0 + 120 * (k - 1), 265, y0 + 120 * (k - 1) + 70]);
    set_param(g, ...
        "BatteryCapacityCell", "cell_capacity_ah", ...
        "SOCBreakpointsCell", "cell_soc_bp", ...
        "TemperatureBreakpointsCell", "cell_temp_bp_k", ...
        "OpenCircuitVoltageThermalCell", "cell_ocv_v", ...
        "ResistanceSOCBreakpointsCell", "cell_soc_bp", ...
        "ResistanceTemperatureBreakpointsCell", "cell_temp_bp_k", ...
        "R0ThermalCell", "cell_r0_ohm", ...
        "R1ThermalCell", "cell_r1_ohm", ...
        "Tau1ThermalCell", "cell_tau1_s", ...
        "R2ThermalCell", "cell_r2_ohm", ...
        "Tau2ThermalCell", "cell_tau2_s", ...
        "MaximumHysteresisVoltageThermalCell", "cell_hyst_max_v", ...
        "InstantaneousHysteresisVoltageThermalCell", "cell_hyst_inst_v", ...
        "HysteresisRateThermalCell", "cell_hyst_rate", ...
        "VoltageRangeCell", "cell_v_range", ...
        "SimulationTemperatureCell", "sim_temperature_k", ...
        "BatteryCapacityCellPercentDeviation", sprintf("pack_dev_cap_%d", k), ...
        "R0ThermalCellPercentDeviation", sprintf("pack_dev_r0_%d", k), ...
        "OpenCircuitVoltageThermalCellPercentDeviation", sprintf("pack_dev_ocv_%d", k), ...
        "R1ThermalCellPercentDeviation", sprintf("pack_dev_rc_%d", k), ...
        "R2ThermalCellPercentDeviation", sprintf("pack_dev_rc_%d", k), ...
        "Tau1ThermalCellPercentDeviation", sprintf("pack_dev_tau_%d", k), ...
        "Tau2ThermalCellPercentDeviation", sprintf("pack_dev_tau_%d", k), ...
        "socCell_specify", "on", "socCell", sprintf("pack_soc_%d", k), ...
        "hysteresisState_specify", "on", "hysteresisState", sprintf("pack_hyst_%d", k));
    vs = add_named_block("fl_lib", "Voltage Sensor", sprintf("%s/V sensor %d", model, k), ...
        [330, y0 + 120 * (k - 1), 400, y0 + 120 * (k - 1) + 50]);
    conv = add_named_block("nesl_utility", "PS-Simulink Converter", sprintf("%s/V group %d", model, k), ...
        [440, y0 + 120 * (k - 1), 510, y0 + 120 * (k - 1) + 40]);
    set_param(conv, "Unit", "V");
    simscape.addConnection(g, "p", vs, "p");
    simscape.addConnection(g, "n", vs, "n");
    simscape.addConnection(vs, "V", conv, "input");
    if k > 1
        simscape.addConnection(groups(k - 1), "n", g, "p");
    end
end
ybot = y0 + 120 * ns + 40;
cs = add_named_block("fl_lib", "Current Sensor", model + "/I sensor", [330, ybot, 400, ybot + 50]);
src = add_named_block("fl_lib", "Controlled Current Source", model + "/I source", [480, ybot, 560, ybot + 60]);
ref = add_named_block("fl_lib", "Electrical Reference", model + "/Reference", [150, ybot + 90, 200, ybot + 125]);
slv = add_named_block("nesl_utility", "Solver Configuration", model + "/Solver", [250, ybot + 90, 310, ybot + 135]);
iconv = add_named_block("nesl_utility", "PS-Simulink Converter", model + "/I pack", [440, ybot + 80, 510, ybot + 120]);
cconv = add_named_block("nesl_utility", "Simulink-PS Converter", model + "/I cmd PS", [620, ybot + 100, 700, ybot + 140]);
set_param(iconv, "Unit", "A");
set_param(cconv, "Unit", "A");
simscape.addConnection(groups(1), "p", cs, "n");
simscape.addConnection(groups(ns), "n", src, "head");
simscape.addConnection(groups(ns), "n", ref, "V");
simscape.addConnection(groups(ns), "n", slv, "port");
simscape.addConnection(src, "tail", cs, "p");
simscape.addConnection(cs, "I", iconv, "input");
simscape.addConnection(cconv, "output", src, "iT");

% group voltage vector -> max / min
add_block("simulink/Signal Routing/Mux", model + "/V groups", "Inputs", num2str(ns), ...
    "Position", [560, y0, 565, y0 + 120 * (ns - 1) + 40]);
for k = 1:ns
    add_line(model, sprintf("V group %d/1", k), sprintf("V groups/%d", k), "autorouting", "on");
end
add_block("simulink/Math Operations/MinMax", model + "/Vmax", "Function", "max", "Inputs", "1", "ZeroCross", "off", ...
    "Position", [620, y0, 670, y0 + 30]);
add_block("simulink/Math Operations/MinMax", model + "/Vmin", "Function", "min", "Inputs", "1", "ZeroCross", "off", ...
    "Position", [620, y0 + 60, 670, y0 + 90]);
add_line(model, "V groups/1", "Vmax/1", "autorouting", "on");
add_line(model, "V groups/1", "Vmin/1", "autorouting", "on");
add_block("simulink/Sources/From Workspace", model + "/Temperature", "VariableName", "temp_ts", ...
    "Interpolate", "off", "SampleTime", "ts_s", "OutputAfterFinalValue", "Holding final value", ...
    "Position", [620, y0 + 120, 690, y0 + 150]);
log_signal(model, "V groups/1", "log_v_group", [620, y0 + 200, 700, y0 + 230]);
log_signal(model, "I pack/1", "log_i_pack", [620, y0 + 250, 700, y0 + 280]);

% ---- DUT input conditioning: switch(plant|synthetic) -> ZOH -> injector -> log -> single
add_block("simulink/Sources/Constant", model + "/use_plant", "Value", "use_plant", "Position", [760, 40, 810, 60]);
add_block("simulink/Sources/Digital Clock", model + "/Clock", "SampleTime", "ts_s", "Position", [760, 80, 790, 100]);
names = ["vmax", "vmin", "i", "temp"];
raw = ["Vmax/1", "Vmin/1", "I pack/1", "Temperature/1"];
inj_code = bms_engine.injector_code();
for s = 1:4
    n = names(s);
    yy = 140 + 170 * (s - 1);
    add_block("simulink/Sources/From Workspace", sprintf("%s/syn_%s", model, n), ...
        "VariableName", sprintf("syn_%s_ts", n), "Interpolate", "off", "SampleTime", "ts_s", ...
        "OutputAfterFinalValue", "Holding final value", "Position", [760, yy, 830, yy + 20]);
    add_block("simulink/Signal Routing/Switch", sprintf("%s/sel_%s", model, n), ...
        "Criteria", "u2 > Threshold", "Threshold", "0.5", "Position", [880, yy - 10, 920, yy + 40]);
    add_line(model, raw(s), sprintf("sel_%s/1", n), "autorouting", "on");
    add_line(model, "use_plant/1", sprintf("sel_%s/2", n), "autorouting", "on");
    add_line(model, sprintf("syn_%s/1", n), sprintf("sel_%s/3", n), "autorouting", "on");
    add_block("simulink/Discrete/Zero-Order Hold", sprintf("%s/zoh_%s", model, n), ...
        "SampleTime", "ts_s", "Position", [960, yy, 1000, yy + 30]);
    add_line(model, sprintf("sel_%s/1", n), sprintf("zoh_%s/1", n), "autorouting", "on");
    % injector parameters (workspace variables) and precomputed noise
    pnames = ["type", "t0", "t1", "value", "step"];
    for p = 1:numel(pnames)
        add_block("simulink/Sources/Constant", sprintf("%s/inj_%s_%s", model, n, pnames(p)), ...
            "Value", sprintf("inj_%s_%s", n, pnames(p)), "Position", [960, yy + 40 + 22 * p, 1000, yy + 55 + 22 * p]);
    end
    add_block("simulink/Sources/From Workspace", sprintf("%s/inj_%s_noise", model, n), ...
        "VariableName", sprintf("inj_%s_noise_ts", n), "Interpolate", "off", "SampleTime", "ts_s", ...
        "OutputAfterFinalValue", "Holding final value", "Position", [960, yy + 180, 1000, yy + 200]);
    inj = sprintf("%s/inject_%s", model, n);
    add_block("simulink/User-Defined Functions/MATLAB Function", inj, "Position", [1060, yy, 1160, yy + 200]);
    rt = sfroot;
    chart = rt.find("-isa", "Stateflow.EMChart", "Path", inj);
    chart.Script = inj_code;
    chart.SampleTime = "ts_s";
    add_line(model, sprintf("zoh_%s/1", n), sprintf("inject_%s/1", n), "autorouting", "on");
    add_line(model, "Clock/1", sprintf("inject_%s/2", n), "autorouting", "on");
    for p = 1:numel(pnames)
        add_line(model, sprintf("inj_%s_%s/1", n, pnames(p)), sprintf("inject_%s/%d", n, 2 + p), "autorouting", "on");
    end
    add_line(model, sprintf("inj_%s_noise/1", n), sprintf("inject_%s/8", n), "autorouting", "on");
    log_signal(model, sprintf("inject_%s/1", n), sprintf("log_%s", n), [1200, yy + 60, 1290, yy + 90]);
    add_block("simulink/Signal Attributes/Data Type Conversion", sprintf("%s/single_%s", model, n), ...
        "OutDataTypeStr", "single", "Position", [1200, yy, 1290, yy + 30]);
    add_line(model, sprintf("inject_%s/1", n), sprintf("single_%s/1", n), "autorouting", "on");
end

% ---- DUT: C Caller to the v2 entry
caller = model + "/DUT";
add_block("simulink/User-Defined Functions/C Caller", caller, "Position", [1400, 140, 1650, 520]);
set_param(caller, "FunctionName", char(dut.entry), "SampleTime", "ts_s");
ps = get_param(caller, "FunctionPortSpecification");
ps.InputArguments(5).Size = "12";
ps.InputArguments(6).Size = "12";
ps.InputArguments(7).Size = "6";
ps.InputArguments(8).Size = "6";
out_sizes = ["6", "6", "1", "1", "1"];
for k = 9:13
    ps.InputArguments(k).Scope = "Output";
    ps.InputArguments(k).Size = out_sizes(k - 8);
end
set_param(model, "SimulationCommand", "update");
ports = get_param(caller, "Ports");
assert(ports(1) == 8 && ports(2) == 6, "unexpected C Caller port layout for %s: [%d %d]", dut.entry, ports(1), ports(2));
for s = 1:4
    add_line(model, sprintf("single_%s/1", names(s)), sprintf("DUT/%d", s), "autorouting", "on");
end
add_block("simulink/Sources/Constant", model + "/Thresholds", "Value", "dut_thresholds", "Position", [1200, 760, 1290, 790]);
add_block("simulink/Sources/Constant", model + "/Delays", "Value", "dut_delays", "Position", [1200, 810, 1290, 840]);
add_block("simulink/Discrete/Unit Delay", model + "/Count states", "InitialCondition", "uint32(zeros(1,6))", ...
    "SampleTime", "ts_s", "Position", [1720, 200, 1790, 230]);
add_block("simulink/Discrete/Unit Delay", model + "/Trip states", "InitialCondition", "int32(zeros(1,6))", ...
    "SampleTime", "ts_s", "Position", [1720, 260, 1790, 290]);
add_line(model, "Thresholds/1", "DUT/5", "autorouting", "on");
add_line(model, "Delays/1", "DUT/6", "autorouting", "on");
add_line(model, "Count states/1", "DUT/7", "autorouting", "on");
add_line(model, "Trip states/1", "DUT/8", "autorouting", "on");
add_line(model, "DUT/2", "Count states/1", "autorouting", "on");
add_line(model, "DUT/3", "Trip states/1", "autorouting", "on");
log_signal(model, "DUT/1", "log_status", [1720, 320, 1810, 350]);
log_signal(model, "DUT/2", "log_count", [1720, 370, 1810, 400]);
log_signal(model, "DUT/3", "log_tripped", [1720, 420, 1810, 450]);
log_signal(model, "DUT/4", "log_ce", [1720, 470, 1810, 500]);
log_signal(model, "DUT/5", "log_de", [1720, 520, 1810, 550]);
log_signal(model, "DUT/6", "log_mask", [1720, 570, 1810, 600]);

% ---- bidirectional FET model with a one-tick actuator delay
add_block("simulink/Discrete/Unit Delay", model + "/CE delay", "InitialCondition", "int32(1)", "SampleTime", "ts_s", ...
    "Position", [1720, 640, 1790, 670]);
add_block("simulink/Discrete/Unit Delay", model + "/DE delay", "InitialCondition", "int32(1)", "SampleTime", "ts_s", ...
    "Position", [1720, 700, 1790, 730]);
add_block("simulink/Signal Attributes/Data Type Conversion", model + "/CE dbl", "OutDataTypeStr", "double", "Position", [1830, 640, 1900, 670]);
add_block("simulink/Signal Attributes/Data Type Conversion", model + "/DE dbl", "OutDataTypeStr", "double", "Position", [1830, 700, 1900, 730]);
add_line(model, "DUT/4", "CE delay/1", "autorouting", "on");
add_line(model, "DUT/5", "DE delay/1", "autorouting", "on");
add_line(model, "CE delay/1", "CE dbl/1", "autorouting", "on");
add_line(model, "DE delay/1", "DE dbl/1", "autorouting", "on");
add_block("simulink/Sources/From Workspace", model + "/I request", "VariableName", "i_request_ts", ...
    "Interpolate", "off", "SampleTime", "ts_s", "OutputAfterFinalValue", "Holding final value", "Position", [1720, 780, 1790, 800]);
add_block("simulink/Sources/Constant", model + "/Zero", "Value", "0", "Position", [1720, 830, 1760, 850]);
add_block("simulink/Math Operations/MinMax", model + "/Charge part", "Function", "max", "Inputs", "2", "ZeroCross", "off", "Position", [1830, 770, 1880, 800]);
add_block("simulink/Math Operations/MinMax", model + "/Discharge part", "Function", "min", "Inputs", "2", "ZeroCross", "off", "Position", [1830, 830, 1880, 860]);
add_line(model, "I request/1", "Charge part/1", "autorouting", "on");
add_line(model, "Zero/1", "Charge part/2", "autorouting", "on");
add_line(model, "I request/1", "Discharge part/1", "autorouting", "on");
add_line(model, "Zero/1", "Discharge part/2", "autorouting", "on");
add_block("simulink/Math Operations/Product", model + "/Allowed charge", "Position", [1940, 760, 1990, 800]);
add_block("simulink/Math Operations/Product", model + "/Allowed discharge", "Position", [1940, 820, 1990, 860]);
add_line(model, "Charge part/1", "Allowed charge/1", "autorouting", "on");
add_line(model, "CE dbl/1", "Allowed charge/2", "autorouting", "on");
add_line(model, "Discharge part/1", "Allowed discharge/1", "autorouting", "on");
add_line(model, "DE dbl/1", "Allowed discharge/2", "autorouting", "on");
add_block("simulink/Math Operations/Sum", model + "/I cmd", "Inputs", "++", "Position", [2040, 790, 2070, 820]);
add_line(model, "Allowed charge/1", "I cmd/1", "autorouting", "on");
add_line(model, "Allowed discharge/1", "I cmd/2", "autorouting", "on");
log_signal(model, "I cmd/1", "log_i_cmd", [2120, 850, 2200, 880]);
% the Controlled Current Source is wired so that a positive command discharges the pack
add_block("simulink/Math Operations/Gain", model + "/Pack to source sign", "Gain", "-1", "Position", [2120, 790, 2160, 820]);
add_line(model, "I cmd/1", "Pack to source sign/1", "autorouting", "on");
add_line(model, "Pack to source sign/1", "I cmd PS/1", "autorouting", "on");

set_param(model, "SimulationCommand", "update");
save_system(model, file);
fid = fopen(side, "w", "n", "UTF-8");
fwrite(fid, jsonencode(sig, "PrettyPrint", true), "char");
fclose(fid);
fprintf("[bms_engine] built harness %s (%dS%dP, %s) in %.1f s -> %s\n", model, ns, np, dut.entry, toc(t0), file);
h = struct("model", model, "file", file, "ns", ns, "np", np, "lib", lib, "built", true);
end


function assign_defaults(model, ns, np)
% Self-contained defaults in the MODEL workspace so the model updates and runs on its
% own; run_job overrides them per job with setVariable(..., "Workspace", model).
mws = get_param(model, "ModelWorkspace");
cell = bms_engine.m50t_cell_params("S0");
assignin(mws, "cell_capacity_ah", cell.capacity_ah);
assignin(mws, "cell_soc_bp", cell.soc_bp(:)');
assignin(mws, "cell_temp_bp_k", cell.temp_bp_k(:)');
assignin(mws, "cell_ocv_v", reshape(cell.ocv_v, numel(cell.soc_bp), numel(cell.temp_bp_k)));
assignin(mws, "cell_r0_ohm", reshape(cell.r0_ohm, numel(cell.soc_bp), numel(cell.temp_bp_k)));
assignin(mws, "cell_r1_ohm", cell.r1_table_ohm);
assignin(mws, "cell_tau1_s", cell.tau1_table_s);
assignin(mws, "cell_r2_ohm", cell.r2_table_ohm);
assignin(mws, "cell_tau2_s", cell.tau2_table_s);
assignin(mws, "cell_hyst_max_v", cell.hyst_max_table_v);
assignin(mws, "cell_hyst_inst_v", cell.hyst_inst_table_v);
assignin(mws, "cell_hyst_rate", cell.hyst_rate_table);
assignin(mws, "cell_v_range", cell.v_range_v(:)');
assignin(mws, "sim_temperature_k", 298.15);
assignin(mws, "temp_ts", timeseries(25 * ones(101, 1), (0:0.1:10)'));
for k = 1:ns
    assignin(mws, sprintf("pack_soc_%d", k), 0.5 * ones(np, 1));
    assignin(mws, sprintf("pack_hyst_%d", k), cell.hyst_initial_state * ones(np, 1));
    assignin(mws, sprintf("pack_dev_cap_%d", k), zeros(np, 1));
    assignin(mws, sprintf("pack_dev_r0_%d", k), zeros(np, 1));
    assignin(mws, sprintf("pack_dev_ocv_%d", k), zeros(np, 1));
    assignin(mws, sprintf("pack_dev_rc_%d", k), zeros(np, 1));
    assignin(mws, sprintf("pack_dev_tau_%d", k), zeros(np, 1));
end
% placeholder DUT configuration (a valid illustrative set; every job overrides it)
assignin(mws, "dut_thresholds", single([4.2 4.1 2.5 2.7 12.22 1 -26.19 -1 55 50 -20 -15]));
assignin(mws, "dut_delays", uint32([50 20 50 20 20 10 20 10 50 50 50 50]));
assignin(mws, "ts_s", 0.1);
assignin(mws, "stop_time_s", 10);
assignin(mws, "use_plant", 1);
tgrid = (0:0.1:10)';
assignin(mws, "i_request_ts", timeseries(zeros(size(tgrid)), tgrid));
for n = ["vmax", "vmin", "i", "temp"]
    assignin(mws, sprintf("syn_%s_ts", n), timeseries(zeros(size(tgrid)), tgrid));
    assignin(mws, sprintf("inj_%s_type", n), 0);
    assignin(mws, sprintf("inj_%s_t0", n), 0);
    assignin(mws, sprintf("inj_%s_t1", n), 0);
    assignin(mws, sprintf("inj_%s_value", n), 0);
    assignin(mws, sprintf("inj_%s_step", n), 1);
    assignin(mws, sprintf("inj_%s_noise_ts", n), timeseries(zeros(size(tgrid)), tgrid));
end
end


function close_if_dirty(model)
if bdIsLoaded(model) && strcmp(get_param(model, "Dirty"), "on")
    close_system(model, 0);
end
end


function block = add_named_block(lib, name, target, pos)
matches = find_system(lib, "LookUnderMasks", "all", "FollowLinks", "on", "Name", name);
assert(numel(matches) == 1, "expected exactly one library block named %s in %s", name, lib);
block = target;
add_block(matches{1}, block, "Position", pos);
end


function log_signal(model, source, variable, pos)
sink = sprintf("%s/Log %s", model, variable);
add_block("simulink/Sinks/To Workspace", sink, "VariableName", variable, "SaveFormat", "Timeseries", "Position", pos);
add_line(model, source, sprintf("Log %s/1", variable), "autorouting", "on");
end
