function result = run_job(job_file, out_dir, live)
%RUN_JOB Run one Tier B (closed-loop) job and export signals for the Python oracle.
%   result = bms_engine.run_job("job.json", "runs/RUN-xxx")
%   result = bms_engine.run_job("job.json", "runs/RUN-xxx", live)
%
%   MATLAB never judges: this function simulates, logs what the DUT saw and did, and
%   writes signals.csv (tick grid), plant.csv (continuous), result.json (engine facts).
%
%   live (optional; without it the job is simulated in one call, as before): a struct that asks for a run in
%   pieces, which can be watched while it runs and ended before stimulus.stop_time_s:
%     chunk_s  simulated seconds per piece (default 1; made a whole number of ticks, at least one)
%     pace     simulated seconds per second of the clock (default 0: as fast as this PC simulates)
%   After every piece the rows of the ticks it logged are appended to live.csv in out_dir (t, what the DUT saw and
%   did, the group voltages and the pack current of the plant at the tick; with the heat model also the hottest
%   and the coldest cell), and the file stop.request in out_dir is looked for. When it is there the run ends at
%   the end of that piece; a number in the file is a simulated time before which the run does not end. The
%   simulation is the one of the job with stimulus.stop_time_s at that time: signals.csv and plant.csv are, byte
%   for byte, what that job gives in one call, and result.json says stop_time_s (where the run ended) and
%   live {chunk_s, pace, pieces, stop_time_requested_s, stopped_on_request}. live.csv is a view of the run while
%   it runs: nothing reads it for a verdict.
%
%   Job JSON (paths relative to the repo root unless absolute):
%     id, pack{ns, np, cell_stage, initial_soc (scalar | ns x np), temperature_c,
%           deviation{capacity_pct, r0_pct, ocv_pct, rc_pct, tau_pct} (scalar | ns x np),
%           cell_file (optional: plant JSON to load instead of engine/plant/m50t_<stage>.json),
%           initial_hysteresis_state (optional, scalar | ns x np in [-1, 1]; default the
%           plant file's hysteresis.initial_state; on a stage whose hysteresis model is
%           "none" it has no electrical effect: the job still runs and result.json records
%           pack_initial_hysteresis_state_ignored = true and a sentence in warnings)},
%       rc_pct applies to every RC resistance (R1 and R2), tau_pct to every RC time
%       constant (Tau1 and Tau2) of the cell, in percent of the stage value.
%       pack.thermal (optional; without it every cell stays at pack.temperature_c, as before): the heat
%       model of the pack, {model "lumped", thermal_mass_j_per_k, r_ambient_k_per_w (scalar | ns x np),
%       r_intercell_k_per_w (between neighbours of a group), r_intergroup_k_per_w (between neighbours of two
%       groups; default r_intercell_k_per_w), intergroup_paths (list of [k a b]: cell a of group k with cell b
%       of group k + 1; default none), ambient_c and initial_temperature_c (default pack.temperature_c),
%       temperature_source "stimulus" | "pack_max" | "pack_min" | "sensor" (what the DUT gets as its temperature:
%       the profile of the job as before, the hottest or the coldest cell, or the temperature sensors, addition of
%       2026-11-20: of the cells temperature_cells (rows [k j]; temperature_cell, one cell, is read too) the hottest
%       while it is at or above temperature_split_c (default 17.5 degC), else the coldest; default "stimulus"),
%       ambient_profile (optional, 2026-11-20: {t, c}, s and degC, linear between the points and held after the last;
%       the air of the run in place of ambient_c, which is then its first value)}. Every cell is
%       one thermal mass heated by its own losses; the cell tables do not depend on temperature, so the heat
%       model changes temperatures only. plant.csv then also has temp_cell_<k>_<j>_c and temp_amb_c, and
%       result.json pack_thermal {model, temperature_source, ambient_c, initial_temperature_c,
%       cell_temperature_min_c, cell_temperature_max_c, intergroup_paths (their number)}. A pack with one cell
%       per group has no heat path between its cells in this model: paths the job names are left out, and
%       result.json says so in warnings.
%       pack.thermal with model "network" (addition of 2026-11-20): the numbers of a thermal network file of the
%       pack repository's layout editor, {model "network", thermal_mass_j_per_k, r_ambient_k_per_w (ns x np),
%       heat_paths (list of [k1 j1 k2 j2 r]: a resistance r in K/W between cell (k1, j1) and cell (k2, j2), in
%       one group or in any two groups, in the order of the file), r_plate_k_per_w (the resistance of every cell
%       to a base plate held at the ambient temperature; null or absent: no plate), ambient_c,
%       initial_temperature_c, temperature_source as above}; the other keys the writer adds (the names and the
%       SHA-256 of the files, the parameter file, the assumptions) are for the record and not read here. The
%       harness has one block with every path (bms_engine.build_harness); the resistance the library places
%       between neighbours of a group is made 1e9 K/W, so that every path between cells is one of the file.
%       result.json pack_thermal is the same, with model "network" and intergroup_paths the number of paths
%       between two groups.
%       pack.initial_fets (optional, "on" | "off"; without it "on", as before): the state of the two FETs when
%       the run starts. The enables of the DUT act one tick later (the actuator delay of the harness), so the
%       state of the first tick is given, not commanded: "on", the pack is connected and the requested current
%       flows in the first tick; "off", both FETs are open in the first tick and no current flows before the DUT
%       has turned a FET on. result.json then says pack_initial_fets "off". pack.startup_s (the time by which
%       such a pack has connected) is read by the judge only, never here.
%     dut{sources[], include_dirs[], entry, params{thresholds[12], delays[12]}},
%       optional: reset_entry, telemetry_entry (the optional entries the sources define; with
%       reset_entry the DUT is reset when the simulation starts, with telemetry_entry what the
%       firmware has is written to telemetry.csv; see bms_engine.build_harness),
%       optional: command_entry, report_entry (with command_entry the DUT is given the command
%       values of every tick before its step and they are written to commands.csv; with
%       report_entry what the firmware sends out is written to report.csv),
%     stimulus{ts_s, stop_time_s, mode "plant"|"synthetic",
%              request{t[], i_a[]} (plant mode, +charge),
%              commands{t[], values{<name>[]}} (optional, for a DUT with the command entry: what
%                reaches the pack from outside, held from each breakpoint to the next; a name of
%                bms_engine.dut_command_slots, one list as long as t per name; a command the job
%                does not name has its default),
%              synthetic{t[], vmax[], vmin[], i[], temp[]} (synthetic mode)},
%     faults[]{signal vmax|vmin|i|temp, type offset|frozen|nan_dropout|quantize|noise,
%              t0_s, t1_s, value, step, sigma, seed}
%
%   result.json warnings: a JSON array of sentences (present only when there is one), e.g.
%   when pack.initial_hysteresis_state is given for a stage without a hysteresis model
%   (then also pack_initial_hysteresis_state_ignored = true).
%
%   result.json harness and DUT identity (engine facts, never a verdict):
%     harness {model, file, sidecar, dut_key, dut_key_sha256, status "built" | "cached" |
%       "failed", built, file_sha256, build_s (when built), cache_dir, cache_limit, evicted,
%       lock_file (the job's lock, deleted when run_job ends; "" when none)}:
%       the cached harness the job used (keyed by Ns x Np and the DUT key, see
%       bms_engine.build_harness), or with status "failed" the one it could not build;
%       model, model_file, model_sha256 and harness_built repeat it for older readers.
%       While the job runs, a lock file <model>.inuse-<pid>-<ms> next to the harness keeps the
%       cache bound of every MATLAB session from removing it (build_harness Lock = true); it is
%       deleted when run_job ends, also after an error, and the sidecar time is then refreshed.
%     dut {entry, sources, sources_sha256 (combined, as before), include_dirs, dut_key,
%       dut_key_sha256, source_files [{path, sha256}], headers [{path, sha256}] (every .h
%       directly in the include folders)}, written as soon as the DUT files are known.
%   On engine_status "error": error (the MATLAB message without hyperlink tags; it may be
%   localised), error_identifier, error_report, and from the identifiers (never from the
%   localised text) error_class with error_reason, one English line:
%     dut_build_failed    the DUT custom code does not compile (Simulink:CustomCode:
%                         CustomCodeLibBuildError); the reason names the first compiler
%                         diagnostic, error_compiler_line holds it verbatim
%     dut_interface       the entry is missing or is not the v2 one (Simulink:CustomCode:
%                         CustomCodeUndefinedFcnFilteredOut / InvalidFunctionName,
%                         bms_engine:buildHarness:portLayout / badEntry, other
%                         Simulink:CustomCode errors)
%     dut_missing_source  a DUT source file or include folder does not exist
%                         (bms_engine:buildHarness:missingSource)
%     engine_error        anything else (job content, simulation, MATLAB)
%   error_class and error_reason are "" when engine_status is "ok".

if nargin < 3
    live = [];
end
t_wall = tic;
repo = bms_engine.repo_root();
job = jsondecode(fileread(job_file));
if ~isfolder(out_dir)
    mkdir(out_dir);
end
result = struct("job_id", string(job.id), "engine_status", "error", "error", "", "error_class", "", "error_reason", "");
warnings = strings(0, 1);

try
    ns = job.pack.ns;
    np = job.pack.np;
    ts = job.stimulus.ts_s;
    stop_time = job.stimulus.stop_time_s;

    % ---- DUT sources (absolute) and harness
    dut = struct();
    dut.entry = string(job.dut.entry);
    dut.sources = abs_paths(repo, job.dut.sources);
    dut.include_dirs = abs_paths(repo, job.dut.include_dirs);
    % optional entries of the DUT interface, named by the job only when the sources define them
    optional = ["reset_entry", "telemetry_entry", "command_entry", "report_entry"];
    for k = 1:numel(optional)
        if isfield(job.dut, optional(k)) && ~isempty(job.dut.(optional(k))) && strlength(string(job.dut.(optional(k)))) > 0
            dut.(optional(k)) = string(job.dut.(optional(k)));
        end
    end
    th = thermal_of_job(job, ns, np);   % the heat model of the pack, when the job has one
    if th.on && th.paths_ignored > 0 && th.model == "lumped"
        warnings(end + 1, 1) = sprintf("pack.thermal names %d heat path(s) between groups, but a pack with one cell per " + ...
            "group has none in this model: each cell exchanges heat with the ambient only.", th.paths_ignored);
    elseif th.on && th.paths_ignored > 0
        warnings(end + 1, 1) = sprintf("pack.thermal names %d heat path(s) or a base plate, but a pack with one cell per " + ...
            "group has no port for them in this model: each cell exchanges heat with the ambient only.", th.paths_ignored);
    end
    hk = bms_engine.build_harness(ns, np, dut, KeyOnly = true, Thermal = th.build);   % checks the DUT files, names the harness
    result.dut = struct("entry", dut.entry, "sources", dut.sources, "sources_sha256", hk.source_sha256, ...
        "include_dirs", {cellstr(hk.include_dirs)}, "dut_key", hk.dut_key, "dut_key_sha256", hk.dut_key_sha256, ...
        "source_files", {hk.source_files}, "headers", {hk.headers});
    for k = 1:numel(optional)
        if isfield(dut, optional(k))
            result.dut.(optional(k)) = dut.(optional(k));   % the model calls it (build_harness)
        end
    end
    result.harness = harness_info(hk, "failed");   % replaced once the harness is in place
    % the lock file keeps the cache bound of every MATLAB session from removing this harness while the job runs; it
    % is deleted when run_job ends (also after an error), and the sidecar is touched then as the harness's last use
    h = bms_engine.build_harness(ns, np, dut, Lock = true, Thermal = th.build);
    lock_cleanup = onCleanup(@() release_harness(h.lock_file, h.sidecar)); %#ok<NASGU>
    result.harness = harness_info(h, h.status);

    % ---- cell / pack variables
    stage = "S0";
    if isfield(job.pack, "cell_stage") && ~isempty(job.pack.cell_stage)
        stage = string(job.pack.cell_stage);
    end
    if isfield(job.pack, "cell_file") && ~isempty(job.pack.cell_file)
        cell = bms_engine.m50t_cell_params(stage, File = abs_paths(repo, job.pack.cell_file));
    else
        cell = bms_engine.m50t_cell_params(stage);
    end
    % sign(i_cell) * Minst has no consistent cell-current split at rest in a parallel group
    % (transient initialisation fails, R2026a); reject it before simulating
    assert(np == 1 || cell.hysteresis.model == "none" || all(cell.hysteresis.instantaneous_v == 0), ...
        "bms_engine:runJob:instantaneousHysteresis", ...
        "stage %s: a nonzero instantaneous hysteresis voltage cannot be simulated with np = %d > 1", stage, np);
    in = Simulink.SimulationInput(h.model);
    in = sv(in, "cell_capacity_ah", cell.capacity_ah);
    in = sv(in, "cell_soc_bp", cell.soc_bp(:)');
    in = sv(in, "cell_temp_bp_k", cell.temp_bp_k(:)');
    in = sv(in, "cell_ocv_v", reshape(cell.ocv_v, numel(cell.soc_bp), numel(cell.temp_bp_k)));
    in = sv(in, "cell_r0_ohm", reshape(cell.r0_ohm, numel(cell.soc_bp), numel(cell.temp_bp_k)));
    % two RC pairs and the one-state hysteresis model in every cell: identified tables (1xN,
    % replicated over temperature by m50t_cell_params), or the negligible placeholders of a
    % stage without them (R 1e-7 Ohm, tau 1 s; hysteresis voltages 0 V, rate 1)
    in = sv(in, "cell_r1_ohm", cell.r1_table_ohm);
    in = sv(in, "cell_tau1_s", cell.tau1_table_s);
    in = sv(in, "cell_r2_ohm", cell.r2_table_ohm);
    in = sv(in, "cell_tau2_s", cell.tau2_table_s);
    in = sv(in, "cell_hyst_max_v", cell.hyst_max_table_v);
    in = sv(in, "cell_hyst_inst_v", cell.hyst_inst_table_v);
    in = sv(in, "cell_hyst_rate", cell.hyst_rate_table);
    in = sv(in, "cell_v_range", cell.v_range_v(:)');
    in = sv(in, "sim_temperature_k", job.pack.temperature_c + 273.15);
    % temperature seen by the DUT: fixed pack temperature, or a (t, c) profile in the stimulus
    % (without pack.thermal the plant itself stays at the fixed pack temperature; with it every cell has a
    % temperature of its own and the DUT can get the hottest or the coldest one instead of the profile)
    if th.on
        in = set_heat_variables(in, th, ns, np);
    end
    soc = expand_pack(job.pack.initial_soc, ns, np);
    dev_fields = ["capacity_pct", "r0_pct", "ocv_pct", "rc_pct", "tau_pct"];
    dev = struct();
    for f = dev_fields
        dev.(f) = zeros(ns, np);
        if isfield(job.pack, "deviation") && ~isempty(job.pack.deviation) && isfield(job.pack.deviation, f) ...
                && ~isempty(job.pack.deviation.(f))
            dev.(f) = expand_pack(job.pack.deviation.(f), ns, np);
        end
    end
    assert(all(dev.rc_pct(:) > -100) && all(dev.tau_pct(:) > -100), "bms_engine:runJob:deviation", ...
        "rc_pct and tau_pct must be > -100 (RC resistances and time constants stay positive)");
    hyst0 = cell.hyst_initial_state * ones(ns, np);
    if isfield(job.pack, "initial_hysteresis_state") && ~isempty(job.pack.initial_hysteresis_state)
        hyst0 = expand_pack(job.pack.initial_hysteresis_state, ns, np);
        if cell.hysteresis.model == "none"
            % the state still evolves in the cell block, but Mmax = Minst = 0 V: no electrical effect
            result.pack_initial_hysteresis_state_ignored = true;
            warnings(end + 1, 1) = sprintf("pack.initial_hysteresis_state is given, but stage %s has no hysteresis model " + ...
                "(hysteresis.model none): the state has no effect on the cell voltage and is ignored.", stage);
        end
    end
    assert(all(abs(hyst0(:)) <= 1), "bms_engine:runJob:hysteresis", "initial hysteresis state must be in [-1, 1]");
    for k = 1:ns
        in = sv(in, sprintf("pack_soc_%d", k), soc(k, :)');
        in = sv(in, sprintf("pack_hyst_%d", k), hyst0(k, :)');
        in = sv(in, sprintf("pack_dev_cap_%d", k), dev.capacity_pct(k, :)');
        in = sv(in, sprintf("pack_dev_r0_%d", k), dev.r0_pct(k, :)');
        in = sv(in, sprintf("pack_dev_ocv_%d", k), dev.ocv_pct(k, :)');
        in = sv(in, sprintf("pack_dev_rc_%d", k), dev.rc_pct(k, :)');
        in = sv(in, sprintf("pack_dev_tau_%d", k), dev.tau_pct(k, :)');
    end

    % ---- the state of the FETs when the run starts (pack.initial_fets; without it "on", as before). The harness
    % holds each enable of the DUT for one tick before it acts (the unit delays "CE delay" and "DE delay", initial
    % value 1: a connected pack). "off" gives both delays the initial value 0 for this simulation only: the model
    % file, its build and the cache key stay as they are.
    initial_fets = "on";
    if isfield(job.pack, "initial_fets") && ~isempty(job.pack.initial_fets)
        initial_fets = string(job.pack.initial_fets);
    end
    assert(isscalar(initial_fets) && any(initial_fets == ["on", "off"]), "bms_engine:runJob:initialFets", ...
        "pack.initial_fets '%s' is unknown (on | off)", strjoin(initial_fets, " "));
    if initial_fets == "off"
        in = in.setBlockParameter(char(string(h.model) + "/CE delay"), "InitialCondition", "int32(0)");
        in = in.setBlockParameter(char(string(h.model) + "/DE delay"), "InitialCondition", "int32(0)");
        result.pack_initial_fets = "off";
    end

    % ---- DUT configuration (DUT data; passed through, never judged here)
    in = sv(in, "dut_thresholds", single(job.dut.params.thresholds(:)'));
    in = sv(in, "dut_delays", uint32(job.dut.params.delays(:)'));

    % ---- stimulus
    in = sv(in, "ts_s", ts);
    in = sv(in, "stop_time_s", stop_time);
    tgrid = (0:ts:stop_time)';
    if isfield(job.stimulus, "temperature") && ~isempty(job.stimulus.temperature) && isfield(job.stimulus.temperature, "t")
        tp = job.stimulus.temperature;
        in = sv(in, "temp_ts", timeseries(hold_profile(tp.t, tp.c, tgrid), tgrid));
    else
        in = sv(in, "temp_ts", timeseries(job.pack.temperature_c * ones(size(tgrid)), tgrid));
    end
    if string(job.stimulus.mode) == "plant"
        in = sv(in, "use_plant", 1);
        req = job.stimulus.request;
        in = sv(in, "i_request_ts", timeseries(hold_profile(req.t, req.i_a, tgrid), tgrid));
        for n = ["vmax", "vmin", "i", "temp"]
            in = sv(in, sprintf("syn_%s_ts", n), timeseries(zeros(size(tgrid)), tgrid));
        end
    else
        in = sv(in, "use_plant", 0);
        in = sv(in, "i_request_ts", timeseries(zeros(size(tgrid)), tgrid));
        syn = job.stimulus.synthetic;
        for n = ["vmax", "vmin", "i", "temp"]
            in = sv(in, sprintf("syn_%s_ts", n), timeseries(hold_profile(syn.t, syn.(n), tgrid), tgrid));
        end
    end

    % ---- what reaches the pack from outside (only for a DUT with the command entry)
    has_command = isfield(dut, "command_entry");
    if has_command
        slots = bms_engine.dut_command_slots();
        cmd = repmat(slots.defaults, numel(tgrid), 1);
        if isfield(job.stimulus, "commands") && ~isempty(job.stimulus.commands)
            sc = job.stimulus.commands;
            assert(isfield(sc, "t") && isfield(sc, "values") && isstruct(sc.values), "bms_engine:runJob:commands", ...
                "stimulus.commands needs t and values");
            given = string(fieldnames(sc.values))';
            for n = given
                k = find(slots.names == n, 1);
                assert(~isempty(k), "bms_engine:runJob:commands", "stimulus.commands names '%s', which is no command", n);
                cmd(:, k) = hold_profile(sc.t, sc.values.(n), tgrid);
            end
        end
        in = sv(in, "dut_commands_ts", timeseries(cmd, tgrid));
    end

    % ---- fault injection (one fault per signal; later entries for the same signal win)
    types = struct("none", 0, "offset", 1, "frozen", 2, "nan_dropout", 3, "quantize", 4, "noise", 5);
    for n = ["vmax", "vmin", "i", "temp"]
        in = sv(in, sprintf("inj_%s_type", n), 0);
        in = sv(in, sprintf("inj_%s_t0", n), 0);
        in = sv(in, sprintf("inj_%s_t1", n), 0);
        in = sv(in, sprintf("inj_%s_value", n), 0);
        in = sv(in, sprintf("inj_%s_step", n), 1);
        in = sv(in, sprintf("inj_%s_noise_ts", n), timeseries(zeros(size(tgrid)), tgrid));
    end
    faults = [];
    if isfield(job, "faults") && ~isempty(job.faults)
        faults = job.faults;
        if iscell(faults)
            faults = [faults{:}];
        end
    end
    for f = 1:numel(faults)
        fl = faults(f);
        n = string(fl.signal);
        in = sv(in, sprintf("inj_%s_type", n), types.(string(fl.type)));
        in = sv(in, sprintf("inj_%s_t0", n), fl.t0_s);
        in = sv(in, sprintf("inj_%s_t1", n), fl.t1_s);
        if isfield(fl, "value") && ~isempty(fl.value)
            in = sv(in, sprintf("inj_%s_value", n), fl.value);
        end
        if isfield(fl, "step") && ~isempty(fl.step)
            in = sv(in, sprintf("inj_%s_step", n), fl.step);
        end
        if string(fl.type) == "noise"
            seed = 0;
            if isfield(fl, "seed")
                seed = fl.seed;
            end
            rng(seed, "twister");
            in = sv(in, sprintf("inj_%s_noise_ts", n), timeseries(fl.sigma * randn(size(tgrid)), tgrid));
        end
    end

    % ---- optional structural coverage of the DUT source (Simulink Coverage, custom code)
    want_cov = isfield(job, "sim") && isfield(job.sim, "coverage") && logical(job.sim.coverage);
    if want_cov
        in = sv_model(in, "CovEnable", "on");
        in = sv_model(in, "CovMetricSettings", "dcme");
        in = sv_model(in, "CovScope", "EntireSystem");
        in = sv_model(in, "CovSaveSingleToWorkspaceVar", "on");
        in = sv_model(in, "CovSaveName", "covdata");
    end

    % ---- simulate: in one call, or in pieces that can be watched and ended on request (live)
    t_sim = tic;
    if isempty(live)
        out = sim(in);
    else
        [out, result.live, stop_time] = simulate_live(in, live, stop_time, ts, out_dir, ns, th.on);
    end
    sim_wall = toc(t_sim);

    % ---- export: tick grid (what the DUT saw and did)
    tick_t = out.get("log_vmax").Time(:);
    T = table(tick_t, 'VariableNames', {'t'});
    T.max_group_voltage_v = squeeze(out.get("log_vmax").Data(:));
    T.min_group_voltage_v = squeeze(out.get("log_vmin").Data(:));
    T.pack_current_a = squeeze(out.get("log_i").Data(:));
    T.temperature_c = squeeze(out.get("log_temp").Data(:));
    T.status = int32(squeeze(out.get("log_status").Data(:)));
    trip = channels(out.get("log_tripped").Data, 6);
    cnt = channels(out.get("log_count").Data, 6);
    chn = ["cov", "cuv", "occ", "ocd", "ot", "ut"];
    for k = 1:6
        T.("trip_" + chn(k)) = int32(trip(:, k));
    end
    T.charge_enable = int32(squeeze(out.get("log_ce").Data(:)));
    T.discharge_enable = int32(squeeze(out.get("log_de").Data(:)));
    T.fault_mask = uint32(squeeze(out.get("log_mask").Data(:)));
    for k = 1:6
        T.("count_" + chn(k)) = uint32(cnt(:, k));
    end
    writetable(T, fullfile(out_dir, "signals.csv"));

    % ---- export: what the firmware has (only for a DUT with the telemetry entry; never judged)
    has_telemetry = isfield(dut, "telemetry_entry");
    if has_telemetry
        tl = out.get("log_telemetry");
        tdata = channels(tl.Data, 8);
        tdata(tdata < -1.0e29) = NaN;   % BMS_DUT_V2_TLM_NONE: a value the firmware does not have
        F = table(tl.Time(:), 'VariableNames', {'t'});
        tname = ["fw_max_group_voltage_v", "fw_min_group_voltage_v", "fw_pack_current_a", "fw_temperature_c", ...
            "fw_soc_pct", "fw_status", "fw_supply_hold", "fw_spare"];
        for k = 1:8
            F.(tname(k)) = tdata(:, k);
        end
        assert(height(F) == height(T), "the telemetry log has %d rows, the tick log %d", height(F), height(T));
        writetable(F, fullfile(out_dir, "telemetry.csv"));
    end

    % ---- export: what reached the pack from outside and what the firmware sent out (never judged here)
    if has_command
        cl = out.get("log_commands");
        writetable(slot_table(cl, 16, "cmd_" + slots.names, height(T)), fullfile(out_dir, "commands.csv"));
    end
    has_report = isfield(dut, "report_entry");
    if has_report
        rl = out.get("log_report");
        names = bms_engine.dut_command_slots().report_names;
        writetable(slot_table(rl, 16, "rpt_" + names, height(T)), fullfile(out_dir, "report.csv"));
    end

    % ---- export: continuous plant signals
    vg = out.get("log_v_group");
    P = table(vg.Time(:), 'VariableNames', {'t'});
    vdata = channels(vg.Data, ns);
    for k = 1:ns
        P.(sprintf("v_group_%d", k)) = vdata(:, k);
    end
    ip = out.get("log_i_pack");
    P.i_pack_a = interp1(ip.Time(:), ip.Data(:), vg.Time(:), "linear", "extrap");
    ic = out.get("log_i_cmd");
    P.i_cmd_a = interp1(ic.Time(:), ic.Data(:), vg.Time(:), "previous", "extrap");
    if th.on
        % the temperature of every cell (the heat model of the pack) and of the ambient, in degC
        tc = out.get("log_t_cells");
        tdata_c = interp1(tc.Time(:), channels(tc.Data, ns * np), vg.Time(:), "linear", "extrap") - 273.15;
        for k = 1:ns
            for j = 1:np
                P.(sprintf("temp_cell_%d_%d_c", k, j)) = tdata_c(:, (k - 1) * np + j);
            end
        end
        P.temp_amb_c = interp1([th.ambient_t; th.ambient_t(end) + 1], [th.ambient_cs; th.ambient_cs(end)], ...
            min(P.t, th.ambient_t(end)), "linear");   % the air of the run (held after the last point of a profile)
        result.pack_thermal = struct("model", th.model, "temperature_source", th.source_name, ...
            "ambient_c", th.ambient_c, "initial_temperature_c", th.initial_c, ...
            "cell_temperature_min_c", min(tdata_c(:)), "cell_temperature_max_c", max(tdata_c(:)), ...
            "intergroup_paths", th.intergroup_count);
    end
    writetable(P, fullfile(out_dir, "plant.csv"));

    if want_cov
        result.coverage = export_coverage(out, dut, out_dir);
    end

    result.engine_status = "ok";
    result.model = string(h.model);
    result.model_file = string(h.file);
    result.model_sha256 = h.file_sha256;   % hashed when the harness was taken, before the simulation
    result.harness_built = h.built;
    result.cell_stage = cell.stage;
    result.cell_source = string(cell.source);
    result.cell_capacity_ah = cell.capacity_ah;
    result.cell_has_rc = logical(cell.has_rc);
    result.cell_n_rc = cell.n_rc;
    result.cell_hysteresis_model = string(cell.hysteresis.model);
    result.pack_library = string(h.lib.name);
    if isfield(cell, "file")
        result.cell_file = string(cell.file);
    end
    if isfield(cell, "source_citation") && strlength(cell.source_citation) > 0
        result.cell_source_citation = string(cell.source_citation);
    end
    if isfield(cell, "file_sha256")
        result.cell_file_sha256 = cell.file_sha256;   % the exact plant-file bytes simulated
    end
    if isfield(cell, "validity")
        result.cell_validity = cell.validity;
    end
    result.ticks = height(T);
    result.ts_s = ts;
    result.stop_time_s = stop_time;
    result.solver = struct("name", "ode23t", "max_step_s", 0.05);
    result.sim_wall_s = sim_wall;
    result.wall_s = toc(t_wall);
    result.env = bms_engine.env_info();
    result.artifacts = struct("signals_csv", "signals.csv", "plant_csv", "plant.csv");
    if has_telemetry
        result.artifacts.telemetry_csv = "telemetry.csv";
    end
    if has_command
        result.artifacts.commands_csv = "commands.csv";
    end
    if has_report
        result.artifacts.report_csv = "report.csv";
    end
catch err
    result.engine_status = "error";
    result.error = strip_links(string(err.message));
    result.error_identifier = string(err.identifier);
    result.error_report = strip_links(string(getReport(err, "extended", "hyperlinks", "off")));
    entry = "";
    if exist("dut", "var") && isfield(dut, "entry")
        entry = dut.entry;
    end
    [result.error_class, result.error_reason, cline] = classify_error(err, entry);
    if strlength(cline) > 0
        result.error_compiler_line = cline;
    end
    result.wall_s = toc(t_wall);
end
if ~isempty(warnings)
    % a JSON array also for one sentence (a 1x1 string would be written as a scalar)
    if isfield(result, "warnings")
        warnings = [string(result.warnings(:)); warnings];
    end
    result.warnings = cellstr(warnings(:)');
    for k = 1:numel(warnings)
        fprintf("[bms_engine] run_job %s WARNING: %s\n", string(job.id), warnings(k));
    end
end

fid = fopen(fullfile(out_dir, "result.json"), "w", "n", "UTF-8");
fwrite(fid, jsonencode(result, "PrettyPrint", true), "char");
fclose(fid);
if result.engine_status ~= "ok"
    fprintf(2, "[bms_engine] run_job %s FAILED (%s): %s\n%s\n", string(job.id), result.error_class, ...
        result.error_reason, result.error_report);
else
    fprintf("[bms_engine] run_job %s ok: %d ticks, sim %.1f s, total %.1f s -> %s\n", ...
        string(job.id), result.ticks, result.sim_wall_s, result.wall_s, out_dir);
end
end


function [out, info, t_end] = simulate_live(in, live, stop_time, ts, out_dir, ns, has_cells)
% The simulation of the job in pieces of live.chunk_s. Between two pieces the simulation is paused, never ended:
% the solver, the plant and the DUT keep their state, so the pieces together are the one simulation of the job.
% A stop request makes the time of the pause the stop time of the simulation, which then takes its last step
% there, as a job with that stop time does.
chunk = 1;
if isfield(live, "chunk_s") && ~isempty(live.chunk_s)
    chunk = double(live.chunk_s);
end
assert(isfinite(chunk) && chunk > 0, "bms_engine:runJob:live", "live.chunk_s must be a positive number");
n_chunk = max(1, round(chunk / ts));          % ticks per piece: every pause is at a tick, where the solver stops anyway
pace = 0;
if isfield(live, "pace") && ~isempty(live.pace)
    pace = double(live.pace);
end
assert(isfinite(pace) && pace >= 0, "bms_engine:runJob:live", "live.pace must be 0 or a positive number");
stop_file = fullfile(out_dir, "stop.request");
live_file = fullfile(out_dir, "live.csv");
if isfile(live_file)
    delete(live_file);
end
n_end = round(stop_time / ts);                % the last tick of the job
sm = simulation(in);
ended = onCleanup(@() end_simulation(sm));
state = struct("rows", 0, "plant_rows", 1);
k = 0;
pieces = 0;
stopped = false;
t_end = stop_time;
t_clock = tic;
while k < n_end
    k = min(k + n_chunk, n_end);
    step(sm, PauseTime = k * ts);             % returns with the simulation paused at that time
    pieces = pieces + 1;
    state = append_live(live_file, sm.SimulationOutput, state, ns, has_cells);
    if k < n_end && stop_requested(stop_file, k * ts)
        t_end = k * ts;
        setModelParameter(sm, StopTime = sprintf("%.17g", t_end));
        stopped = true;
        break
    end
    if pace > 0
        wait = k * ts / pace - toc(t_clock);
        if wait > 0
            pause(wait);
        end
    end
end
guard = 0;
while ~any(strcmpi(string(sm.Status), ["inactive", "stopped"]))
    step(sm);                                 % the step at the stop time, with which the simulation ends
    guard = guard + 1;
    assert(guard <= 1000, "bms_engine:runJob:live", "the simulation did not end at its stop time (status %s, time %g)", ...
        string(sm.Status), sm.Time);
end
out = sm.SimulationOutput;
append_live(live_file, out, state, ns, has_cells);
info = struct("chunk_s", n_chunk * ts, "pace", pace, "pieces", pieces, "stop_time_requested_s", stop_time, ...
    "stopped_on_request", stopped);
end


function end_simulation(sm)
% A live simulation that an error left running or paused is ended, so the harness model is free again.
try
    if isvalid(sm) && ~any(strcmpi(string(sm.Status), ["inactive", "stopped"]))
        stop(sm);
    end
catch
end
end


function yes = stop_requested(stop_file, t)
% The stop request of a live run: the file is there and, when it holds a number, the simulated time has reached it.
yes = false;
if ~isfile(stop_file)
    return
end
not_before = str2double(strtrim(string(fileread(stop_file))));
yes = isnan(not_before) || t >= not_before - 1e-9;
end


function state = append_live(live_file, out, state, ns, has_cells)
% Appends to live.csv the rows of the ticks logged since the last call: what the DUT saw and did at the tick, and the
% plant at the tick (the last sample of the continuous log at or before it).
vmax = out.get("log_vmax");
n = numel(vmax.Time);
if n <= state.rows
    return
end
idx = (state.rows + 1):n;
tt = vmax.Time(idx);
tt = tt(:);
pick = @(name) reshape(double(squeeze(out.get(name).Data(:))), [], 1);
seen = [pick("log_vmax"), pick("log_vmin"), pick("log_i"), pick("log_temp"), pick("log_ce"), pick("log_de"), pick("log_mask")];
M = [tt, seen(idx, :)];
names = ["t", "max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c", "charge_enable", ...
    "discharge_enable", "fault_mask"];
vg = out.get("log_v_group");
tv = vg.Time(:);
at = zeros(numel(tt), 1);
p = state.plant_rows;
for r = 1:numel(tt)
    while p < numel(tv) && tv(p + 1) <= tt(r) + 1e-9
        p = p + 1;
    end
    at(r) = p;
end
state.plant_rows = p;
v = channels(vg.Data, ns);
M = [M, v(at, :)];
names = [names, "v_group_" + (1:ns)];
ip = out.get("log_i_pack");
ic = out.get("log_i_cmd");
M = [M, sample_at(ip, tt), sample_at(ic, tt)];
names = [names, "i_pack_a", "i_cmd_a"];
if has_cells
    tc = out.get("log_t_cells");
    cells = channels(tc.Data, numel(tc.Data) / numel(tc.Time)) - 273.15;
    row = last_at(tc.Time(:), tt);
    M = [M, max(cells(row, :), [], 2), min(cells(row, :), [], 2)];
    names = [names, "temp_cell_max_c", "temp_cell_min_c"];
end
new_file = ~isfile(live_file);
fid = fopen(live_file, "a", "n", "UTF-8");
assert(fid > 0, "bms_engine:runJob:live", "live.csv cannot be written in the output folder");
closer = onCleanup(@() fclose(fid));
if new_file
    fprintf(fid, "%s\n", strjoin(names, ","));
end
fmt = [repmat('%.10g,', 1, size(M, 2) - 1), '%.10g\n'];
fprintf(fid, fmt, M');
state.rows = n;
end


function y = sample_at(logged, tt)
% The value of a logged signal at each time of tt: its last sample at or before that time.
data = reshape(double(squeeze(logged.Data(:))), [], 1);
y = data(last_at(logged.Time(:), tt));
end


function row = last_at(tv, tt)
% For each time of tt the index of the last sample time of tv at or before it (1 when there is none).
row = ones(numel(tt), 1);
p = 1;
for r = 1:numel(tt)
    while p < numel(tv) && tv(p + 1) <= tt(r) + 1e-9
        p = p + 1;
    end
    row(r) = p;
end
end


function F = slot_table(logged, n, names, rows)
% The table of a logged vector signal with n values per tick: t and one column per name. A value
% below -1e29 is a slot without a value (BMS_DUT_V2_CMD_NONE, BMS_DUT_V2_RPT_NONE) and is written NaN.
data = channels(logged.Data, n);
data(data < -1.0e29) = NaN;
F = table(logged.Time(:), 'VariableNames', {'t'});
for k = 1:n
    F.(names(k)) = data(:, k);
end
assert(height(F) == rows, "a logged signal has %d rows, the tick log %d", height(F), rows);
end


function release_harness(lock_file, sidecar)
% End of a job: delete its lock file (bms_engine.build_harness Lock = true) and mark the harness
% as just used (sidecar time, the cache bound's last use), so a long job counts as recent use.
try
    if strlength(string(lock_file)) > 0 && isfile(lock_file)
        delete(lock_file);
    end
    if isfile(sidecar)
        java.io.File(char(sidecar)).setLastModified(java.lang.System.currentTimeMillis());
    end
catch
end
end


function in = sv_model(in, name, value)
in = in.setModelParameter(name, value);
end


function cov = export_coverage(out, dut, out_dir)
% Structural coverage of the DUT source files from the custom-code analysis. Numbers are
% reported as executed/total per metric; cvhtml and the .cvt are kept for inspection.
cov = struct("status", "error", "files", struct([]));
try
    cvd = out.covdata;
    cov_dir = fullfile(out_dir, "coverage");
    if ~isfolder(cov_dir)
        mkdir(cov_dir);
    end
    files = struct([]);
    for k = 1:numel(dut.sources)
        [~, nm, ext] = fileparts(dut.sources(k));
        fname = char(nm + ext);
        f = struct("file", string(fname));
        f.statement = pair(executioninfo(cvd, fname));
        f.decision = pair(decisioninfo(cvd, fname));
        f.condition = pair(conditioninfo(cvd, fname));
        f.mcdc = pair(mcdcinfo(cvd, fname));
        files = [files, f]; %#ok<AGROW>
    end
    cov.files = files;
    cvhtml(char(fullfile(cov_dir, "coverage")), cvd, "-sRT=0");   % write only: no browser (an open MATLAB browser blocks exit in -batch)
    cvsave(char(fullfile(cov_dir, "coverage")), cvd);
    cov.html = "coverage/coverage.html";
    cov.cvt = "coverage/coverage.cvt";
    cov.metrics = "dcme (decision, condition, MCDC, execution/statement)";
    cov.status = "ok";
catch cerr
    cov.status = "error";
    cov.error = string(cerr.message);
end
end


function p = pair(info)
if isempty(info)
    p = struct("executed", [], "total", []);
else
    p = struct("executed", info(1), "total", info(2));
end
end


function th = thermal_of_job(job, ns, np)
% The heat model a job asks for (pack.thermal), checked: on, build (what bms_engine.build_harness needs: the
% model and the paths between groups) and the values of the run. Without pack.thermal, or with model "none",
% on is false and build is an empty struct: the job then runs exactly as before. The model "network" reads its
% paths and its plate in network_of_job.
th = struct("on", false, "model", "", "build", struct(), "paths", zeros(0, 3), "paths_ignored", 0, ...
    "intergroup_count", 0);
if ~isfield(job.pack, "thermal") || isempty(job.pack.thermal) || ~isfield(job.pack.thermal, "model") ...
        || string(job.pack.thermal.model) == "none"
    return
end
t = job.pack.thermal;
assert(any(string(t.model) == ["lumped", "network"]), "bms_engine:runJob:thermal", ...
    "pack.thermal.model '%s' is unknown (lumped | network | none)", string(t.model));
th.on = true;
th.model = string(t.model);
th.mass_j_per_k = positive(t, "thermal_mass_j_per_k");
if th.model == "lumped"
    th.r_intercell = positive(t, "r_intercell_k_per_w");
    th.r_intergroup = th.r_intercell;
    if isfield(t, "r_intergroup_k_per_w") && ~isempty(t.r_intergroup_k_per_w)
        th.r_intergroup = positive(t, "r_intergroup_k_per_w");
    end
end
assert(isfield(t, "r_ambient_k_per_w") && ~isempty(t.r_ambient_k_per_w), "bms_engine:runJob:thermal", ...
    "pack.thermal needs r_ambient_k_per_w");
r = double(t.r_ambient_k_per_w);
assert(isscalar(r) || numel(r) == ns * np, "bms_engine:runJob:thermal", ...
    "pack.thermal.r_ambient_k_per_w must be a scalar or %d x %d values", ns, np);
th.r_ambient = expand_pack(r, ns, np);
assert(all(isfinite(th.r_ambient(:))) && all(th.r_ambient(:) > 0), "bms_engine:runJob:thermal", ...
    "pack.thermal.r_ambient_k_per_w must be positive");
th.ambient_c = job.pack.temperature_c;
if isfield(t, "ambient_c") && ~isempty(t.ambient_c)
    th.ambient_c = double(t.ambient_c);
end
th.initial_c = job.pack.temperature_c;
if isfield(t, "initial_temperature_c") && ~isempty(t.initial_temperature_c)
    th.initial_c = double(t.initial_temperature_c);
end
assert(isscalar(th.ambient_c) && isfinite(th.ambient_c) && isscalar(th.initial_c) && isfinite(th.initial_c), ...
    "bms_engine:runJob:thermal", "pack.thermal.ambient_c and initial_temperature_c must be numbers");
th.source_name = "stimulus";
if isfield(t, "temperature_source") && ~isempty(t.temperature_source)
    th.source_name = string(t.temperature_source);
end
th.source = find(["stimulus", "pack_max", "pack_min", "sensor"] == th.source_name, 1);
assert(~isempty(th.source), "bms_engine:runJob:thermal", ...
    "pack.thermal.temperature_source '%s' is unknown (stimulus | pack_max | pack_min | sensor)", th.source_name);
th.sense_mask = ones(1, ns * np);   % read by the harness with temp_source 4 only
th.split_k = 17.5 + 273.15;
if th.source_name == "sensor"
    [th.sense_mask, th.split_k] = sensor_cells_of_job(t, ns, np);   % the cells that carry a sensor
end
th = ambient_of_job(th, t);   % the air over the run: a profile, or ambient_c held
if th.model == "network"
    th = network_of_job(th, t, np);
    return
end
th.build = struct("model", "lumped", "paths", zeros(0, 3));
if isfield(t, "intergroup_paths") && ~isempty(t.intergroup_paths)
    th.build.paths = double(t.intergroup_paths);
end
th.paths = th.build.paths;
if isvector(th.paths) && numel(th.paths) == 3
    th.paths = reshape(th.paths, 1, 3);
end
th.paths_ignored = 0;
if np == 1 && ~isempty(th.paths)
    % the generated group of one cell has no port for heat paths between groups (bms_engine.build_harness)
    th.paths_ignored = size(th.paths, 1);
    th.paths = zeros(0, 3);
    th.build.paths = zeros(0, 3);
end
th.intergroup_count = size(th.paths, 1);
end


function [mask, split_k] = sensor_cells_of_job(t, ns, np)
% The temperature source "sensor": the cells that carry a temperature sensor, temperature_cells (rows [k j]; the
% earlier form temperature_cell, one cell, is read too), as a mask over log_t_cells, cell (k, j) at (k - 1) * np + j,
% and the split temperature temperature_split_c in K (default 17.5 degC). The harness gives the DUT the hottest of
% those cells while it is at or above the split, else the coldest: one input for over- and for under-temperature.
if isfield(t, "temperature_cells") && ~isempty(t.temperature_cells)
    cells = reshape(double(t.temperature_cells), [], 2);
elseif isfield(t, "temperature_cell") && numel(t.temperature_cell) == 2
    cells = reshape(double(t.temperature_cell), 1, 2);
else
    error("bms_engine:runJob:thermal", "pack.thermal.temperature_source 'sensor' needs temperature_cells (rows [k, j])");
end
ok = all(cells(:) == round(cells(:))) && all(cells(:, 1) >= 1 & cells(:, 1) <= ns) && all(cells(:, 2) >= 1 & cells(:, 2) <= np);
assert(ok, "bms_engine:runJob:thermal", "pack.thermal.temperature_cells must be cells of the %dS%dP pack", ns, np);
mask = zeros(1, ns * np);
mask((cells(:, 1) - 1) * np + cells(:, 2)) = 1;
split_c = 17.5;
if isfield(t, "temperature_split_c") && ~isempty(t.temperature_split_c)
    split_c = double(t.temperature_split_c);
    assert(isscalar(split_c) && isfinite(split_c), "bms_engine:runJob:thermal", "pack.thermal.temperature_split_c must be a number");
end
split_k = split_c + 273.15;
end


function th = ambient_of_job(th, t)
% The air over the run: ambient_profile {t, c} (s and degC; linear between the points, held after the last), else
% ambient_c held. th.ambient_ts is the timeseries of the harness variable ambient_ts (K), th.ambient_t and
% th.ambient_cs the points (for plant.csv) and th.ambient_c the air at t = 0.
tt = 0;
cc = th.ambient_c;
if isfield(t, "ambient_profile") && ~isempty(t.ambient_profile)
    prof = t.ambient_profile;
    assert(isstruct(prof) && isfield(prof, "t") && isfield(prof, "c"), "bms_engine:runJob:thermal", ...
        "pack.thermal.ambient_profile must be {t, c}");
    tt = double(prof.t(:));
    cc = double(prof.c(:));
    assert(numel(tt) == numel(cc) && ~isempty(tt) && tt(1) == 0 && all(diff(tt) > 0) && all(isfinite(cc)), ...
        "bms_engine:runJob:thermal", "pack.thermal.ambient_profile needs t from 0 s, increasing, and c of the same length");
    th.ambient_c = cc(1);
end
th.ambient_t = tt;
th.ambient_cs = cc;
if numel(tt) == 1
    th.ambient_ts = timeseries([cc; cc] + 273.15, [0; 1]);   % one value, held
else
    th.ambient_ts = timeseries(cc + 273.15, tt);
end
end


function th = network_of_job(th, t, np)
% The heat paths and the plate of a heat model "network" (a thermal network file of the pack repository): heat_paths,
% rows [k1 j1 k2 j2 r] in the order of the file (bms_engine.build_harness checks the cells and the order), and
% r_plate_k_per_w, the resistance of every cell to the base plate (null or absent: no plate). The resistance the
% library places between neighbours of a group is made 1e9 K/W, so that every path between cells is one of the file.
p = zeros(0, 5);
if isfield(t, "heat_paths") && ~isempty(t.heat_paths)
    p = double(t.heat_paths);
    if isvector(p) && numel(p) == 5
        p = reshape(p, 1, 5);   % one path
    end
end
assert(ismatrix(p) && size(p, 2) == 5 && all(isfinite(p(:))) && all(p(:, 5) > 0), "bms_engine:runJob:thermal", ...
    "pack.thermal.heat_paths must be rows [k1, j1, k2, j2, r] with a positive resistance r in K/W");
th.r_paths = p(:, 5).';
th.r_plate = [];
if isfield(t, "r_plate_k_per_w") && ~isempty(t.r_plate_k_per_w)
    th.r_plate = positive(t, "r_plate_k_per_w");
end
th.r_intercell = 1e9;
th.r_intergroup = 1e9;   % no block of the model "network" reads it
th.build = struct("model", "network", "pairs", p(:, 1:4), "plate", ~isempty(th.r_plate));
th.intergroup_count = nnz(p(:, 1) ~= p(:, 3));
if np == 1 && (~isempty(p) || ~isempty(th.r_plate))
    % the generated group of one cell has no port for heat paths (bms_engine.build_harness): neither the paths nor
    % the plate reach the model
    th.paths_ignored = size(p, 1) + ~isempty(th.r_plate);
    th.r_paths = zeros(1, 0);
    th.r_plate = [];
    th.build = struct("model", "network", "pairs", zeros(0, 4), "plate", false);
    th.intergroup_count = 0;
end
end


function in = set_heat_variables(in, th, ns, np)
% The variables only the harness of a pack with heat paths has (build_harness.m:assign_thermal_defaults sets
% their defaults; contracts/plant_port/1.0/reserved_names.yaml lists them as thermal_variables).
in = sv(in, "cell_thermal_mass", th.mass_j_per_k);
in = sv(in, "cell_r_intercell", th.r_intercell);
in = sv(in, "cell_r_intergroup", th.r_intergroup);
in = sv(in, "ambient_ts", th.ambient_ts);
in = sv(in, "temp_source", th.source);
in = sv(in, "temp_sense_mask", th.sense_mask);
in = sv(in, "temp_split_k", th.split_k);
for k = 1:ns
    in = sv(in, sprintf("pack_r_amb_%d", k), th.r_ambient(k, :));
    in = sv(in, sprintf("pack_temp0_%d", k), (th.initial_c + 273.15) * ones(np, 1));
end
if th.model == "network"
    % the defaults of the harness have the same sizes: one value per pair (one when there is none), one plate value
    r_paths = th.r_paths;
    if isempty(r_paths)
        r_paths = 10;
    end
    r_plate = th.r_plate;
    if isempty(r_plate)
        r_plate = 10;
    end
    in = sv(in, "pack_r_paths", r_paths);
    in = sv(in, "pack_r_plate", r_plate);
end
end


function v = positive(t, name)
assert(isfield(t, name) && ~isempty(t.(name)), "bms_engine:runJob:thermal", "pack.thermal needs %s", name);
v = double(t.(name));
assert(isscalar(v) && isfinite(v) && v > 0, "bms_engine:runJob:thermal", "pack.thermal.%s must be a positive number", name);
end


function in = sv(in, name, value)
% every job value goes to the MODEL workspace, where the harness keeps its defaults
in = in.setVariable(name, value, "Workspace", in.ModelName);
end


function y = hold_profile(t, v, tgrid)
% zero-order-hold resampling of a (t, v) breakpoint profile onto the tick grid; a
% single breakpoint is a constant; values before the first breakpoint hold the first one
t = double(t(:));
v = double(v(:));
assert(numel(t) == numel(v) && ~isempty(t), "profile t and value vectors must be non-empty and equal length");
if isscalar(t)
    y = v * ones(size(tgrid));
    return
end
y = interp1(t, v, tgrid, "previous", "extrap");
y(tgrid < t(1)) = v(1);
end


function p = abs_paths(repo, list)
list = string(list(:)');
p = strings(size(list));
for k = 1:numel(list)
    f = list(k);
    if isempty(regexp(f, "^([A-Za-z]:|/)", "once"))
        f = fullfile(repo, f);
    end
    p(k) = string(f);
end
end


function m = expand_pack(v, ns, np)
if isscalar(v)
    m = v * ones(ns, np);
else
    m = reshape(v, ns, np);
end
end


function d = channels(raw, n)
d = squeeze(raw);
if isvector(d) && n == 1
    d = d(:);
elseif size(d, 2) ~= n && size(d, 1) == n
    d = d.';
end
assert(size(d, 2) == n, "unexpected logged signal dimensions (expected %d channels)", n);
d = double(d);
end


function s = harness_info(h, status)
% The harness a job used (or could not build), for result.json.
s = struct("model", string(h.model), "file", string(h.file), "sidecar", string(h.sidecar), ...
    "dut_key", h.dut_key, "dut_key_sha256", h.dut_key_sha256, "status", string(status), "built", h.built, ...
    "file_sha256", string(h.file_sha256), "cache_dir", string(h.cache.dir), "cache_limit", h.cache.limit, ...
    "evicted", {h.cache.evicted}, "lock_file", string(h.lock_file));
if ~isempty(h.build_s)
    s.build_s = h.build_s;
end
end


function [cls, reason, cline] = classify_error(err, entry)
% error_class and an English one-line error_reason for result.json. The class comes from the
% error identifiers only (the messages may be localised: the demo laptop runs MATLAB in
% Korean); a compiler diagnostic is taken from the compiler's own "file(line): error C1234"
% format. cline is that diagnostic verbatim on one line ("" when there is none).
chain = error_chain(err);
ids = [chain.identifier];
msgs = [chain.message];
dg = first_diagnostic(strjoin(msgs, newline));
cline = "";
if ~isempty(dg)
    cline = dg.verbatim;
end
entry = string(entry);
if isempty(entry) || strlength(entry(1)) == 0
    entry = "bms_dut_step_v2";
end
entry = entry(1);
interface_ids = ["bms_engine:buildHarness:portLayout", "bms_engine:buildHarness:badEntry"];
build_ids = ["Simulink:CustomCode:CustomCodeLibBuildError", "Simulink:CustomCode:CustomCodeLibBuildErrorCause"];
custom = find(startsWith(ids, "Simulink:CustomCode:"), 1);
if any(ids == "bms_engine:buildHarness:missingSource")
    cls = "dut_missing_source";
    reason = "DUT file missing: " + msgs(find(ids == "bms_engine:buildHarness:missingSource", 1));
elseif any(ismember(ids, build_ids))
    cls = "dut_build_failed";
    reason = "DUT build failed: Simulink could not compile the DUT custom code";
    if ~isempty(dg)
        reason = reason + ": " + english_diagnostic(dg);
    else
        reason = reason + " (Simulink:CustomCode:CustomCodeLibBuildError); the compiler output is in error_report";
    end
elseif any(ids == "Simulink:CustomCode:CustomCodeUndefinedFcnFilteredOut")
    cls = "dut_interface";
    reason = "DUT interface: the entry " + entry + " is declared but not defined in the DUT sources " + ...
        "(Simulink:CustomCode:CustomCodeUndefinedFcnFilteredOut)";
elseif any(ids == "Simulink:CustomCode:InvalidFunctionName")
    cls = "dut_interface";
    reason = "DUT interface: Simulink finds no declaration of the entry " + entry + ...
        " in bms_dut_v2.h on the DUT include path (Simulink:CustomCode:InvalidFunctionName)";
elseif any(ismember(ids, interface_ids))
    cls = "dut_interface";
    reason = "DUT interface: " + msgs(find(ismember(ids, interface_ids), 1));
elseif ~isempty(custom)
    if contains(ids(custom), ["Build", "Compil", "Pars"], "IgnoreCase", true)
        cls = "dut_build_failed";
        reason = "DUT build failed: Simulink could not build the DUT custom code (" + ids(custom) + ")";
        if ~isempty(dg)
            reason = reason + ": " + english_diagnostic(dg);
        end
    else
        cls = "dut_interface";
        reason = "DUT interface: Simulink rejected the DUT custom code (" + ids(custom) + ")";
    end
else
    cls = "engine_error";
    m = one_line(msgs(1));
    if strlength(m) > 0 && all(char(m) >= 32 & char(m) <= 126)
        reason = "engine error: " + m;
        if strlength(ids(1)) > 0
            reason = reason + " (" + ids(1) + ")";
        end
    elseif strlength(ids(1)) > 0
        reason = "engine error " + ids(1) + " (the MATLAB message is localised: see error and error_report)";
    else
        reason = "engine error (the MATLAB message is localised: see error and error_report)";
    end
end
reason = one_line(reason);
end


function c = error_chain(err)
% The error and all its causes, depth first.
c = struct("identifier", string(err.identifier), "message", string(err.message));
for k = 1:numel(err.cause)
    c = [c, error_chain(err.cause{k})]; %#ok<AGROW>
end
end


function d = first_diagnostic(txt)
% First compiler or linker error in Simulink's custom-code build output (an error wins over a
% warning, then the earliest): MSVC "file.c(7): fatal error C1083: text", GCC/Clang
% "file.c:7:10: error: text", linker "file.obj : error LNK2019: text". [] when there is none.
txt = string(txt);
pats = struct("kind", {"msvc", "gcc", "link"}, "re", { ...
    "(?<file>[^\s""'<>|:\\/]+\.(?:c|h|cc|cpp|cxx|hpp))\((?<line>\d+)(?:,\d+)?\)\s*:\s*(?<sev>[^:\r\n]*?)\s*(?<code>[A-Z]{1,3}\d{4})\s*:\s*(?<text>[^\r\n]*)", ...
    "(?<file>[^\s""'<>|:\\/]+\.(?:c|h|cc|cpp|cxx|hpp)):(?<line>\d+)(?::\d+)?:\s*(?<sev>fatal error|error|warning):\s*(?<code>)(?<text>[^\r\n]*)", ...
    "(?<file>[^\s""'<>|:\\/]+)\s+:\s*(?<line>)(?<sev>fatal error|error|warning)\s+(?<code>LNK\d{4})\s*:\s*(?<text>[^\r\n]*)"});
d = [];
best_err = false;
best_pos = inf;
for p = pats
    [m, s] = regexp(txt, p.re, "names", "start");
    for k = 1:numel(m)
        is_err = contains(lower(string(m(k).sev)), "error");
        if isempty(d) || (is_err && ~best_err) || (is_err == best_err && s(k) < best_pos)
            d = struct("kind", p.kind, "file", string(m(k).file), "line", string(m(k).line), ...
                "sev", one_line(string(m(k).sev)), "code", string(m(k).code), "text", one_line(string(m(k).text)));
            best_err = is_err;
            best_pos = s(k);
        end
    end
end
if isempty(d)
    return
end
switch d.kind
    case "msvc"
        d.verbatim = d.file + "(" + d.line + "): " + d.sev + " " + d.code + ": " + d.text;
    case "gcc"
        d.verbatim = d.file + ":" + d.line + ": " + d.sev + ": " + d.text;
    otherwise
        d.verbatim = d.file + " : " + d.sev + " " + d.code + ": " + d.text;
end
d.verbatim = one_line(d.verbatim);
end


function s = english_diagnostic(d)
% The diagnostic in English: location, severity and code as the compiler wrote them, a short
% English gist of the code when the compiler's own text is localised, and the ASCII part of
% that text (file names and system messages stay).
text = one_line(regexprep(d.text, "[^ -~]", " "));
text = regexprep(text, "^[\s\.,;:]+|[\s\.,;:]+$", "");
localised = any(char(d.text) > 126);
switch d.kind
    case "msvc"
        s = d.file + "(" + d.line + "): " + d.sev + " " + d.code;
    case "gcc"
        s = d.file + ":" + d.line + ": " + d.sev;
    otherwise
        s = d.file + ": " + d.sev + " " + d.code;
end
gist = diagnostic_gist(d.code);
if strlength(gist) > 0 && (localised || strlength(text) == 0)
    s = s + " (" + gist + ")";
end
if strlength(text) > 0
    s = s + ": " + text;
end
end


function g = diagnostic_gist(code)
switch upper(string(code))
    case "C1083", g = "cannot open include file";
    case "C1189", g = "#error directive";
    case "C1004", g = "unexpected end of file";
    case "C2065", g = "undeclared identifier";
    case {"C2143", "C2059", "C2061", "C2146"}, g = "syntax error";
    case "C2371", g = "redefinition with different types";
    case "C2084", g = "function already has a body";
    case "C2440", g = "cannot convert between types";
    case {"C2660", "C2198"}, g = "wrong number of arguments in a call";
    case "C2220", g = "warning treated as error";
    case {"C2447", "C2449"}, g = "missing function header";
    case "C4013", g = "function undefined, assumed to return int";
    case "C4028", g = "parameter differs from the declaration";
    case "C4029", g = "parameter list differs from the definition";
    case "C4047", g = "different levels of indirection";
    case {"LNK2019", "LNK2001", "LNK1120"}, g = "unresolved external symbol";
    case "LNK2005", g = "symbol already defined";
    case "LNK1104", g = "cannot open file";
    otherwise, g = "";
end
g = string(g);
end


function s = one_line(s)
% One line: hyperlink tags removed, whitespace runs collapsed, at most 400 characters.
s = strip_links(string(s));
s = strtrim(regexprep(s, "\s+", " "));
if strlength(s) > 400
    s = extractBefore(s, 398) + "...";
end
end


function s = strip_links(s)
% MATLAB hyperlinks in messages, <a href="matlab:...">text</a>, become their text.
s = regexprep(string(s), "<a\s+href\s*=\s*(""[^""]*""|'[^']*')[^>]*>(.*?)</a>", "$2");
s = regexprep(s, "</?a(\s[^>]*)?>", "");
end
