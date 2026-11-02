function study = identification_study(data, holdouts, out_dir, opts)
%IDENTIFICATION_STUDY Incremental identification S0..S4: how much data makes the model usable.
%   study = bms_engine.ident.identification_study(data, holdouts, out_dir)
%
%   data (identification set; fields may be missing -> the stage is skipped):
%     datasheet   struct capacity_ah, v_min, v_max, r_ac_ohm           (S0)
%     c10_dis     low-rate discharge record (t, i, v)                   (S1: OCV table)
%     gitt        pulse struct array (see fit_pulses)                   (S2: R0(SOC), S3: + RC)
%     gitt_capacity_ah  optional: capacity of the pulses' SOC axis (fit_pulses CapacityAh;
%                 default: estimated from the SOC steps between pulses)
%     c10_chg     low-rate charge record, optional field rate_c (C-rate   (S4: OCV = mean(chg, dis))
%                 named in the stage text when present, e.g. 0.3)
%   holdouts: validation record(s), never used for fitting. A struct ARRAY whose elements have
%     label (string), t, i, v, soc0 [, capacity_ah]; a scalar struct without a label still works
%     (label defaults to "holdout"). holdouts(1) is the PRIMARY hold-out. Optional metadata
%     (defaults in brackets): id ["H<j>"], primary [j == 1], aged [false], other_temperature
%     [false], direction ["discharge" | "charge" | "mixed", from the sign of the current],
%     record [""] (text naming the source), capacity_ref_source [""], capacity_ref_is_fit
%     [false] (see validate_ecm: the capacity criterion is then not applicable).
%
%   Every stage is validated on every hold-out with the same metrics, so the stages are
%   comparable. study.stages(k) carries the metrics on the primary hold-out (rmse_mv, max_abs_mv,
%   max_error_ends_mv, capacity_error_pct, pass, pass_rmse, pass_max, pass_capacity) and
%   stages(k).holdouts, one element per hold-out (id, label, rmse_mv, max_abs_mv,
%   max_error_ends_mv, capacity_error_pct, capacity_applicable, capacity_na_reason,
%   window_empty, pass, pass_rmse, pass_max, pass_capacity, n_samples, regions = bottom / core /
%   top metrics from validate_ecm). study.holdouts lists id, label, flags, n_samples,
%   duration_s, soc0, capacity reference of every hold-out; study.holdout is the primary one.
%   first_stage_passing refers to the primary hold-out. study.pulse_fit summarises the
%   GITT relaxation fit (capacity of the SOC axis, saturation factor range, SOC shift).
%   opts.PulseFit (struct of fit_pulses name-value options, e.g. SaturationCorrection = false)
%   is for sensitivity runs only.
%
%   Files written into out_dir: study.json, study.csv (primary metrics, one row per stage),
%   study_holdouts.csv (long format: stage, holdout, metrics), study_regions.csv (long format:
%   stage, holdout, region, metrics, C-rate range), study_overlay.png (primary) and
%   study_overlay_<j>.png for the j-th hold-out (j >= 2), and the parameter set of every stage
%   as m50t_S<k>.json (loadable by bms_engine.m50t_cell_params).

arguments
    data struct
    holdouts struct
    out_dir string
    opts.Criteria struct = struct("rmse_mv", 20, "max_abs_mv", 50, "capacity_pct", 3)
    opts.Label string = "M50T"
    opts.PulseFit struct = struct()
end

if ~isfolder(out_dir)
    mkdir(out_dir);
end
holdouts = normalise_holdouts(holdouts);
n_h = numel(holdouts);
stages = {};
params = {};

pulse_fit = struct();

% ---- S0: datasheet only (linear OCV between the cut-offs, scalar R0 from the AC impedance)
ds = data.datasheet;
p0 = struct("stage", "S0", "capacity_ah", ds.capacity_ah, "soc_bp", linspace(0, 1, 21), "has_rc", false);
p0.ocv_v = ds.v_min + (ds.v_max - ds.v_min) * p0.soc_bp;
p0.r0_ohm = ds.r_ac_ohm * ones(size(p0.soc_bp));
stages{end + 1} = struct("stage", "S0", "data_used", "datasheet only: capacity, cut-off voltages, AC impedance", ...
    "model", "linear OCV + scalar R0");
params{end + 1} = p0;

% ---- S1: + C/10 discharge -> OCV(SOC) table and measured capacity
if isfield(data, "c10_dis") && ~isempty(data.c10_dis)
    [soc_bp, ocv_v, cap] = bms_engine.ident.fit_ocv(data.c10_dis);
    p1 = p0;
    p1.stage = "S1";
    p1.soc_bp = soc_bp;
    p1.ocv_v = ocv_v;
    p1.capacity_ah = cap;
    p1.r0_ohm = ds.r_ac_ohm * ones(size(soc_bp));
    stages{end + 1} = struct("stage", "S1", "data_used", "+ one C/10 discharge (25 C)", "model", "OCV(SOC) table + scalar R0");
    params{end + 1} = p1;
end

% ---- S2: + GITT instantaneous drops -> R0(SOC)
if isfield(data, "gitt") && ~isempty(data.gitt)
    pf = opts.PulseFit;
    pf.FitRC = true;
    if isfield(data, "gitt_capacity_ah") && ~isempty(data.gitt_capacity_ah) && ~isfield(pf, "CapacityAh")
        pf.CapacityAh = data.gitt_capacity_ah;
    end
    pf_args = namedargs2cell(pf);
    fp = bms_engine.ident.fit_pulses(data.gitt, pf_args{:});
    shift = fp.soc_rc_bp - fp.soc_bp;               % both sorted ascending; same pulse order for a GITT discharge
    pulse_fit = struct("capacity_ah", fp.capacity_ah, "capacity_source", fp.capacity_source, ...
        "saturation_correction", fp.saturation_correction, "relax_soc_shift", fp.relax_soc_shift, ...
        "n_pulses", fp.n_pulses, "sat_factor_min", min(fp.sat_factor), "sat_factor_max", max(fp.sat_factor), ...
        "soc_shift_min", min(shift), "soc_shift_max", max(shift), ...
        "r0_min_ohm", min(fp.r0_ohm), "r0_max_ohm", max(fp.r0_ohm), ...
        "r1_min_ohm", min(fp.r1_ohm), "r1_max_ohm", max(fp.r1_ohm), "tau1_min_s", min(fp.tau1_s), "tau1_max_s", max(fp.tau1_s), ...
        "relax_rmse_min_mv", min(fp.rmse_relax_mv), "relax_rmse_max_mv", max(fp.rmse_relax_mv), ...
        "soc_bp", fp.soc_bp, "r0_ohm", fp.r0_ohm, "soc_rc_bp", fp.soc_rc_bp, "r1_ohm", fp.r1_ohm, "tau1_s", fp.tau1_s, ...
        "sat_factor", fp.sat_factor, "r1_saturated_ohm", fp.r1_saturated_ohm, "duration_s", fp.duration_s, ...
        "rmse_relax_mv", fp.rmse_relax_mv);
    p2 = params{end};
    p2.stage = "S2";
    p2.r0_ohm = interp1(fp.soc_bp, fp.r0_ohm, p2.soc_bp, "linear", "extrap");
    % The pseudo-OCV of S1 still contains the full DC drop (R0 + polarisation) of the C/10
    % curve. Correcting it with R0 alone while the RC pair is still missing makes a dynamic
    % hold-out WORSE (found on the synthetic cell), so S2 keeps the S1 OCV table and the
    % correction is applied in S3 with the steady-state resistance R0 + R1.
    stages{end + 1} = struct("stage", "S2", "data_used", "+ GITT pulse drops (0.1 s)", "model", "OCV(SOC) + R0(SOC) tables");
    params{end + 1} = p2;

    % ---- S3: + relaxation -> one RC pair
    if all(~isnan(fp.r1_ohm))
        p3 = p2;
        p3.stage = "S3";
        p3.has_rc = true;
        % R1 and tau1 belong to the relaxation SOC (after the pulse charge), R0 to the onset SOC
        p3.r1_ohm = interp1(fp.soc_rc_bp, fp.r1_ohm, p3.soc_bp, "linear", "extrap");
        p3.tau1_s = interp1(fp.soc_rc_bp, fp.tau1_s, p3.soc_bp, "linear", "extrap");
        if isfield(data, "c10_dis") && ~isempty(data.c10_dis)
            r_dc = mean(p3.r0_ohm + p3.r1_ohm);        % steady-state resistance at C/10
            [~, ocv_v, ~] = bms_engine.ident.fit_ocv(data.c10_dis, R0Correction = r_dc);
            p3.ocv_v = ocv_v;
        end
        stages{end + 1} = struct("stage", "S3", "data_used", "+ GITT relaxation (first 10 min of each rest)", ...
            "model", "OCV(SOC) + R0(SOC) + 1 RC pair (R1, tau1)(SOC)");
        params{end + 1} = p3;
    end
end

% ---- S4: + C/10 charge -> OCV = mean(charge, discharge), capacity = mean
if isfield(data, "c10_chg") && ~isempty(data.c10_chg) && isfield(data, "c10_dis") && ~isempty(data.c10_dis)
    p4 = params{end};
    p4.stage = "S4";
    r_dc = mean(p4.r0_ohm);
    if isfield(p4, "has_rc") && p4.has_rc
        r_dc = mean(p4.r0_ohm + p4.r1_ohm);
    end
    [~, ocv_v, cap] = bms_engine.ident.fit_ocv(data.c10_dis, R0Correction = r_dc, ChargeRecord = data.c10_chg);
    p4.ocv_v = ocv_v;
    p4.capacity_ah = cap;
    % the charge record may carry its C-rate (e.g. the 0.3C CC-CV charge of the Imperial GITT
    % files, rate_c = 0.3); the stage text then names it instead of the default C/10 charge
    chg_text = "+ C/10 charge (hysteresis averaged)";
    if isfield(data.c10_chg, "rate_c") && ~isempty(data.c10_chg.rate_c)
        chg_text = sprintf("+ %gC CC-CV charge (IR-corrected), hysteresis averaged", data.c10_chg.rate_c);
    end
    stages{end + 1} = struct("stage", "S4", "data_used", chg_text, "model", "charge/discharge-averaged OCV");
    params{end + 1} = p4;
end

% ---- validate every stage on every hold-out (holdouts(1) is the primary one)
n_s = numel(params);
metrics = cell(n_s, n_h);
for k = 1:n_s
    for j = 1:n_h
        metrics{k, j} = bms_engine.ident.validate_ecm(params{k}, holdouts(j), Criteria = opts.Criteria);
    end
end

rows = struct([]);
long_rows = struct([]);
region_rows = struct([]);
first_pass = "";
for k = 1:n_s
    st = stages{k};
    m = metrics{k, 1};
    r = struct("stage", st.stage, "data_used", st.data_used, "model", st.model, ...
        "rmse_mv", m.rmse_mv, "max_abs_mv", m.max_abs_mv, "max_error_ends_mv", m.max_error_ends_mv, ...
        "capacity_error_pct", m.capacity_error_pct, "capacity_applicable", m.capacity_applicable, ...
        "capacity_ah", params{k}.capacity_ah, ...
        "pass", m.pass, "pass_rmse", m.pass_rmse, "pass_max", m.pass_max, "pass_capacity", m.pass_capacity);
    per_h = struct([]);
    for j = 1:n_h
        mj = metrics{k, j};
        hj = holdouts(j);
        h = struct("id", hj.id, "label", hj.label, "rmse_mv", mj.rmse_mv, "max_abs_mv", mj.max_abs_mv, ...
            "max_error_ends_mv", mj.max_error_ends_mv, "capacity_error_pct", mj.capacity_error_pct, ...
            "capacity_applicable", mj.capacity_applicable, "capacity_na_reason", mj.capacity_na_reason, ...
            "window_empty", mj.window_empty, "pass", mj.pass, "pass_rmse", mj.pass_rmse, "pass_max", mj.pass_max, ...
            "pass_capacity", mj.pass_capacity, "n_samples", mj.n_samples, "regions", mj.regions);
        per_h = [per_h, h]; %#ok<AGROW>
        long_rows = [long_rows, struct("stage", string(st.stage), "holdout_id", hj.id, "holdout", hj.label, "rmse_mv", mj.rmse_mv, ...
            "max_abs_mv", mj.max_abs_mv, "max_error_ends_mv", mj.max_error_ends_mv, ...
            "capacity_error_pct", mj.capacity_error_pct, "capacity_applicable", mj.capacity_applicable, ...
            "window_empty", mj.window_empty, "pass_rmse", mj.pass_rmse, "pass_max", mj.pass_max, ...
            "pass_capacity", mj.pass_capacity, "pass", mj.pass, "n_samples", mj.n_samples, ...
            "primary", hj.primary, "aged", hj.aged, "other_temperature", hj.other_temperature, "direction", hj.direction)]; %#ok<AGROW>
        for g = mj.regions
            region_rows = [region_rows, struct("stage", string(st.stage), "holdout_id", hj.id, "holdout", hj.label, ...
                "region", g.region, "soc_lo", g.soc_lo, "soc_hi", g.soc_hi, "n_samples", g.n_samples, "duration_s", g.duration_s, ...
                "rmse_mv", g.rmse_mv, "max_abs_mv", g.max_abs_mv, "soc_at_max", g.soc_at_max, "t_at_max_s", g.t_at_max_s, "c_rate_min", g.c_rate_min, "c_rate_max", g.c_rate_max, ...
                "pass_rmse", g.pass_rmse, "pass_max", g.pass_max, "pass", g.pass, ...
                "capacity_applicable", mj.capacity_applicable, "pass_capacity", mj.pass_capacity, ...
                "primary", hj.primary, "aged", hj.aged, "other_temperature", hj.other_temperature, "direction", hj.direction)]; %#ok<AGROW>
        end
    end
    r.holdouts = per_h;
    rows = [rows, r]; %#ok<AGROW>
    if first_pass == "" && m.pass
        first_pass = string(st.stage);
    end
    write_params(fullfile(out_dir, sprintf("m50t_%s.json", lower(st.stage))), params{k}, st, opts.Label);
end

% ---- overlay plots: one figure per hold-out
stage_names = strings(1, n_s);
for k = 1:n_s
    stage_names(k) = string(stages{k}.stage);
end
for j = 1:n_h
    if j == 1
        file = fullfile(out_dir, "study_overlay.png");
    else
        file = fullfile(out_dir, sprintf("study_overlay_%d.png", j));
    end
    plot_overlay(holdouts(j), metrics(:, j), stage_names, opts.Criteria, opts.Label, file);
end

% ---- hold-out summaries
hsum = struct([]);
for j = 1:n_h
    h = holdouts(j);
    hsum = [hsum, struct("id", h.id, "label", h.label, "record", h.record, "n_samples", numel(h.t), "duration_s", h.t(end) - h.t(1), ...
        "soc0", h.soc0, "capacity_ref_ah", h.capacity_ah, "capacity_ref_source", h.capacity_ref_source, ...
        "capacity_ref_is_fit", h.capacity_ref_is_fit, "primary", h.primary, "aged", h.aged, ...
        "other_temperature", h.other_temperature, "direction", h.direction, ...
        "i_min_a", min(h.i), "i_max_a", max(h.i), "v_min", min(h.v), "v_max", max(h.v))]; %#ok<AGROW>
end

study = struct("label", opts.Label, "criteria", opts.Criteria, "holdout", hsum(1), "holdouts", hsum, ...
    "stages", rows, "first_stage_passing", first_pass, "pulse_fit", pulse_fit, ...
    "regions_definition", "bottom: model SOC < 0.10, core: 0.10 <= SOC <= 0.90, top: SOC > 0.90 (same thresholds per region)", ...
    "created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")));
fid = fopen(fullfile(out_dir, "study.json"), "w", "n", "UTF-8");
fwrite(fid, jsonencode(study, "PrettyPrint", true), "char");
fclose(fid);
writetable(struct2table(rmfield(rows, "holdouts")), fullfile(out_dir, "study.csv"));
writetable(struct2table(long_rows), fullfile(out_dir, "study_holdouts.csv"));
writetable(struct2table(region_rows), fullfile(out_dir, "study_regions.csv"));
fprintf("[bms_engine] identification study %s: %d stages x %d hold-outs, first passing stage (primary %s): %s -> %s\n", ...
    opts.Label, numel(rows), n_h, holdouts(1).label, first_pass, out_dir);
end


function holdouts = normalise_holdouts(holdouts)
%NORMALISE_HOLDOUTS Row struct array with a non-empty string label on every element.
holdouts = holdouts(:)';
for j = 1:numel(holdouts)
    has_label = isfield(holdouts, "label") && ~isempty(holdouts(j).label) && strlength(string(holdouts(j).label)) > 0;
    if has_label
        holdouts(j).label = string(holdouts(j).label);
    elseif j == 1
        holdouts(j).label = "holdout";
    else
        holdouts(j).label = sprintf("holdout_%d", j);
    end
    for f = ["t", "i", "v", "soc0"]
        assert(isfield(holdouts, f) && ~isempty(holdouts(j).(f)), ...
            "identification_study: hold-out %d (%s) lacks field %s", j, holdouts(j).label, f);
    end
    holdouts(j).t = holdouts(j).t(:);
    holdouts(j).i = holdouts(j).i(:);
    holdouts(j).v = holdouts(j).v(:);
    i = holdouts(j).i;
    if all(i <= 0.05)
        dir_default = "discharge";
    elseif all(i >= -0.05)
        dir_default = "charge";
    else
        dir_default = "mixed";
    end
    defaults = {"id", sprintf("H%d", j); "primary", j == 1; "aged", false; "other_temperature", false; ...
        "direction", dir_default; "record", ""; "capacity_ah", NaN; "capacity_ref_source", ""; "capacity_ref_is_fit", false};
    for d = 1:size(defaults, 1)
        f = defaults{d, 1};
        if ~isfield(holdouts, f) || isempty(holdouts(j).(f))
            holdouts(j).(f) = defaults{d, 2};
        end
    end
    for f = ["id", "direction", "record", "capacity_ref_source"]
        holdouts(j).(f) = string(holdouts(j).(f));
    end
end
end


function plot_overlay(holdout, ms, stage_names, criteria, label, file)
%PLOT_OVERLAY Measured vs simulated voltage of every stage on one hold-out, plus the error.
fig = figure("Visible", "off", "Color", "white", "Position", [100 100 1000 620]);
try
    fig.Theme = "light";     % R2025a+ figure themes: keep the export readable on paper (batch may default to dark)
catch
end
tiledlayout(fig, 2, 1, "TileSpacing", "compact");
ax1 = nexttile;
plot(ax1, holdout.t, holdout.v, "k", "LineWidth", 1.4, "DisplayName", "measured (" + holdout.label + ")");
hold(ax1, "on");
ax2 = nexttile;
hold(ax2, "on");
% one fixed colour per stage, identical in both panels (the measured trace is black)
cols = stage_colours(numel(ms));
for k = 1:numel(ms)
    m = ms{k};
    plot(ax1, holdout.t, m.v_sim, "LineWidth", 1.0, "Color", cols(k, :), "DisplayName", sprintf("%s (RMSE %.1f mV)", stage_names(k), m.rmse_mv));
    plot(ax2, holdout.t, (m.v_sim - holdout.v) * 1e3, "LineWidth", 1.0, "Color", cols(k, :), "DisplayName", stage_names(k));
end
ylabel(ax1, "V");
title(ax1, label + " identification stages on hold-out '" + holdout.label + "'");
legend(ax1, "Location", "best", "FontSize", 7);
grid(ax1, "on");
ylabel(ax2, "error [mV]");
xlabel(ax2, "time [s]");
yline(ax2, criteria.max_abs_mv, "--r", "max criterion", "HandleVisibility", "off");
yline(ax2, -criteria.max_abs_mv, "--r", "HandleVisibility", "off");
legend(ax2, "Location", "best", "FontSize", 7);
grid(ax2, "on");
exportgraphics(fig, file, "Resolution", 130);
close(fig);
end


function cols = stage_colours(n)
% fixed categorical colours S0..S4 (then repeated); the same order in every overlay and panel
base = [0.55 0.55 0.55; 0.90 0.62 0.00; 0.80 0.47 0.74; 0.00 0.45 0.70; 0.84 0.37 0.00; 0.00 0.62 0.45];
cols = base(mod((1:n) - 1, size(base, 1)) + 1, :);
end


function write_params(file, p, st, label)
% The Simscape Battery cell needs STRICTLY increasing SOC and temperature breakpoints and
% tables of size numel(soc_bp) x numel(temp_bp_k). Only 25 C data is identified, so the
% identified column is replicated on a 0/25/45 C axis; the temperature axis is NOT identified.
temp_bp_k = [273.15 298.15 318.15];
n_t = numel(temp_bp_k);
c = struct("stage", string(p.stage), "source", sprintf("identification study (%s), %s", label, st.data_used), ...
    "capacity_ah", p.capacity_ah, "soc_bp", p.soc_bp(:)', "temp_bp_k", temp_bp_k, ...
    "ocv_v", repmat(p.ocv_v(:), 1, n_t), "r0_ohm", repmat(p.r0_ohm(:), 1, n_t), "v_range_v", [0 inf], ...
    "has_rc", isfield(p, "has_rc") && p.has_rc, ...
    "notes", string(st.model) + ". Temperature axis NOT identified: 25 C data only, the identified 25 C column is replicated at 0 C and 45 C so that the breakpoints are strictly increasing. v_range_v upper bound Inf is stored as null (m50t_cell_params restores Inf).");
if c.has_rc
    c.r1_ohm = p.r1_ohm(:)';
    c.tau1_s = p.tau1_s(:)';
end
fid = fopen(file, "w", "n", "UTF-8");
fwrite(fid, jsonencode(c, "PrettyPrint", true), "char");
fclose(fid);
end
