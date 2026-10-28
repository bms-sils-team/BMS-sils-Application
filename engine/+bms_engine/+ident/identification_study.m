function study = identification_study(data, holdout, out_dir, opts)
%IDENTIFICATION_STUDY Incremental identification S0..S4: how much data makes the model usable.
%   study = bms_engine.ident.identification_study(data, holdout, out_dir)
%
%   data (identification set; fields may be missing -> the stage is skipped):
%     datasheet   struct capacity_ah, v_min, v_max, r_ac_ohm           (S0)
%     c10_dis     low-rate discharge record (t, i, v)                   (S1: OCV table)
%     gitt        pulse struct array (see fit_pulses)                   (S2: R0(SOC), S3: + RC)
%     c10_chg     low-rate charge record                                (S4: OCV = mean(chg, dis))
%   holdout: validation record (t, i, v, soc0 [, capacity_ah]) - never used for fitting.
%
%   Every stage is validated on the SAME hold-out with the same metrics, so the stages are
%   comparable; the first stage that meets the acceptance criteria is reported. Writes
%   study.json, study.csv and an overlay plot into out_dir, and the parameter set of every
%   stage as m50t_S<k>.json (loadable by bms_engine.m50t_cell_params).

arguments
    data struct
    holdout struct
    out_dir string
    opts.Criteria struct = struct("rmse_mv", 20, "max_abs_mv", 50, "capacity_pct", 3)
    opts.Label string = "M50T"
end

if ~isfolder(out_dir)
    mkdir(out_dir);
end
stages = {};
params = {};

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
    fp = bms_engine.ident.fit_pulses(data.gitt, FitRC = true);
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
        p3.r1_ohm = interp1(fp.soc_bp, fp.r1_ohm, p3.soc_bp, "linear", "extrap");
        p3.tau1_s = interp1(fp.soc_bp, fp.tau1_s, p3.soc_bp, "linear", "extrap");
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
    stages{end + 1} = struct("stage", "S4", "data_used", "+ C/10 charge (hysteresis averaged)", "model", "charge/discharge-averaged OCV");
    params{end + 1} = p4;
end

% ---- validate every stage on the same hold-out
rows = struct([]);
first_pass = "";
fig = figure("Visible", "off", "Color", "white", "Position", [100 100 1000 620]);
try
    fig.Theme = "light";     % R2025a+ figure themes: keep the export readable on paper (batch may default to dark)
catch
end
tiledlayout(2, 1, "TileSpacing", "compact");
ax1 = nexttile;
plot(ax1, holdout.t, holdout.v, "k", "LineWidth", 1.4, "DisplayName", "measured (hold-out)");
hold(ax1, "on");
ax2 = nexttile;
hold(ax2, "on");
for k = 1:numel(params)
    m = bms_engine.ident.validate_ecm(params{k}, holdout, Criteria = opts.Criteria);
    st = stages{k};
    r = struct("stage", st.stage, "data_used", st.data_used, "model", st.model, ...
        "rmse_mv", m.rmse_mv, "max_abs_mv", m.max_abs_mv, "max_error_ends_mv", m.max_error_ends_mv, ...
        "capacity_error_pct", m.capacity_error_pct, "capacity_ah", params{k}.capacity_ah, ...
        "pass", m.pass, "pass_rmse", m.pass_rmse, "pass_max", m.pass_max, "pass_capacity", m.pass_capacity);
    rows = [rows, r]; %#ok<AGROW>
    if first_pass == "" && m.pass
        first_pass = string(st.stage);
    end
    plot(ax1, holdout.t, m.v_sim, "LineWidth", 1.0, "DisplayName", sprintf("%s (RMSE %.1f mV)", st.stage, m.rmse_mv));
    plot(ax2, holdout.t, (m.v_sim - holdout.v(:)) * 1e3, "LineWidth", 1.0, "DisplayName", st.stage);
    write_params(fullfile(out_dir, sprintf("m50t_%s.json", lower(st.stage))), params{k}, st, opts.Label);
end
ylabel(ax1, "V");
title(ax1, opts.Label + " identification stages on the hold-out record");
legend(ax1, "Location", "best", "FontSize", 7);
grid(ax1, "on");
ylabel(ax2, "error [mV]");
xlabel(ax2, "time [s]");
yline(ax2, opts.Criteria.max_abs_mv, "--r", "max criterion");
yline(ax2, -opts.Criteria.max_abs_mv, "--r");
legend(ax2, "Location", "best", "FontSize", 7);
grid(ax2, "on");
exportgraphics(fig, fullfile(out_dir, "study_overlay.png"), "Resolution", 130);
close(fig);

study = struct("label", opts.Label, "criteria", opts.Criteria, "holdout", struct("n_samples", numel(holdout.t), ...
    "duration_s", holdout.t(end) - holdout.t(1), "soc0", holdout.soc0), "stages", rows, "first_stage_passing", first_pass, ...
    "created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")));
fid = fopen(fullfile(out_dir, "study.json"), "w", "n", "UTF-8");
fwrite(fid, jsonencode(study, "PrettyPrint", true), "char");
fclose(fid);
writetable(struct2table(rows), fullfile(out_dir, "study.csv"));
fprintf("[bms_engine] identification study %s: %d stages, first passing stage: %s -> %s\n", ...
    opts.Label, numel(rows), first_pass, out_dir);
end


function write_params(file, p, st, label)
c = struct("stage", string(p.stage), "source", sprintf("identification study (%s), %s", label, st.data_used), ...
    "capacity_ah", p.capacity_ah, "soc_bp", p.soc_bp(:)', "temp_bp_k", [298.15 298.15], ...
    "ocv_v", [p.ocv_v(:), p.ocv_v(:)], "r0_ohm", [p.r0_ohm(:), p.r0_ohm(:)], "v_range_v", [0 inf], ...
    "has_rc", isfield(p, "has_rc") && p.has_rc, "notes", st.model);
if c.has_rc
    c.r1_ohm = p.r1_ohm(:)';
    c.tau1_s = p.tau1_s(:)';
end
fid = fopen(file, "w", "n", "UTF-8");
fwrite(fid, jsonencode(c, "PrettyPrint", true), "char");
fclose(fid);
end
