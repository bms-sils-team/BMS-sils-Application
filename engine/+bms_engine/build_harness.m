function h = build_harness(ns, np, dut, opts)
%BUILD_HARNESS Build (or reuse) the static Ns x Np closed-loop SIL harness model of one DUT.
%   h = bms_engine.build_harness(3, 4, dut)
%   h = bms_engine.build_harness(3, 4, dut, KeyOnly = true)   % names and DUT key only
%
%   dut: struct with sources (string array, absolute .c paths), include_dirs (string
%        array, absolute), entry ("bms_dut_step_v2").
%        Optional: reset_entry ("bms_dut_reset_v2") and telemetry_entry ("bms_dut_telemetry_v2"),
%        the optional entries of the DUT interface that the sources define
%        (dut/interface/bms_dut_v2_reset.h, bms_dut_v2_telemetry.h). With reset_entry the model
%        calls it when a simulation starts, so every run starts from the DUT's start state. With
%        telemetry_entry a second C Caller ("DUT telemetry") asks the DUT after every step for
%        what it has; its 8 values per tick are logged as log_telemetry. Both names are part of
%        the DUT key. A DUT without them gets the key and the model it had before.
%        Optional as well: command_entry ("bms_dut_command_v2") and report_entry
%        ("bms_dut_report_v2") (bms_dut_v2_command.h, bms_dut_v2_report.h). With command_entry a
%        C Caller ("DUT command") hands the DUT the 16 command values of the tick (workspace
%        variable dut_commands_ts, logged as log_commands) before the step: the first DUT input passes
%        through that block, so Simulink runs it before the step block. With report_entry a C
%        Caller ("DUT report") asks the DUT after every step for the 16 values it sends out
%        (log_report). These names are part of the DUT key too, and only for a DUT that has them.
%
%   Thermal = t (optional; struct() or no field "model": the pack of the lines above, whose cells have one fixed
%   temperature) builds the pack with heat paths: t.model "lumped" and t.paths, an N x 3 list of rows [k a b] = a heat
%   path between cell a of group k and cell b of group k + 1 (empty: none). Every cell then has a thermal mass, a
%   resistance to the ambient and resistances to its neighbours in the row of its group (library
%   bms_thermal_pack_<np>p_rc2h, bms_engine.build_pack_library Thermal = true); the paths between groups are
%   Simscape Component blocks "Heat <k>-<k+1>" (bms_engine.build_intergroup_heat); the ambient is the block
%   "Ambient", a controlled temperature source that follows the timeseries ambient_ts (K; 2026-11-20, a constant
%   before); the cell temperatures are read by one Probe block per group and logged as log_t_cells (K, group by
%   group); and the temperature the DUT gets is chosen by the variable temp_source (block "T source"): 1 the
%   temperature profile of the job (temp_ts), 2 the hottest cell, 3 the coldest cell, 4 the temperature sensors
%   (block "T sensed", 2026-11-20): of the cells that temp_sense_mask marks in log_t_cells, the hottest while it is at
%   or above temp_split_k, else the coldest; in degC. It then passes the
%   same hold and injector as before. Such a model has blocks of its own, so the <key> of its name joins the DUT key
%   with the paths, and its build signature names them; a model without heat paths has the name, the signature and
%   the blocks it had before. With np = 1 the paths are left out: the generated group of one cell has no port for
%   them, so each cell of such a pack exchanges heat with the ambient only. Variables of a model with heat paths,
%   next to the ones below (sim_temperature_k is not referenced then): cell_thermal_mass (J/K), cell_r_intercell
%   and cell_r_intergroup (K/W), ambient_ts (timeseries, K), temp_source, temp_sense_mask (1 x ns*np, 1 for a cell
%   with a sensor), temp_split_k (K), pack_r_amb_<k> (1 x np, K/W) and pack_temp0_<k> (np x 1, K).
%
%   Thermal = t with t.model "network" (addition of 2026-11-20) builds the same pack with the heat paths of a thermal
%   network file of the pack repository's layout editor instead: t.pairs, an M x 4 list of rows [k1 j1 k2 j2] in the
%   order of the file's paths (any two cells, in one group or in any two groups), and t.plate (true: every cell also
%   has a resistance to a base plate, which is held at the ambient temperature). One Simscape Component block
%   "Heat paths" (bms_engine.build_heat_paths) joins the ports InterCellH of all groups, and its node Plate the
%   block "Ambient"; its resistances are the variables pack_r_paths (1 x M, K/W, in the order of the pairs) and
%   pack_r_plate (K/W). The resistance the library places between neighbours of a group (cell_r_intercell) stays
%   in the blocks of the groups; its default is 1e9 K/W here and run_job sets that number, so that every path between
%   cells is one of the file. The pairs and the plate flag are part of the name key and of the build signature; the
%   resistances are not. With np = 1 the pairs and the plate are left out, as above.
%
%   Harness cache (opts.Directory, default engine/harness; harness builder 0.4.2, the cache layout of 0.4.0):
%   - One model per Ns x Np AND DUT: bms_harness_<ns>s<np>p_<key>.slx with its sidecar
%     bms_harness_<ns>s<np>p_<key>.json. <key> is the first 8 hex digits of the DUT key
%     h.dut_key_sha256, the SHA-256 of the DUT identity: the entry, every source path with
%     the SHA-256 of its content, and the include folders (paths canonicalised). So a team
%     DUT never builds into, rebuilds or overwrites the harness of another DUT (the shipped
%     example's included), and two DUTs no longer rebuild each other's cache. Headers are not
%     part of the key (Simulink rebuilds the custom code when a header changes); the SHA-256
%     of every .h directly in the include folders is returned in h.headers for the run record.
%   - The sidecar is the commit marker of a cache entry: a model is reused only when its
%     sidecar exists and records the same build signature (h.cache.signature_sha256). A
%     (re)build first deletes the sidecar, builds the model in a private temporary folder,
%     and only after the whole build has succeeded moves the model file into place and then
%     writes the sidecar. A failed build therefore never leaves an empty model, or a sidecar
%     that describes another DUT, in the cache (gap G4 of the capability check of 2026-11-03).
%   - At most opts.CacheLimit keyed harnesses are kept (default 8; the environment variable
%     BMS_HARNESS_CACHE_LIMIT overrides the default). After every build or reuse the least
%     recently used ones (sidecar time, refreshed on every use) are removed first, and a model
%     file without its sidecar, or a sidecar without its model file, is removed; never the one
%     in use now, one loaded in this MATLAB session, one used in the last 15 minutes, or one
%     with a lock file of a running job (below).
%     The removed models are listed in h.cache.evicted. Files of the earlier naming
%     (bms_harness_<ns>s<np>p.slx, harness builder 0.3.0 and before) are never used, counted
%     or removed.
%   - Lock = true (run_job uses it) writes a lock file <model>.inuse-<pid>-<ms> next to the
%     harness before the cache bound is applied and returns its path in h.lock_file; the
%     caller deletes it when its job ends (bms_engine.run_job does this with onCleanup and
%     then touches the sidecar, so a long job also counts as a recent use). The cache bound
%     never removes a model that has a lock file younger than 6 hours, whatever MATLAB
%     session wrote it, so a job longer than the 15-minute grace keeps its harness (review of
%     2026-11-08); a lock older than 6 hours is left by a job that ended without its cleanup
%     and is deleted.
%   - h: model, file, sidecar, ns, np, dut_key, dut_key_sha256, entry, sources and
%     include_dirs (canonical), source_sha256 (combined SHA-256 of the sources in order),
%     source_files / headers (cell arrays of {path, sha256}), lib, built, status
%     ("built" | "cached" | "key_only"), file_sha256 (the model file used), build_s,
%     cache {dir, limit, signature_sha256, evicted}, lock_file ("" without Lock).
%
%   Errors (thrown; bms_engine.run_job classifies them in result.json):
%     bms_engine:buildHarness:missingSource  a DUT source file or include folder does not exist
%     bms_engine:buildHarness:badEntry       the entry name is not a C identifier
%     bms_engine:buildHarness:portLayout     the entry prototype the C Caller parsed from
%                                            bms_dut_v2.h is not the v2 one (13 arguments of
%                                            the v2 types, int return), or the block ports differ
%     Simulink:CustomCode:*                  Simulink's custom-code build (passed through)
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
%     for s in {vmax, vmin, i, temp}, stop_time_s, ts_s; and for a DUT with the command entry
%     dut_commands_ts (timeseries, 16 columns in the order of bms_engine.dut_command_slots).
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
    opts.CacheLimit (1, 1) double {mustBeInteger, mustBePositive} = default_cache_limit()
    opts.KeyOnly (1, 1) logical = false
    opts.Lock (1, 1) logical = false
    opts.Thermal struct = struct()
end

% the cache layout and the build signature; the lock files (2026-11-09) change neither. 0.4.1 (2026-11-20): the
% switch "T source" of a pack with heat paths has a fourth input, one cell (block "T cell"); every model is rebuilt once.
% 0.4.2 (2026-11-20): that input is the temperature sensors ("T sensed": the hottest marked cell at and above the split,
% else the coldest), and the ambient follows a profile (ambient_ts); every model is rebuilt once more
builder_version = "0.4.2";
id = dut_identity(dut);   % checks that every DUT file exists, hashes them, computes the DUT key
th = thermal_structure(opts.Thermal, ns, np);   % the heat paths of the pack, when the job asks for them
name_key = id.key;
if th.on
    % a pack with heat paths is a model with blocks of its own: its name key joins the DUT key and those paths
    name_key = extractBefore(sha256_text(id.key_sha256 + "|" + th.signature), 9);
end
model = sprintf("bms_harness_%ds%dp_%s", ns, np, name_key);
dirc = string(opts.Directory);
file = fullfile(dirc, model + ".slx");
side = fullfile(dirc, model + ".json");
h = struct("model", string(model), "file", string(file), "sidecar", string(side), "ns", ns, "np", np, ...
    "dut_key", id.key, "dut_key_sha256", id.key_sha256, "entry", id.entry, "sources", id.sources, ...
    "include_dirs", id.include_dirs, "source_sha256", id.source_sha256, ...
    "source_files", {id.source_files}, "headers", {id.headers}, "lib", struct(), ...
    "built", false, "status", "key_only", "file_sha256", "", "build_s", [], ...
    "cache", struct("dir", dirc, "limit", opts.CacheLimit, "signature_sha256", "", "evicted", {{}}), "lock_file", "");
if opts.KeyOnly
    return
end
if ~isfolder(dirc)
    mkdir(dirc);
end
lib = bms_engine.build_pack_library(np, bms_engine.m50t_cell_params("S0"), Thermal = th.on);
h.lib = lib;
if th.on
    th = thermal_components(th, ns, np, lib);   % the components of the heat paths between groups, on the path
end

% build signature: everything the model file depends on (the sidecar records it)
sig = struct("ns", ns, "np", np, "entry", id.entry, "sources", {cellstr(id.sources)}, ...
    "include_dirs", {cellstr(id.include_dirs)}, "source_sha256", id.source_sha256, ...
    "dut_key_sha256", id.key_sha256, "builder_version", builder_version, "pack_library", string(lib.name));
if th.on
    sig.thermal = struct("signature", th.signature, "components", {cellstr(th.components)});
end
sig_sha256 = sha256_text(jsonencode(sig));
h.cache.signature_sha256 = sig_sha256;

% ---- reuse: the sidecar exists and records this signature
if ~opts.Rebuild && isfile(file) && isfile(side)
    meta = read_json(side);
    if isstruct(meta) && isfield(meta, "signature_sha256") && string(meta.signature_sha256) == sig_sha256
        if bdIsLoaded(model) && ~same_path(get_param(model, "FileName"), file)
            close_system(model, 0);   % a model of this name from another folder
        end
        if ~bdIsLoaded(model)
            load_system(lib.name + "_lib");
            load_system(file);
        end
        if getSimulinkBlockHandle(char(model + "/DUT")) ~= -1
            touch(side);   % last use, for the cache bound
            h.status = "cached";
            h.file_sha256 = bms_engine.sha256_files(file);
            h.lock_file = take_lock(dirc, string(model), opts.Lock);
            h.cache.evicted = prune_cache(dirc, string(model), opts.CacheLimit);
            return
        end
        close_system(model, 0);   % defensive: a model without the DUT block is never run; rebuild it
    end
end

% ---- (re)build into a private folder; the cache entry changes only after success
t0 = tic;
if isfile(side)
    delete(side);   % the entry is invalid from here until the new model is in place
end
if bdIsLoaded(model)
    close_system(model, 0);
end
remove_stale_work_folders();
[~, unique_name] = fileparts(tempname);
work = fullfile(work_root(), model + "_" + string(unique_name));
mkdir(work);
tmp_file = fullfile(work, model + ".slx");
tmp_side = fullfile(work, model + ".json");
try
    build_model(model, tmp_file, ns, np, lib, id, th);
    close_system(model, 0);
    build_s = toc(t0);
    write_json(tmp_side, struct("model", string(model), "dut_key", id.key, "dut_key_sha256", id.key_sha256, ...
        "signature", sig, "signature_sha256", sig_sha256, "source_files", {id.source_files}, ...
        "built_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")), ...
        "build_s", round(build_s, 1), "matlab", string(version)));
    movefile(tmp_file, file, "f");
    movefile(tmp_side, side, "f");   % commit: the cache entry is valid from here
catch err
    if bdIsLoaded(model)
        close_system(model, 0);
    end
    remove_folder(work);
    rethrow(err);
end
remove_folder(work);
load_system(lib.name + "_lib");
load_system(file);
h.built = true;
h.status = "built";
h.build_s = build_s;
h.file_sha256 = bms_engine.sha256_files(file);
h.lock_file = take_lock(dirc, string(model), opts.Lock);
h.cache.evicted = prune_cache(dirc, string(model), opts.CacheLimit);
fprintf("[bms_engine] built harness %s (%dS%dP, %s, DUT key %s) in %.1f s -> %s\n", model, ns, np, id.entry, id.key, build_s, file);
end


function build_model(model, file, ns, np, lib, id, th)
% Builds the whole harness as `model` and saves it to `file` (a temporary location).
load_system(lib.name + "_lib");
load_system("fl_lib");
load_system("nesl_utility");
new_system(model);
save_system(model, file);
assign_defaults(model, ns, np);
if th.on
    assign_thermal_defaults(model, ns, np, th);
end

% ---- solver and custom code (absolute paths: no dependence on the model folder)
set_param(model, "SolverType", "Variable-step", "Solver", "ode23t", "MaxStep", "0.05", ...
    "StopTime", "stop_time_s", "SignalLogging", "off");
% sign()/abs() of the cell currents in the hysteresis model chatter at rest (see header)
set_param(model, "ZeroCrossControl", "DisableAll");
set_param(model, "SimAnalyzeCustomCode", "on");   % lets Simulink Coverage instrument the DUT source (spike S8)
set_param(model, "SimCustomHeaderCode", custom_header(id), ...
    "SimUserSources", strjoin("""" + id.sources + """", " "), ...
    "SimUserIncludeDirs", strjoin("""" + id.include_dirs + """", " "));
if strlength(id.reset_entry) > 0
    % the start of a simulation is a power-on of the DUT: its own variables go back to their start values
    set_param(model, "SimCustomInitializer", char(id.reset_entry + "();"));
end
has_telemetry = strlength(id.telemetry_entry) > 0;
has_command = strlength(id.command_entry) > 0;
has_report = strlength(id.report_entry) > 0;
if has_telemetry || has_command || has_report
    set_param(model, "SimCustomSourceCode", custom_source(id));
end
if has_command
    % the commands of a pack that runs on its own, until a job sets its own table
    slots = bms_engine.dut_command_slots();
    mws = get_param(model, "ModelWorkspace");
    assignin(mws, "dut_commands_ts", timeseries(repmat(slots.defaults, 101, 1), (0:0.1:10)'));
end

% ---- plant: ns parallel assemblies in series, a voltage sensor per group
y0 = 100;
groups = strings(1, ns);
for k = 1:ns
    g = sprintf("%s/Group %d", model, k);
    groups(k) = g;
    add_block(lib.block, g, "Position", [150, y0 + 120 * (k - 1), 265, y0 + 120 * (k - 1) + 70]);
    % the electrical parameters of the cells, what sets their temperature (one fixed temperature, or for a pack
    % with heat paths the thermal mass, the resistances and the start temperature of every cell), then the
    % deviations and start states: the same pairs in the same order as one call
    electrical = { ...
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
        "VoltageRangeCell", "cell_v_range"};
    if th.on
        temperature = {"BatteryThermalMassCell", "cell_thermal_mass", ...
            "AmbientResistance", sprintf("pack_r_amb_%d", k), ...
            "batteryTemperature_specify", "on", "batteryTemperature", sprintf("pack_temp0_%d", k)};
        if lib.intercell
            temperature = [temperature, {"InterCellThermalResistance", "cell_r_intercell"}];
        end
    else
        temperature = {"SimulationTemperatureCell", "sim_temperature_k"};
    end
    rest = { ...
        "BatteryCapacityCellPercentDeviation", sprintf("pack_dev_cap_%d", k), ...
        "R0ThermalCellPercentDeviation", sprintf("pack_dev_r0_%d", k), ...
        "OpenCircuitVoltageThermalCellPercentDeviation", sprintf("pack_dev_ocv_%d", k), ...
        "R1ThermalCellPercentDeviation", sprintf("pack_dev_rc_%d", k), ...
        "R2ThermalCellPercentDeviation", sprintf("pack_dev_rc_%d", k), ...
        "Tau1ThermalCellPercentDeviation", sprintf("pack_dev_tau_%d", k), ...
        "Tau2ThermalCellPercentDeviation", sprintf("pack_dev_tau_%d", k), ...
        "socCell_specify", "on", "socCell", sprintf("pack_soc_%d", k), ...
        "hysteresisState_specify", "on", "hysteresisState", sprintf("pack_hyst_%d", k)};
    set_param(g, electrical{:}, temperature{:}, rest{:});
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
temp_raw = "Temperature/1";   % the temperature the DUT gets: the profile of the job
if th.on
    temp_raw = add_heat_paths(model, groups, ns, y0, th);   % or a cell temperature of the pack
end

% ---- DUT input conditioning: switch(plant|synthetic) -> ZOH -> injector -> log -> single
add_block("simulink/Sources/Constant", model + "/use_plant", "Value", "use_plant", "Position", [760, 40, 810, 60]);
add_block("simulink/Sources/Digital Clock", model + "/Clock", "SampleTime", "ts_s", "Position", [760, 80, 790, 100]);
names = ["vmax", "vmin", "i", "temp"];
raw = ["Vmax/1", "Vmin/1", "I pack/1", temp_raw];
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
set_param(caller, "FunctionName", char(id.entry), "SampleTime", "ts_s");
ps = get_param(caller, "FunctionPortSpecification");
check_prototype(ps, id.entry);   % before the port spec is indexed: a wrong prototype is an interface error
ps.InputArguments(5).Size = "12";
ps.InputArguments(6).Size = "12";
ps.InputArguments(7).Size = "6";
ps.InputArguments(8).Size = "6";
out_sizes = ["6", "6", "1", "1", "1"];
for k = 9:13
    ps.InputArguments(k).Scope = "Output";
    ps.InputArguments(k).Size = out_sizes(k - 8);
end
if has_telemetry
    % ---- what the firmware has: a second C Caller, run after the step (its input is the status of the step)
    tele = model + "/DUT telemetry";
    add_block("simulink/User-Defined Functions/C Caller", tele, "Position", [1400, 960, 1650, 1040]);
    set_param(tele, "FunctionName", char(telemetry_caller()), "SampleTime", "ts_s");
    tps = get_param(tele, "FunctionPortSpecification");
    if numel(tps.InputArguments) ~= 2
        error("bms_engine:buildHarness:portLayout", ...
            "the telemetry caller %s has %d arguments, the harness needs 2", telemetry_caller(), numel(tps.InputArguments));
    end
    tps.InputArguments(2).Scope = "Output";
    tps.InputArguments(2).Size = "8";
end
if has_command
    % ---- what reaches the pack from outside: a C Caller that hands the DUT the command values of the tick and
    % passes the first DUT input through, so that the step block depends on it and runs after it
    cmd = model + "/DUT command";
    add_block("simulink/Sources/From Workspace", model + "/Commands", "VariableName", "dut_commands_ts", ...
        "Interpolate", "off", "SampleTime", "ts_s", "OutputAfterFinalValue", "Holding final value", ...
        "Position", [1060, 20, 1130, 50]);
    add_block("simulink/Signal Attributes/Data Type Conversion", model + "/single_cmd", ...
        "OutDataTypeStr", "single", "Position", [1200, 20, 1290, 50]);
    add_block("simulink/User-Defined Functions/C Caller", cmd, "Position", [1400, 20, 1650, 90]);
    set_param(cmd, "FunctionName", char(command_caller()), "SampleTime", "ts_s");
    cps = get_param(cmd, "FunctionPortSpecification");
    if numel(cps.InputArguments) ~= 2
        error("bms_engine:buildHarness:portLayout", ...
            "the command caller %s has %d arguments, the harness needs 2", command_caller(), numel(cps.InputArguments));
    end
    cps.InputArguments(1).Size = "16";
end
if has_report
    % ---- what the firmware sends out: a C Caller, run after the step (its input is the status of the step)
    rpt = model + "/DUT report";
    add_block("simulink/User-Defined Functions/C Caller", rpt, "Position", [1400, 1080, 1650, 1160]);
    set_param(rpt, "FunctionName", char(report_caller()), "SampleTime", "ts_s");
    rps = get_param(rpt, "FunctionPortSpecification");
    if numel(rps.InputArguments) ~= 2
        error("bms_engine:buildHarness:portLayout", ...
            "the report caller %s has %d arguments, the harness needs 2", report_caller(), numel(rps.InputArguments));
    end
    rps.InputArguments(2).Scope = "Output";
    rps.InputArguments(2).Size = "16";
end
set_param(model, "SimulationCommand", "update");
ports = get_param(caller, "Ports");
if ~(ports(1) == 8 && ports(2) == 6)
    error("bms_engine:buildHarness:portLayout", ...
        "the C Caller of the DUT entry %s has %d inputs and %d outputs, the v2 interface needs 8 and 6", id.entry, ports(1), ports(2));
end
if has_telemetry
    tports = get_param(tele, "Ports");
    if ~(tports(1) == 1 && tports(2) == 1)
        error("bms_engine:buildHarness:portLayout", ...
            "the C Caller of the telemetry entry %s has %d inputs and %d outputs, the harness needs 1 and 1", ...
            id.telemetry_entry, tports(1), tports(2));
    end
end
if has_command
    cports = get_param(cmd, "Ports");
    if ~(cports(1) == 2 && cports(2) == 1)
        error("bms_engine:buildHarness:portLayout", ...
            "the C Caller of the command entry %s has %d inputs and %d outputs, the harness needs 2 and 1", ...
            id.command_entry, cports(1), cports(2));
    end
end
if has_report
    rports = get_param(rpt, "Ports");
    if ~(rports(1) == 1 && rports(2) == 1)
        error("bms_engine:buildHarness:portLayout", ...
            "the C Caller of the report entry %s has %d inputs and %d outputs, the harness needs 1 and 1", ...
            id.report_entry, rports(1), rports(2));
    end
end
for s = 1:4
    if s == 1 && has_command
        % the first DUT input goes through the command block: the command of a tick reaches the DUT before its step
        add_line(model, "Commands/1", "single_cmd/1", "autorouting", "on");
        add_line(model, "single_cmd/1", "DUT command/1", "autorouting", "on");
        add_line(model, sprintf("single_%s/1", names(s)), "DUT command/2", "autorouting", "on");
        add_line(model, "DUT command/1", "DUT/1", "autorouting", "on");
        log_signal(model, "Commands/1", "log_commands", [1200, 70, 1290, 100]);
        continue
    end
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
if has_telemetry
    add_line(model, "DUT/1", "DUT telemetry/1", "autorouting", "on");
    log_signal(model, "DUT telemetry/1", "log_telemetry", [1720, 985, 1810, 1015]);
end
if has_report
    add_line(model, "DUT/1", "DUT report/1", "autorouting", "on");
    log_signal(model, "DUT report/1", "log_report", [1720, 1105, 1810, 1135]);
end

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
end


function check_prototype(ps, entry)
% The C Caller parses the entry prototype from the first bms_dut_v2.h on the DUT include path.
% It must be the v2 contract (dut/interface/bms_dut_v2.h): 13 arguments of these types, int return.
want = ["single", "single", "single", "single", "single", "uint32", "uint32", "int32", ...
    "uint32", "int32", "int32", "int32", "uint32"];
args = ps.InputArguments;
got = strings(1, numel(args));
for k = 1:numel(args)
    got(k) = string(args(k).Type);
end
ret = "void";
if ~isempty(ps.ReturnArgument)
    ret = string(ps.ReturnArgument.Type);
end
if numel(got) == numel(want) && all(got == want) && ret == "int32"
    return
end
error("bms_engine:buildHarness:portLayout", ...
    "the prototype of the DUT entry %s that Simulink parsed from bms_dut_v2.h does not match the v2 interface: " + ...
    "%d arguments (%s) returning %s, expected 13 (%s) returning int32", ...
    entry, numel(got), strjoin(got, ", "), ret, strjoin(want, ", "));
end


function id = dut_identity(dut)
% Canonical DUT files, their SHA-256 and the DUT key. Every file must exist.
assert(isfield(dut, "entry") && isfield(dut, "sources"), "bms_engine:buildHarness:descriptor", ...
    "the DUT needs an entry and sources");
entry = string(dut.entry);
assert(isscalar(entry) && ~isempty(regexp(entry, "^[A-Za-z_][A-Za-z0-9_]*$", "once")), ...
    "bms_engine:buildHarness:badEntry", "the DUT entry '%s' is not a C identifier", strjoin(entry, ","));
sources = canon_paths(dut.sources);
incs = strings(1, 0);
if isfield(dut, "include_dirs")
    incs = canon_paths(dut.include_dirs);
end
assert(~isempty(sources), "bms_engine:buildHarness:missingSource", "the DUT names no source file");
for f = sources
    assert(isfile(f), "bms_engine:buildHarness:missingSource", "DUT source file not found: %s", f);
end
for d = incs
    assert(isfolder(d), "bms_engine:buildHarness:missingSource", "DUT include folder not found: %s", d);
end
sha = strings(1, numel(sources));
files = cell(1, numel(sources));
for k = 1:numel(sources)
    sha(k) = bms_engine.sha256_files(sources(k));
    files{k} = struct("path", sources(k), "sha256", sha(k));
end
hdr = header_files(incs);
headers = cell(1, numel(hdr));
for k = 1:numel(hdr)
    headers{k} = struct("path", hdr(k), "sha256", bms_engine.sha256_files(hdr(k)));
end
key_src = struct("entry", entry, "sources", {cellstr(sources)}, "sources_sha256", {cellstr(sha)}, ...
    "include_dirs", {cellstr(incs)});
reset_entry = optional_entry(dut, "reset_entry");
telemetry_entry = optional_entry(dut, "telemetry_entry");
command_entry = optional_entry(dut, "command_entry");
report_entry = optional_entry(dut, "report_entry");
if strlength(reset_entry) > 0 || strlength(telemetry_entry) > 0 || strlength(command_entry) > 0 || strlength(report_entry) > 0
    % the optional entries the model calls: a DUT with them is another harness than the same sources without
    key_src.optional_entries = struct("reset", reset_entry, "telemetry", telemetry_entry);
    if strlength(command_entry) > 0 || strlength(report_entry) > 0
        % only for a DUT that has one of them: the key of a DUT with reset or telemetry alone stays as it was
        key_src.optional_entries.command = command_entry;
        key_src.optional_entries.report = report_entry;
    end
end
key_sha = sha256_text(jsonencode(key_src));
id = struct("entry", entry, "sources", sources, "include_dirs", incs, ...
    "source_sha256", bms_engine.sha256_files(sources), "source_files", {files}, "headers", {headers}, ...
    "key_sha256", key_sha, "key", extractBefore(key_sha, 9), ...
    "reset_entry", reset_entry, "telemetry_entry", telemetry_entry, ...
    "command_entry", command_entry, "report_entry", report_entry);
end


function name = optional_entry(dut, field)
% An optional entry of the DUT interface named by the DUT struct, "" when it names none.
name = "";
if ~isfield(dut, field) || isempty(dut.(field))
    return
end
value = string(dut.(field));
if ~isscalar(value) || strlength(value) == 0
    return
end
assert(~isempty(regexp(value, "^[A-Za-z_][A-Za-z0-9_]*$", "once")), ...
    "bms_engine:buildHarness:badEntry", "the DUT %s '%s' is not a C identifier", field, value);
name = value;
end


function name = telemetry_caller()
% The function the telemetry C Caller calls: custom code of the harness that hands the telemetry
% entry of the DUT its array. Its first argument is the status of the step, which makes the block
% depend on the step block, so Simulink runs it after the step in every tick.
name = "bms_sils_telemetry_after_step";
end


function name = command_caller()
% The function the command C Caller calls: custom code of the harness that hands the command entry
% of the DUT its array and returns its second argument unchanged. The first DUT input is wired
% through it, which makes the step block depend on it, so Simulink runs it before the step in
% every tick.
name = "bms_sils_command_before_step";
end


function name = report_caller()
% The function the report C Caller calls (as telemetry_caller: its first argument is the status of
% the step, so the block runs after the step).
name = "bms_sils_report_after_step";
end


function code = custom_header(id)
% Header code of the custom code: the v2 contract and the prototypes of the optional entries the
% model calls. The prototypes are written here, so they need no further header on the include path.
code = "#include ""bms_dut_v2.h""";
if strlength(id.reset_entry) > 0
    code = code + newline + "void " + id.reset_entry + "(void);";
end
if strlength(id.telemetry_entry) > 0
    code = code + newline + "void " + id.telemetry_entry + "(float values[8]);" + ...
        newline + "void " + telemetry_caller() + "(int step_status, float values[8]);";
end
if strlength(id.command_entry) > 0
    code = code + newline + "void " + id.command_entry + "(const float commands[16]);" + ...
        newline + "float " + command_caller() + "(const float commands[16], float first_input);";
end
if strlength(id.report_entry) > 0
    code = code + newline + "void " + id.report_entry + "(float values[16]);" + ...
        newline + "void " + report_caller() + "(int step_status, float values[16]);";
end
code = char(code);
end


function code = custom_source(id)
% Source code of the custom code: the callers of the optional entries the model calls. For a DUT
% with the telemetry entry alone this is the text it was before the command and report entries.
parts = strings(1, 0);
if strlength(id.telemetry_entry) > 0
    parts(end + 1) = string(telemetry_source(id));
end
if strlength(id.command_entry) > 0
    parts(end + 1) = "float " + command_caller() + "(const float commands[16], float first_input)" + newline + ...
        "{" + newline + "    " + id.command_entry + "(commands);" + newline + "    return first_input;" + newline + "}";
end
if strlength(id.report_entry) > 0
    parts(end + 1) = "void " + report_caller() + "(int step_status, float values[16])" + newline + ...
        "{" + newline + "    (void)step_status;" + newline + "    " + id.report_entry + "(values);" + newline + "}";
end
code = char(strjoin(parts, newline));
end


function code = telemetry_source(id)
% Source code of the custom code for a DUT with a telemetry entry (see telemetry_caller).
code = char("void " + telemetry_caller() + "(int step_status, float values[8])" + newline + ...
    "{" + newline + "    (void)step_status;" + newline + "    " + id.telemetry_entry + "(values);" + newline + "}");
end


function p = canon_paths(list)
% Absolute paths in one spelling (separators, case and 8.3 names as the file system has them).
if ischar(list)
    list = string(list);
end
list = string(list(:)');
list = list(strlength(list) > 0);
p = strings(1, numel(list));
for k = 1:numel(list)
    q = list(k);
    try
        q = string(char(java.io.File(char(q)).getCanonicalPath()));
    catch
        q = strrep(q, "/", filesep);
    end
    p(k) = q;
end
end


function f = header_files(dirs)
% Every .h file directly in the include folders, sorted by name per folder.
f = strings(1, 0);
for d = dirs
    L = dir(fullfile(d, "*.h"));
    L = L(~[L.isdir]);
    if isempty(L)
        continue
    end
    names = sort(string({L.name}));
    names = names(endsWith(lower(names), ".h"));
    f = [f, fullfile(d, names)]; %#ok<AGROW>
end
end


function evicted = prune_cache(dirc, keep, limit)
% Keeps at most `limit` keyed harnesses in dirc: the one in use (`keep`) first, then the most
% recently used ones (sidecar time); removes a keyed model file without a sidecar (left by a
% failed rebuild) and a keyed sidecar without a model file. Never removes `keep`, a model
% loaded in this session, one used in the last 15 minutes, or one with a lock file younger
% than 6 hours (a job of any MATLAB session is running on it; take_lock). Older lock files are
% deleted. Files of the earlier naming are not keyed and never touched.
grace_days = 15 / (24 * 60);
lock_days = 6 / 24;
evicted = {};
try
    L = dir(fullfile(dirc, "bms_harness_*.slx"));
    names = strings(1, 0);
    used = zeros(1, 0);
    valid = false(1, 0);
    for k = 1:numel(L)
        nm = string(erase(L(k).name, ".slx"));
        if isempty(regexp(nm, "^bms_harness_\d+s\d+p_[0-9a-f]{8}$", "once"))
            continue
        end
        S = dir(fullfile(dirc, nm + ".json"));
        names(end + 1) = nm; %#ok<AGROW>
        if isscalar(S)
            used(end + 1) = S.datenum; %#ok<AGROW>
            valid(end + 1) = true; %#ok<AGROW>
        else
            used(end + 1) = L(k).datenum; %#ok<AGROW>
            valid(end + 1) = false; %#ok<AGROW>
        end
    end
    % a keyed sidecar whose model file is gone (deleted by hand) is listed too, as an invalid entry
    J = dir(fullfile(dirc, "bms_harness_*.json"));
    for k = 1:numel(J)
        nm = string(erase(J(k).name, ".json"));
        if ~isempty(regexp(nm, "^bms_harness_\d+s\d+p_[0-9a-f]{8}$", "once")) && ~isfile(fullfile(dirc, nm + ".slx"))
            names(end + 1) = nm; %#ok<AGROW>
            used(end + 1) = J(k).datenum; %#ok<AGROW>
            valid(end + 1) = false; %#ok<AGROW>
        end
    end
    if isempty(names)
        return
    end
    age_days = days(datetime("now") - datetime(used, "ConvertFrom", "datenum"));
    locked = false(size(names));
    for i = 1:numel(names)
        K = dir(fullfile(dirc, names(i) + ".inuse-*"));
        for j = 1:numel(K)
            if days(datetime("now") - datetime(K(j).datenum, "ConvertFrom", "datenum")) < lock_days
                locked(i) = true;
            else
                try
                    delete(fullfile(dirc, K(j).name));   % left by a job that ended without its cleanup
                catch
                end
            end
        end
    end
    protected = names == keep | reshape(bdIsLoaded(cellstr(names)), 1, []) | age_days < grace_days | locked;
    drop = ~valid & ~protected;
    [~, order] = sort(used, "descend");
    order = [find(names == keep), order(names(order) ~= keep)];
    kept = 0;
    for i = order
        if ~valid(i)
            continue
        end
        if kept < limit || protected(i)
            kept = kept + 1;
        else
            drop(i) = true;
        end
    end
    for i = find(drop)
        remove_entry(dirc, names(i));
        evicted{end + 1} = char(names(i)); %#ok<AGROW>
    end
    if ~isempty(evicted)
        fprintf("[bms_engine] harness cache (limit %d): removed %s\n", limit, strjoin(string(evicted), ", "));
    end
catch perr
    warning("bms_engine:buildHarness:prune", "harness cache bound not applied: %s", perr.message);
end
end


function remove_entry(dirc, name)
% Sidecar first (the entry is invalid from then on), then the model and its Simulink cache file.
for f = [fullfile(dirc, name + ".json"), fullfile(dirc, name + ".slx")]
    if isfile(f)
        delete(f);
    end
end
try
    slxc = fullfile(string(Simulink.fileGenControl("get", "CacheFolder")), name + ".slxc");
    if isfile(slxc)
        delete(slxc);
    end
catch
end
end


function f = take_lock(dirc, model, want)
% A lock file <model>.inuse-<pid>-<ms> that keeps the cache bound of every MATLAB session from
% removing this harness while a job runs on it; the caller deletes it (run_job: onCleanup).
f = "";
if ~want
    return
end
try
    f = fullfile(dirc, model + ".inuse-" + string(feature("getpid")) + "-" + ...
        string(round(posixtime(datetime("now")) * 1000)));
    write_json(f, struct("model", model, "pid", feature("getpid"), ...
        "created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'"))));
catch lerr
    warning("bms_engine:buildHarness:lock", "no lock file for %s: %s", model, lerr.message);
    f = "";
end
end


function r = work_root()
r = fullfile(string(tempdir), "bms_engine_harness_build");
end


function remove_stale_work_folders()
% Build folders older than 6 hours are left over by an interrupted MATLAB; remove them.
W = dir(work_root());
W = W([W.isdir] & ~ismember({W.name}, {'.', '..'}));
for k = 1:numel(W)
    if datetime("now") - datetime(W(k).datenum, "ConvertFrom", "datenum") > hours(6)
        remove_folder(fullfile(W(k).folder, W(k).name));
    end
end
end


function remove_folder(d)
if isfolder(d)
    try
        rmdir(d, "s");
    catch
    end
end
end


function n = default_cache_limit()
n = 8;
v = str2double(getenv("BMS_HARNESS_CACHE_LIMIT"));
if isfinite(v) && v >= 1 && v == round(v)
    n = v;
end
end


function touch(f)
try
    java.io.File(char(f)).setLastModified(java.lang.System.currentTimeMillis());
catch
end
end


function tf = same_path(a, b)
tf = strcmpi(canon_paths(a), canon_paths(b));
end


function s = read_json(f)
try
    s = jsondecode(fileread(f));
catch
    s = [];
end
end


function write_json(f, s)
fid = fopen(f, "w", "n", "UTF-8");
assert(fid > 0, "bms_engine:buildHarness:sidecar", "cannot write %s", f);
fwrite(fid, jsonencode(s, "PrettyPrint", true), "char");
fclose(fid);
end


function h = sha256_text(txt)
md = java.security.MessageDigest.getInstance("SHA-256");
md.update(unicode2native(char(txt), "UTF-8"));
h = string(lower(reshape(dec2hex(typecast(md.digest(), "uint8"))', 1, [])));
end


function th = thermal_structure(t, ns, np)
% What of a job's heat model changes the blocks of the model: whether there is one, which one, and which cells
% exchange heat. t: struct() (none), a struct with model "lumped" and paths, an N x 3 list of rows [k a b] = cell a
% of group k with cell b of group k + 1 (a JSON list of triples), or a struct with model "network", pairs and plate
% (network_structure). th: on, model, paths (lumped: sorted, no row twice), pairs and plate (network), signature
% (text that names the structure) and components (set by thermal_components).
th = struct("on", false, "model", "", "paths", zeros(0, 3), "pairs", zeros(0, 4), "plate", false, "signature", "", ...
    "components", strings(1, 0));
if ~isfield(t, "model") || isempty(t.model) || string(t.model) == "none"
    return
end
if string(t.model) == "network"
    th = network_structure(th, t, ns, np);
    return
end
if string(t.model) ~= "lumped"
    error("bms_engine:buildHarness:thermal", "unknown thermal model '%s' (the pack has 'lumped' and 'network')", ...
        string(t.model));
end
paths = zeros(0, 3);
if isfield(t, "paths") && ~isempty(t.paths)
    paths = double(t.paths);
    if isvector(paths) && numel(paths) == 3
        paths = reshape(paths, 1, 3);   % one triple
    end
    ok = ismatrix(paths) && size(paths, 2) == 3 && all(isfinite(paths(:))) && all(paths(:) == round(paths(:))) ...
        && all(paths(:, 1) >= 1) && all(paths(:, 1) <= ns - 1) && all(paths(:, 2) >= 1) && all(paths(:, 2) <= np) ...
        && all(paths(:, 3) >= 1) && all(paths(:, 3) <= np);
    if ~ok
        error("bms_engine:buildHarness:thermal", ...
            "thermal paths must be rows [k a b] with 1 <= k <= %d (group k to group k + 1) and cells 1..%d", ns - 1, np);
    end
    paths = unique(paths, "rows");
end
if np == 1
    % the generated group of one cell has no port for the temperature node of its cell (InterCellH): a pack with
    % one cell per group has no heat path between its cells, whatever the job names (run_job says so in warnings)
    paths = zeros(0, 3);
end
th.on = true;
th.model = "lumped";
th.paths = paths;
th.signature = "thermal lumped|" + ns + "s" + np + "p|" + string(sprintf("%d-%d-%d;", paths.'));
end


function th = network_structure(th, t, ns, np)
% The structure of a heat model "network" (a thermal network file of the pack repository): the pairs of cells, rows
% [k1 j1 k2 j2] in the order of the file's paths, and whether there is a base plate. The resistances are variables of
% the model, not structure. The pairs must be as the file has them (cells of the pack, the first cell before the
% second in the order (k, then j), sorted, no pair twice): the order of the resistances is theirs.
pairs = zeros(0, 4);
if isfield(t, "pairs") && ~isempty(t.pairs)
    pairs = double(t.pairs);
    if isvector(pairs) && numel(pairs) == 4
        pairs = reshape(pairs, 1, 4);   % one row
    end
end
plate = isfield(t, "plate") && ~isempty(t.plate) && isscalar(t.plate) && logical(t.plate);
ok = ismatrix(pairs) && size(pairs, 2) == 4 && all(isfinite(pairs(:))) && all(pairs(:) == round(pairs(:))) ...
    && all(pairs(:, [1 3]) >= 1, "all") && all(pairs(:, [1 3]) <= ns, "all") ...
    && all(pairs(:, [2 4]) >= 1, "all") && all(pairs(:, [2 4]) <= np, "all");
if ok && ~isempty(pairs)
    first = (pairs(:, 1) - 1) * np + pairs(:, 2);
    second = (pairs(:, 3) - 1) * np + pairs(:, 4);
    order = first * (ns * np) + second;
    ok = all(first < second) && all(diff(order) > 0);
end
if ~ok
    error("bms_engine:buildHarness:thermal", "thermal pairs must be rows [k1 j1 k2 j2] of cells of the %dS%dP pack, " + ...
        "the first cell before the second, sorted without a pair twice (the paths of a thermal network file)", ns, np);
end
if np == 1
    % the generated group of one cell has no port for the temperature node of its cell (InterCellH), as for the
    % model "lumped": such a pack has no path between its cells and no plate (run_job says so in warnings)
    pairs = zeros(0, 4);
    plate = false;
end
th.on = true;
th.model = "network";
th.pairs = pairs;
th.plate = plate;
th.signature = "thermal network|" + ns + "s" + np + "p|" + string(sprintf("%d-%d-%d-%d;", pairs.')) + "|plate " ...
    + string(plate);
end


function th = thermal_components(th, ns, np, lib)
% The Simscape components of the heat paths. Model "lumped": one per pair of neighbouring groups ("" where two
% groups share none). Model "network": one for the whole pack ("" when it has neither a pair nor the plate).
if th.model == "network"
    th.components = "";
    if isempty(th.pairs) && ~th.plate
        return
    end
    if ~lib.intercell_port
        error("bms_engine:buildHarness:thermal", ...
            "the pack library %s has no port for heat paths between cells (InterCellH)", lib.name);
    end
    th.components = bms_engine.build_heat_paths(ns, np, th.pairs, th.plate, lib.dir);
    return
end
th.components = strings(1, max(ns - 1, 0));
for k = 1:ns - 1
    rows = th.paths(th.paths(:, 1) == k, 2:3);
    if isempty(rows)
        continue
    end
    if ~lib.intercell_port
        error("bms_engine:buildHarness:thermal", ...
            "the pack library %s has no port for heat paths between groups (InterCellH)", lib.name);
    end
    th.components(k) = bms_engine.build_intergroup_heat(np, rows, lib.dir);
end
end


function assign_thermal_defaults(model, ns, np, th)
% Defaults of the heat variables of a pack with heat paths, so that the model updates and runs on its own;
% run_job sets every one of them per job.
mws = get_param(model, "ModelWorkspace");
assignin(mws, "cell_thermal_mass", 70);       % J/K
assignin(mws, "cell_r_intercell", 10);        % K/W, between neighbours of a group
assignin(mws, "cell_r_intergroup", 10);       % K/W, between neighbours of two groups
assignin(mws, "ambient_ts", timeseries([298.15; 298.15], [0; 1]));   % K, held after the last point
assignin(mws, "temp_source", 1);              % 1 profile of the job, 2 hottest cell, 3 coldest cell, 4 the sensors
assignin(mws, "temp_sense_mask", ones(1, ns * np));   % the cells of temp_source 4: (k - 1) * np + j
assignin(mws, "temp_split_k", 290.65);        % K: the hottest sensor at and above it, else the coldest
for k = 1:ns
    assignin(mws, sprintf("pack_r_amb_%d", k), 10 * ones(1, np));
    assignin(mws, sprintf("pack_temp0_%d", k), 298.15 * ones(np, 1));
end
if th.model == "network"
    % every path between cells is one of the block "Heat paths": the resistance the library places between
    % neighbours of a group is (almost) open
    assignin(mws, "cell_r_intercell", 1e9);
    assignin(mws, "pack_r_paths", 10 * ones(1, max(size(th.pairs, 1), 1)));   % K/W, one per pair
    assignin(mws, "pack_r_plate", 10);        % K/W, from every cell to the plate
end
end


function src = add_heat_paths(model, groups, ns, y0, th)
% The heat side of a pack with heat paths: the ambient node, the paths between groups, the cell temperatures as
% signals (logged in K) and the choice of the temperature the DUT gets. Returns the port that carries that choice
% in degC.
% the air: a controlled temperature source (node B, against the reference at node A) that follows ambient_ts (K)
amb = add_named_block("fl_lib", "Controlled Temperature Source", model + "/Ambient", [30, y0 - 70, 80, y0 - 30]);
air0 = add_named_block("fl_lib", "Thermal Reference", model + "/Air reference", [30, y0 - 130, 80, y0 - 100]);
add_block("simulink/Sources/From Workspace", model + "/Ambient profile", "VariableName", "ambient_ts", ...
    "Interpolate", "on", "OutputAfterFinalValue", "Holding final value", "SampleTime", "0", ...
    "Position", [-170, y0 - 65, -90, y0 - 35]);
aconv = add_named_block("nesl_utility", "Simulink-PS Converter", model + "/Ambient PS", [-60, y0 - 65, -10, y0 - 35]);
set_param(aconv, "Unit", "K");
add_line(model, "Ambient profile/1", "Ambient PS/1", "autorouting", "on");
simscape.addConnection(aconv, "output", amb, "S");
simscape.addConnection(amb, "A", air0, "H");
for k = 1:ns
    simscape.addConnection(groups(k), "AmbH", amb, "B");
end
if th.model == "network"
    % one block with every path of the thermal network file; the base plate is held at the ambient temperature
    if strlength(th.components) > 0
        blk = model + "/Heat paths";
        add_named_block("nesl_utility", "Simscape Component", blk, [30, y0 + 80, 90, y0 + 80 + 40 * ns]);
        simscape.setBlockComponent(blk, char(th.components));
        if ~isempty(th.pairs)
            set_param(blk, "Resistance", "pack_r_paths");
        end
        for k = 1:ns
            simscape.addConnection(groups(k), "InterCellH", blk, "G" + k);
        end
        if th.plate
            set_param(blk, "PlateResistance", "pack_r_plate");
            simscape.addConnection(blk, "Plate", amb, "B");
        end
    end
else
    for k = 1:ns - 1
        if strlength(th.components(k)) == 0
            continue
        end
        blk = sprintf("%s/Heat %d-%d", model, k, k + 1);
        add_named_block("nesl_utility", "Simscape Component", blk, ...
            [30, y0 + 120 * (k - 1) + 80, 90, y0 + 120 * (k - 1) + 110]);
        simscape.setBlockComponent(blk, char(th.components(k)));
        set_param(blk, "Resistance", "cell_r_intergroup");
        simscape.addConnection(groups(k), "InterCellH", blk, "A");
        simscape.addConnection(blk, "B", groups(k + 1), "InterCellH");
    end
end
yt = y0 + 120 * ns + 220;
add_block("simulink/Signal Routing/Mux", model + "/T cells", "Inputs", num2str(ns), ...
    "Position", [230, yt, 235, yt + max(40, 30 * ns)]);
for k = 1:ns
    pb = sprintf("%s/T probe %d", model, k);
    add_named_block("nesl_utility", "Probe", pb, [130, yt + 30 * (k - 1), 190, yt + 30 * (k - 1) + 20]);
    simscape.probe.setBoundBlock(pb, groups(k));
    simscape.probe.setVariables(pb, "batteryTemperature");
    add_line(model, sprintf("T probe %d/1", k), sprintf("T cells/%d", k), "autorouting", "on");
end
add_block("simulink/Math Operations/MinMax", model + "/T max", "Function", "max", "Inputs", "1", "ZeroCross", "off", ...
    "Position", [280, yt, 330, yt + 30]);
add_block("simulink/Math Operations/MinMax", model + "/T min", "Function", "min", "Inputs", "1", "ZeroCross", "off", ...
    "Position", [280, yt + 50, 330, yt + 80]);
add_block("simulink/Math Operations/Bias", model + "/T max degC", "Bias", "-273.15", "Position", [370, yt, 430, yt + 30]);
add_block("simulink/Math Operations/Bias", model + "/T min degC", "Bias", "-273.15", "Position", [370, yt + 50, 430, yt + 80]);
add_block("simulink/Sources/Constant", model + "/temp_source", "Value", "temp_source", "Position", [370, yt - 50, 430, yt - 30]);
% the temperature sensors: the cells temp_sense_mask marks; the others are moved 1000 K out of the way of max and min
add_block("simulink/Sources/Constant", model + "/T sense hi offset", "Value", "(temp_sense_mask - 1) * 1000", ...
    "Position", [180, yt + 150, 240, yt + 170]);
add_block("simulink/Math Operations/Sum", model + "/T sense hi", "Inputs", "2", "Position", [260, yt + 140, 280, yt + 170]);
add_block("simulink/Math Operations/MinMax", model + "/T sensed max", "Function", "max", "Inputs", "1", "ZeroCross", "off", ...
    "Position", [300, yt + 140, 340, yt + 170]);
add_block("simulink/Sources/Constant", model + "/T sense lo offset", "Value", "(1 - temp_sense_mask) * 1000", ...
    "Position", [180, yt + 200, 240, yt + 220]);
add_block("simulink/Math Operations/Sum", model + "/T sense lo", "Inputs", "2", "Position", [260, yt + 190, 280, yt + 220]);
add_block("simulink/Math Operations/MinMax", model + "/T sensed min", "Function", "min", "Inputs", "1", "ZeroCross", "off", ...
    "Position", [300, yt + 190, 340, yt + 220]);
add_block("simulink/Signal Routing/Switch", model + "/T sensed", "Criteria", "u2 >= Threshold", "Threshold", "temp_split_k", ...
    "ZeroCross", "off", "Position", [380, yt + 150, 410, yt + 210]);
add_block("simulink/Math Operations/Bias", model + "/T sensed degC", "Bias", "-273.15", "Position", [430, yt + 165, 470, yt + 195]);
add_block("simulink/Signal Routing/Multiport Switch", model + "/T source", "Inputs", "4", ...
    "DataPortOrder", "One-based contiguous", "Position", [500, yt - 50, 540, yt + 90]);
add_line(model, "T cells/1", "T max/1", "autorouting", "on");
add_line(model, "T cells/1", "T min/1", "autorouting", "on");
add_line(model, "T max/1", "T max degC/1", "autorouting", "on");
add_line(model, "T min/1", "T min degC/1", "autorouting", "on");
add_line(model, "temp_source/1", "T source/1", "autorouting", "on");
add_line(model, "Temperature/1", "T source/2", "autorouting", "on");
add_line(model, "T max degC/1", "T source/3", "autorouting", "on");
add_line(model, "T min degC/1", "T source/4", "autorouting", "on");
add_line(model, "T cells/1", "T sense hi/1", "autorouting", "on");
add_line(model, "T sense hi offset/1", "T sense hi/2", "autorouting", "on");
add_line(model, "T sense hi/1", "T sensed max/1", "autorouting", "on");
add_line(model, "T cells/1", "T sense lo/1", "autorouting", "on");
add_line(model, "T sense lo offset/1", "T sense lo/2", "autorouting", "on");
add_line(model, "T sense lo/1", "T sensed min/1", "autorouting", "on");
add_line(model, "T sensed max/1", "T sensed/1", "autorouting", "on");
add_line(model, "T sensed max/1", "T sensed/2", "autorouting", "on");
add_line(model, "T sensed min/1", "T sensed/3", "autorouting", "on");
add_line(model, "T sensed/1", "T sensed degC/1", "autorouting", "on");
add_line(model, "T sensed degC/1", "T source/5", "autorouting", "on");
log_signal(model, "T cells/1", "log_t_cells", [280, yt + 110, 370, yt + 140]);
src = "T source/1";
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
