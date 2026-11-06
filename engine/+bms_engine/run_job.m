function result = run_job(job_file, out_dir)
%RUN_JOB Run one Tier B (closed-loop) job and export signals for the Python oracle.
%   result = bms_engine.run_job("job.json", "runs/RUN-xxx")
%
%   MATLAB never judges: this function simulates, logs what the DUT saw and did, and
%   writes signals.csv (tick grid), plant.csv (continuous), result.json (engine facts).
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
%     dut{sources[], include_dirs[], entry, params{thresholds[12], delays[12]}},
%     stimulus{ts_s, stop_time_s, mode "plant"|"synthetic",
%              request{t[], i_a[]} (plant mode, +charge),
%              synthetic{t[], vmax[], vmin[], i[], temp[]} (synthetic mode)},
%     faults[]{signal vmax|vmin|i|temp, type offset|frozen|nan_dropout|quantize|noise,
%              t0_s, t1_s, value, step, sigma, seed}
%
%   result.json warnings: a JSON array of sentences (present only when there is one), e.g.
%   when pack.initial_hysteresis_state is given for a stage without a hysteresis model
%   (then also pack_initial_hysteresis_state_ignored = true).

t_wall = tic;
repo = bms_engine.repo_root();
job = jsondecode(fileread(job_file));
if ~isfolder(out_dir)
    mkdir(out_dir);
end
result = struct("job_id", string(job.id), "engine_status", "error", "error", "");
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
    h = bms_engine.build_harness(ns, np, dut);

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
    % (the plant itself stays at the fixed pack temperature: no thermal model, decision 2)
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

    % ---- simulate
    t_sim = tic;
    out = sim(in);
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
    writetable(P, fullfile(out_dir, "plant.csv"));

    if want_cov
        result.coverage = export_coverage(out, dut, out_dir);
    end

    result.engine_status = "ok";
    result.model = string(h.model);
    result.model_file = string(h.file);
    result.model_sha256 = bms_engine.sha256_files(h.file);
    result.harness_built = h.built;
    result.dut = struct("entry", dut.entry, "sources", dut.sources, "sources_sha256", bms_engine.sha256_files(dut.sources));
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
catch err
    result.engine_status = "error";
    result.error = string(err.message);
    result.error_identifier = string(err.identifier);
    result.error_report = string(getReport(err, "extended", "hyperlinks", "off"));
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
    fprintf(2, "[bms_engine] run_job %s FAILED: %s\n%s\n", string(job.id), result.error, result.error_report);
else
    fprintf("[bms_engine] run_job %s ok: %d ticks, sim %.1f s, total %.1f s -> %s\n", ...
        string(job.id), result.ticks, result.sim_wall_s, result.wall_s, out_dir);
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
