function study = identification_study(data, holdouts, out_dir, opts)
%IDENTIFICATION_STUDY Incremental identification S0..S7: how much data makes the model usable.
%   study = bms_engine.ident.identification_study(data, holdouts, out_dir)
%
%   data (identification set; fields may be missing -> the stage is skipped):
%     datasheet   struct capacity_ah, v_min, v_max, r_ac_ohm           (S0)
%     c10_dis     low-rate discharge record (t, i, v)                   (S1: OCV table)
%     gitt        pulse struct array (see fit_pulses)                   (S2: R0(SOC), S3: + RC,
%                                                                        S5: + second RC pair)
%     gitt_capacity_ah  optional: capacity of the pulses' SOC axis (fit_pulses CapacityAh;
%                 default: estimated from the SOC steps between pulses)
%     c10_chg     low-rate charge record, optional field rate_c (C-rate   (S4: OCV = mean(chg, dis);
%                 named in the stage text when present, e.g. 0.3)           S6: hysteresis)
%     c10_dis.h0, c10_chg.h0  optional hysteresis state at the start of the record, from its
%                 history (defaults: +1 for the discharge, which starts at SOC 1 after the
%                 CC-CV charge; -1 for the charge, which starts after a discharge to the
%                 cut-off); c10_dis.h0_basis / c10_chg.h0_basis optional text
%   Stages: S0 datasheet; S1 + C/10 OCV and capacity; S2 + R0(SOC) from the pulse steps;
%   S3 = S2 + one RC pair (first 600 s of each rest), OCV corrected with mean(R0 + R1) at
%   C/10; S4 = S3 with the charge/discharge-averaged OCV; S5 = S3 structure with TWO RC
%   pairs (two exponentials over the whole rest, tau2 > 3 tau1, fit_pulses two_rc), OCV
%   corrected with mean(R0 + R1 + R2) at C/10; S6 = S5 dynamics (R0, both RC pairs, capacity)
%   + the one-state OCV hysteresis of Simscape Battery (HysteresisModel oneStateModel, the
%   instantaneous term 0 so that a parallel group can run it): centre OCV(SOC), Mmax(SOC)
%   and the scalar rate fitted by fit_hysteresis on the C/10 discharge and the c10_chg charge
%   only (IR/RC corrected with the S5 dynamics), never on a hold-out; S7 (added 2026-11-30) =
%   the structure and the records of S5 (capacity, SOC grid, R0, two RC pairs, no hysteresis)
%   by two changed rules, the pair that a rule fixed in advance selected from eight candidates
%   on cell-level data (bms_engine.ident.run_rule_candidates): RC rule "tau_pulse" (the
%   two-exponential fit of S5 with tau2 bounded by the duration of the pulse before the rest)
%   and OCV rule "rest" (the C/10 curve shifted by D(SOC) onto the rested voltages at the end
%   of the GITT rests and before the first pulse, bms_engine.ident.fit_ocv_rest). S7 is built
%   by bms_engine.ident.rule_params, the same call that builds the candidate ("tau_pulse",
%   "rest"), so there is one definition of the two rules. It does not build on S6: there is
%   no hysteresis on top of S7.
%   Low-SOC handling (method change of 2026-11-02, every stage): SOC breakpoints refined
%   below 0.2 (opts.SocBreakpoints, default 0:0.025:0.2 then 0.05 steps); pulses shorter than
%   90 % of the nominal duration do not enter the RC fits (their R0 is kept); RC values
%   below the lowest relaxation SOC of a used pulse are held flat (no linear extrapolation;
%   above the highest one the extrapolation stays linear).
%   holdouts: validation record(s), never used for fitting. A struct ARRAY whose elements have
%     label (string), t, i, v, soc0 [, capacity_ah]; a scalar struct without a label still works
%     (label defaults to "holdout"). holdouts(1) is the PRIMARY hold-out. Optional metadata
%     (defaults in brackets): id ["H<j>"], primary [j == 1], aged [false], other_temperature
%     [false], h0 [+1, or -1 when direction is "charge"] (hysteresis state at t(1) from the
%     record's history: +1 after a charge, -1 after a discharge; used by stages with a
%     hysteresis model only), h0_basis [""], cell_type_uncertain [false] (rule 4: the data does not clearly identify an
%     M50T; reported, not counted in the validity map), direction ["discharge" | "charge" |
%     "mixed", from the sign of the current], record [""] (text naming the source),
%     capacity_ref_source [""], capacity_ref_is_fit [false] (see validate_ecm: the capacity
%     criterion is then not applicable).
%
%   Every stage is validated on every hold-out with the same metrics, so the stages are
%   comparable. study.stages(k) carries the metrics on the primary hold-out (rmse_mv, max_abs_mv,
%   max_error_ends_mv, capacity_error_pct, pass, pass_rmse, pass_max, pass_capacity) and
%   stages(k).holdouts, one element per hold-out (id, label, rmse_mv, max_abs_mv,
%   max_error_ends_mv, capacity_error_pct, capacity_applicable, capacity_na_reason,
%   window_empty, pass, pass_rmse, pass_max, pass_capacity, n_samples, regions = bottom / core /
%   top metrics from validate_ecm, bins = SOC-bin metrics of width 0.1 from validate_ecm).
%   study.holdouts lists id, label, flags, n_samples, duration_s, soc0, capacity reference of
%   every hold-out; study.holdout is the primary one. first_stage_passing refers to the
%   primary hold-out. study.pulse_fit summarises the GITT relaxation fits (capacity of the SOC
%   axis, saturation factor range, SOC shift, excluded short pulses, two-pair ranges);
%   study.hysteresis is the S6 fit (fit_hysteresis output, rate scan as two vectors);
%   study.s7 is what S7 was built from (the two rules in words, per pulse the relaxation SOC,
%   R, tau, saturation factor, fit residual, pulse duration and rested voltage, their ranges,
%   n_tau2_at_pulse = the used pulses whose tau2 is at 99 % of the pulse duration or above,
%   the anchors of the OCV table with D at each, and the table rules that acted); an empty
%   struct when S7 was not attempted (no S5 or no low-rate discharge). When a check of the
%   identification functions stops S7 on the data (an error bms_engine:ident:*, e.g. fewer
%   than two usable pulses, a table that is not finite and positive, a rest without the SOC
%   of the rest), the study goes on without S7: study.s7 then holds only skipped_reason (the
%   message and its identifier), which is also printed. Any other error stops the study.
%   opts.PulseFit (struct of fit_pulses name-value options, e.g. SaturationCorrection = false)
%   is for sensitivity runs only; S2 and S7 set FitRC = true in their copy of it (both need
%   the RC fits). opts.Source: citation text written into every parameter file's source field
%   (authors, record titles, DOIs, licences of the datasets used).
%
%   Files written into out_dir: study.json, study.csv (primary metrics, one row per stage),
%   study_holdouts.csv (long format: stage, holdout, metrics), study_regions.csv (long format:
%   stage, holdout, region, metrics, C-rate range), study_bins.csv (long format: stage,
%   holdout, SOC bin, duration, RMSE, max, C-rate range, pass, hold-out flags),
%   study_overlay.png (primary) and study_overlay_<j>.png for the j-th hold-out (j >= 2), and
%   the parameter set of every stage as m50t_s<k>.json (plant file contract v2 without the
%   validity and identified_from fields, which run_m50t_study adds).

arguments
    data struct
    holdouts struct
    out_dir string
    opts.Criteria struct = struct("rmse_mv", 20, "max_abs_mv", 50, "capacity_pct", 3)
    opts.Label string = "M50T"
    opts.PulseFit struct = struct()
    opts.SocBreakpoints (1, :) double = [0:0.025:0.2, 0.25:0.05:1]
    opts.Source string = ""
end
assert(abs(opts.SocBreakpoints(1)) < 1e-12 && abs(opts.SocBreakpoints(end) - 1) < 1e-12 && all(diff(opts.SocBreakpoints) > 0), ...
    "bms_engine:ident:socBreakpoints", "identification_study: SocBreakpoints must increase strictly from 0 to 1");
soc_grid = opts.SocBreakpoints;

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
p0 = struct("stage", "S0", "capacity_ah", ds.capacity_ah, "soc_bp", soc_grid, "has_rc", false, "n_rc", 0);
p0.ocv_v = ds.v_min + (ds.v_max - ds.v_min) * p0.soc_bp;
p0.r0_ohm = ds.r_ac_ohm * ones(size(p0.soc_bp));
stages{end + 1} = struct("stage", "S0", "data_used", "datasheet only: capacity, cut-off voltages, AC impedance", ...
    "model", "linear OCV + scalar R0");
params{end + 1} = p0;
p3 = [];

% ---- S1: + C/10 discharge -> OCV(SOC) table and measured capacity
if isfield(data, "c10_dis") && ~isempty(data.c10_dis)
    [soc_bp, ocv_v, cap] = bms_engine.ident.fit_ocv(data.c10_dis, SocBreakpoints = soc_grid);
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
    u = fp.rc_used;
    tw = fp.two_rc;
    pulse_fit = struct("capacity_ah", fp.capacity_ah, "capacity_source", fp.capacity_source, ...
        "saturation_correction", fp.saturation_correction, "relax_soc_shift", fp.relax_soc_shift, ...
        "n_pulses", fp.n_pulses, "n_rc_excluded", fp.n_rc_excluded, "nominal_duration_s", fp.nominal_duration_s, ...
        "min_duration_fraction", fp.min_duration_fraction, "soc_rc_lowest_used", fp.soc_rc_lowest_used, ...
        "sat_factor_min", min(fp.sat_factor(u)), "sat_factor_max", max(fp.sat_factor(u)), ...
        "soc_shift_min", min(shift), "soc_shift_max", max(shift), ...
        "r0_min_ohm", min(fp.r0_ohm), "r0_max_ohm", max(fp.r0_ohm), ...
        "r1_min_ohm", min(fp.r1_ohm(u)), "r1_max_ohm", max(fp.r1_ohm(u)), "tau1_min_s", min(fp.tau1_s(u)), "tau1_max_s", max(fp.tau1_s(u)), ...
        "relax_rmse_min_mv", min(fp.rmse_relax_mv(u)), "relax_rmse_max_mv", max(fp.rmse_relax_mv(u)), ...
        "soc_bp", fp.soc_bp, "r0_ohm", fp.r0_ohm, "soc_rc_bp", fp.soc_rc_bp, "rc_used", fp.rc_used, "r1_ohm", fp.r1_ohm, "tau1_s", fp.tau1_s, ...
        "sat_factor", fp.sat_factor, "r1_saturated_ohm", fp.r1_saturated_ohm, "duration_s", fp.duration_s, ...
        "rmse_relax_mv", fp.rmse_relax_mv, "two_rc", tw);
    if tw.fitted && any(u)
        pulse_fit.two_rc_r1_range_ohm = [min(tw.r_ohm(1, u)), max(tw.r_ohm(1, u))];
        pulse_fit.two_rc_r2_range_ohm = [min(tw.r_ohm(2, u)), max(tw.r_ohm(2, u))];
        pulse_fit.two_rc_tau1_range_s = [min(tw.tau_s(1, u)), max(tw.tau_s(1, u))];
        pulse_fit.two_rc_tau2_range_s = [min(tw.tau_s(2, u)), max(tw.tau_s(2, u))];
        pulse_fit.two_rc_rmse_range_mv = [min(tw.rmse_relax_mv(u)), max(tw.rmse_relax_mv(u))];
    end
    p2 = params{end};
    p2.stage = "S2";
    p2.r0_ohm = interp1(fp.soc_bp, fp.r0_ohm, p2.soc_bp, "linear", "extrap");
    % The pseudo-OCV of S1 still contains the full DC drop (R0 + polarisation) of the C/10
    % curve. Correcting it with R0 alone while the RC pair is still missing makes a dynamic
    % hold-out WORSE (found on the synthetic cell), so S2 keeps the S1 OCV table and the
    % correction is applied in S3 with the steady-state resistance R0 + R1.
    stages{end + 1} = struct("stage", "S2", "data_used", "+ GITT pulse drops (0.1 s)", "model", "OCV(SOC) + R0(SOC) tables");
    params{end + 1} = p2;

    % ---- S3: + relaxation -> one RC pair (only pulses with rc_used; flat below the lowest)
    if nnz(u) >= 2 && all(~isnan(fp.r1_ohm(u)))
        p3 = p2;
        p3.stage = "S3";
        p3.has_rc = true;
        p3.n_rc = 1;
        % R1 and tau1 belong to the relaxation SOC (after the pulse charge), R0 to the onset SOC
        p3.r1_ohm = rc_interp(fp.soc_rc_bp(u), fp.r1_ohm(u), p3.soc_bp);
        p3.tau1_s = rc_interp(fp.soc_rc_bp(u), fp.tau1_s(u), p3.soc_bp);
        p3.r_rc_ohm = p3.r1_ohm;
        p3.tau_rc_s = p3.tau1_s;
        if isfield(data, "c10_dis") && ~isempty(data.c10_dis)
            r_dc = mean(p3.r0_ohm + p3.r1_ohm);        % steady-state resistance at C/10
            [~, ocv_v, ~] = bms_engine.ident.fit_ocv(data.c10_dis, R0Correction = r_dc, SocBreakpoints = soc_grid);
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
    [~, ocv_v, cap] = bms_engine.ident.fit_ocv(data.c10_dis, R0Correction = r_dc, ChargeRecord = data.c10_chg, SocBreakpoints = soc_grid);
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

% ---- S5: S3 structure + second RC pair (two exponentials over the whole rest)
if ~isempty(p3) && isfield(pulse_fit, "two_rc") && pulse_fit.two_rc.fitted
    tw = pulse_fit.two_rc;
    u = pulse_fit.rc_used;
    ok2 = all(isfinite(tw.r_ohm(:, u)), "all") && all(isfinite(tw.tau_s(:, u)), "all");
    if nnz(u) >= 2 && ok2
        p5 = p3;
        p5.stage = "S5";
        p5.has_rc = true;
        p5.n_rc = 2;
        s_rc = pulse_fit.soc_rc_bp(u);
        p5.r_rc_ohm = [rc_interp(s_rc, tw.r_ohm(1, u), p5.soc_bp); rc_interp(s_rc, tw.r_ohm(2, u), p5.soc_bp)];
        p5.tau_rc_s = [rc_interp(s_rc, tw.tau_s(1, u), p5.soc_bp); rc_interp(s_rc, tw.tau_s(2, u), p5.soc_bp)];
        p5.r1_ohm = p5.r_rc_ohm(1, :);
        p5.tau1_s = p5.tau_rc_s(1, :);
        if isfield(data, "c10_dis") && ~isempty(data.c10_dis)
            r_dc = mean(p5.r0_ohm + sum(p5.r_rc_ohm, 1));   % steady-state resistance at C/10: R0 + R1 + R2
            [~, ocv_v, cap5] = bms_engine.ident.fit_ocv(data.c10_dis, R0Correction = r_dc, SocBreakpoints = soc_grid);
            p5.ocv_v = ocv_v;
            p5.capacity_ah = cap5;
        end
        stages{end + 1} = struct("stage", "S5", "data_used", sprintf("+ GITT relaxation, whole rest (<= %g s), two exponentials", tw.relax_window_s), ...
            "model", "OCV(SOC) + R0(SOC) + 2 RC pairs (R1, tau1, R2, tau2)(SOC), tau2 > 3 tau1");
        params{end + 1} = p5;
    end
end

% ---- S6: S5 dynamics + one-state OCV hysteresis (identification records only)
hyst = struct();
if exist("p5", "var") && isfield(data, "c10_dis") && ~isempty(data.c10_dis) && isfield(data, "c10_chg") && ~isempty(data.c10_chg)
    recs = hysteresis_records(data, p5.capacity_ah);
    hy = bms_engine.ident.fit_hysteresis(p5, recs);
    p6 = p5;
    p6.stage = "S6";
    p6.ocv_v = hy.ocv_v;
    p6.hysteresis = struct("model", "oneStateModel", "max_v", hy.max_v, "instantaneous_v", 0, "rate", hy.rate, "initial_state", 1);
    hyst = rmfield(hy, "rate_scan");
    hyst.rate_scan_rate = hy.rate_scan.rate;
    hyst.rate_scan_cost = hy.rate_scan.cost;
    hyst.initial_state = 1;
    hyst.initial_state_basis = "+1: the cell state after the CC-CV charge to 4.2 V that defines SOC 1 (the history of every discharge hold-out); a job sets pack.initial_hysteresis_state for another history";
    hyst.records_h0_basis = [string(recs(1).h0_basis), string(recs(2).h0_basis)];
    chg_txt = "charge";
    if isfield(data.c10_chg, "rate_c") && ~isempty(data.c10_chg.rate_c)
        chg_txt = sprintf("%gC CC-CV charge", data.c10_chg.rate_c);
    end
    stages{end + 1} = struct("stage", "S6", "data_used", sprintf("+ one-state OCV hysteresis from the C/10 discharge and the %s (IR/RC corrected with the S5 dynamics)", chg_txt), ...
        "model", "S5 + one-state OCV hysteresis (Simscape oneStateModel, instantaneous term 0): centre OCV(SOC), Mmax(SOC), scalar rate");
    params{end + 1} = p6;
end

% ---- S7: the structure and the records of S5 by the RC rule "tau_pulse" and the OCV rule
% "rest" (the pair selected on 2026-11-30 from eight candidates, run_rule_candidates). Built
% by rule_params, the call that also builds that candidate: one definition of the two rules.
% Capacity, SOC grid and R0 are those of S5 (asserted); no hysteresis. S7 needs S5 (the
% two-pair fit) and the low-rate discharge; it does not build on S6.
s7 = struct();
q7 = [];
if exist("p5", "var") && isfield(data, "c10_dis") && ~isempty(data.c10_dis)
    % the RC rule needs the RC fits whatever a sensitivity run switches off: FitRC = true as in
    % S2 (handed on as false, fit_rc_rule would stop the whole study); with the default
    % PulseFit this is the call as it was, field for field
    pf7 = opts.PulseFit;
    pf7.FitRC = true;
    try
        [q7, i7] = bms_engine.ident.rule_params(data, "tau_pulse", "rest", SocBreakpoints = soc_grid, PulseFit = pf7);
    catch err
        % a check of the identification functions on these records (their errors are
        % bms_engine:ident:*) skips S7 with its reason; any other error is a fault of the code
        if ~startsWith(string(err.identifier), "bms_engine:ident:")
            rethrow(err);
        end
        q7 = [];
        s7 = struct("skipped_reason", sprintf("S7 not built: %s (%s)", err.message, err.identifier));
        fprintf("[bms_engine] identification study %s: %s\n", opts.Label, s7.skipped_reason);
    end
end
if ~isempty(q7)
    assert(q7.capacity_ah == p5.capacity_ah && isequal(q7.soc_bp, p5.soc_bp) && isequal(q7.r0_ohm, p5.r0_ohm), ...
        "bms_engine:ident:stageS7", "identification_study: S7 must have the capacity, the SOC grid and the R0 table of S5");
    p7 = p5;
    p7.stage = "S7";
    p7.ocv_v = q7.ocv_v;
    p7.r_rc_ohm = q7.r_rc_ohm;
    p7.tau_rc_s = q7.tau_rc_s;
    p7.r1_ohm = q7.r1_ohm;
    p7.tau1_s = q7.tau1_s;
    rc7 = i7.rc;
    u7 = rc7.used;
    an7 = i7.ocv.anchors;
    s7 = struct("stage", "S7", "rc_rule", "tau_pulse", "ocv_rule", "rest", "rc_text", rc7.text, "ocv_text", i7.ocv.text, ...
        "soc_relax", rc7.soc_relax, "used", u7, "r_ohm", rc7.r_ohm, "tau_s", rc7.tau_s, "sat_factor", rc7.sat_factor, ...
        "rmse_relax_mv", rc7.rmse_relax_mv, "duration_s", rc7.duration_s, "v_rest_end", rc7.v_rest_end, ...
        "n_used", nnz(u7), "n_tau2_at_pulse", nnz(rc7.tau_s(2, u7) >= 0.99 * rc7.duration_s(u7)), ...
        "r1_range_ohm", [min(rc7.r_ohm(1, u7)), max(rc7.r_ohm(1, u7))], "r2_range_ohm", [min(rc7.r_ohm(2, u7)), max(rc7.r_ohm(2, u7))], ...
        "tau1_range_s", [min(rc7.tau_s(1, u7)), max(rc7.tau_s(1, u7))], "tau2_range_s", [min(rc7.tau_s(2, u7)), max(rc7.tau_s(2, u7))], ...
        "sat_factor2_range", [min(rc7.sat_factor(2, u7)), max(rc7.sat_factor(2, u7))], ...
        "relax_rmse_range_mv", [min(rc7.rmse_relax_mv(u7)), max(rc7.rmse_relax_mv(u7))], ...
        "anchors", struct("soc", an7.soc, "v_rest", an7.v_rest, "curve_v", an7.curve_v, "d_v", an7.d_v, "kind", {cellstr(an7.kind)}), ...
        "n_anchors", numel(an7.soc), "d_range_v", [min(an7.d_v), max(an7.d_v)], "ocv_monotone", i7.ocv.monotone, "tables", i7.tables);
    anchor_txt = "the rested voltages at the end of the GITT rests";
    if any(startsWith(an7.kind, "last rest sample before the first pulse"))
        anchor_txt = anchor_txt + " and before the first pulse";
    end
    stages{end + 1} = struct("stage", "S7", ...
        "data_used", sprintf("the records of S5 by two changed rules: RC rule tau_pulse (GITT relaxation, whole rest (<= %g s), two exponentials, tau2 <= the duration of the pulse before the rest); OCV rule rest (%s)", ...
            rc7.fit.two_rc.relax_window_s, anchor_txt), ...
        "model", "OCV(SOC) + R0(SOC) + 2 RC pairs (R1, tau1, R2, tau2)(SOC), tau2 > 3 tau1 and tau2 <= the pulse duration; OCV = the C/10 curve shifted by D(SOC) onto the rested voltages (D linear in SOC between them, held beyond the lowest and the highest); capacity, SOC grid and R0 of S5");
    params{end + 1} = p7;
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
bin_rows = struct([]);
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
            "pass_capacity", mj.pass_capacity, "n_samples", mj.n_samples, "regions", mj.regions, "bins", mj.bins);
        per_h = [per_h, h]; %#ok<AGROW>
        long_rows = [long_rows, struct("stage", string(st.stage), "holdout_id", hj.id, "holdout", hj.label, "rmse_mv", mj.rmse_mv, ...
            "max_abs_mv", mj.max_abs_mv, "max_error_ends_mv", mj.max_error_ends_mv, ...
            "capacity_error_pct", mj.capacity_error_pct, "capacity_applicable", mj.capacity_applicable, ...
            "window_empty", mj.window_empty, "pass_rmse", mj.pass_rmse, "pass_max", mj.pass_max, ...
            "pass_capacity", mj.pass_capacity, "pass", mj.pass, "n_samples", mj.n_samples, ...
            "primary", hj.primary, "aged", hj.aged, "other_temperature", hj.other_temperature, ...
            "cell_type_uncertain", hj.cell_type_uncertain, "direction", hj.direction)]; %#ok<AGROW>
        for g = mj.regions
            region_rows = [region_rows, struct("stage", string(st.stage), "holdout_id", hj.id, "holdout", hj.label, ...
                "region", g.region, "soc_lo", g.soc_lo, "soc_hi", g.soc_hi, "n_samples", g.n_samples, "duration_s", g.duration_s, ...
                "rmse_mv", g.rmse_mv, "max_abs_mv", g.max_abs_mv, "soc_at_max", g.soc_at_max, "t_at_max_s", g.t_at_max_s, "c_rate_min", g.c_rate_min, "c_rate_max", g.c_rate_max, ...
                "pass_rmse", g.pass_rmse, "pass_max", g.pass_max, "pass", g.pass, ...
                "capacity_applicable", mj.capacity_applicable, "pass_capacity", mj.pass_capacity, ...
                "primary", hj.primary, "aged", hj.aged, "other_temperature", hj.other_temperature, ...
                "cell_type_uncertain", hj.cell_type_uncertain, "direction", hj.direction)]; %#ok<AGROW>
        end
        for g = mj.bins
            bin_rows = [bin_rows, struct("stage", string(st.stage), "holdout_id", hj.id, "holdout", hj.label, ...
                "bin", g.bin, "soc_lo", g.soc_lo, "soc_hi", g.soc_hi, "n_samples", g.n_samples, "duration_s", g.duration_s, ...
                "rmse_mv", g.rmse_mv, "max_abs_mv", g.max_abs_mv, "soc_at_max", g.soc_at_max, "t_at_max_s", g.t_at_max_s, ...
                "c_rate_min", g.c_rate_min, "c_rate_max", g.c_rate_max, "pass_rmse", g.pass_rmse, "pass_max", g.pass_max, "pass", g.pass, ...
                "capacity_applicable", mj.capacity_applicable, "pass_capacity", mj.pass_capacity, ...
                "primary", hj.primary, "aged", hj.aged, "other_temperature", hj.other_temperature, ...
                "cell_type_uncertain", hj.cell_type_uncertain, "direction", hj.direction)]; %#ok<AGROW>
        end
    end
    r.holdouts = per_h;
    rows = [rows, r]; %#ok<AGROW>
    if first_pass == "" && m.pass
        first_pass = string(st.stage);
    end
    write_params(fullfile(out_dir, sprintf("m50t_%s.json", lower(st.stage))), params{k}, st, opts.Label, opts.Source);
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
        "soc0", h.soc0, "h0", h.h0, "h0_basis", h.h0_basis, "capacity_ref_ah", h.capacity_ah, "capacity_ref_source", h.capacity_ref_source, ...
        "capacity_ref_is_fit", h.capacity_ref_is_fit, "primary", h.primary, "aged", h.aged, ...
        "other_temperature", h.other_temperature, "cell_type_uncertain", h.cell_type_uncertain, "direction", h.direction, ...
        "i_min_a", min(h.i), "i_max_a", max(h.i), "v_min", min(h.v), "v_max", max(h.v))]; %#ok<AGROW>
end

study = struct("label", opts.Label, "criteria", opts.Criteria, "holdout", hsum(1), "holdouts", hsum, ...
    "stages", rows, "first_stage_passing", first_pass, "pulse_fit", pulse_fit, "hysteresis", hyst, "s7", s7, ...
    "regions_definition", "bottom: model SOC < 0.10, core: 0.10 <= SOC <= 0.90, top: SOC > 0.90 (same thresholds per region)", ...
    "bins_definition", "model SOC bins of width 0.1: [0, 0.1), ..., [0.9, 1.0] (SOC 1 in the last bin); duration_s = sum of the forward time steps of the samples in the bin", ...
    "soc_breakpoints", soc_grid, ...
    "created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")));
fid = fopen(fullfile(out_dir, "study.json"), "w", "n", "UTF-8");
fwrite(fid, jsonencode(study, "PrettyPrint", true), "char");
fclose(fid);
writetable(struct2table(rmfield(rows, "holdouts")), fullfile(out_dir, "study.csv"));
writetable(struct2table(long_rows), fullfile(out_dir, "study_holdouts.csv"));
writetable(struct2table(region_rows), fullfile(out_dir, "study_regions.csv"));
writetable(struct2table(bin_rows), fullfile(out_dir, "study_bins.csv"));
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
    h0_default = 1;
    if dir_default == "charge"
        h0_default = -1;
    end
    defaults = {"id", sprintf("H%d", j); "primary", j == 1; "aged", false; "other_temperature", false; "cell_type_uncertain", false; ...
        "direction", dir_default; "record", ""; "capacity_ah", NaN; "capacity_ref_source", ""; "capacity_ref_is_fit", false; ...
        "h0", h0_default; "h0_basis", "default: +1 unless the record is a charge (-1)"};
    for d = 1:size(defaults, 1)
        f = defaults{d, 1};
        if ~isfield(holdouts, f) || isempty(holdouts(j).(f))
            holdouts(j).(f) = defaults{d, 2};
        end
    end
    assert(abs(holdouts(j).h0) <= 1, "identification_study: hold-out %d h0 outside [-1, 1]", j);
    for f = ["id", "direction", "record", "capacity_ref_source", "h0_basis"]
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
% fixed categorical colours S0..S7 (then repeated); the same order in every overlay and panel
% (the first seven as they were for S0..S6; the eighth, a dark olive, for S7)
base = [0.55 0.55 0.55; 0.90 0.62 0.00; 0.80 0.47 0.74; 0.00 0.45 0.70; 0.84 0.37 0.00; 0.00 0.62 0.45; 0.34 0.71 0.91; 0.45 0.45 0.05];
cols = base(mod((1:n) - 1, size(base, 1)) + 1, :);
end


function y = rc_interp(soc_rc, val, soc_bp)
%RC_INTERP RC table on soc_bp from per-pulse values at the relaxation SOC: linear inside,
%   held flat below the lowest relaxation SOC (no linear extrapolation towards SOC 0),
%   linear extrapolation above the highest one.
[x, o] = sort(soc_rc(:)');
v = val(:)';
v = v(o);
[x, iu] = unique(x);
v = v(iu);
y = interp1(x, v, soc_bp, "linear", "extrap");
y(soc_bp < x(1)) = v(1);
end


function write_params(file, p, st, label, source)
% Plant file contract v2 (without validity / identified_from, which run_m50t_study adds).
% The Simscape Battery cell needs STRICTLY increasing SOC and temperature breakpoints and
% tables of size numel(soc_bp) x numel(temp_bp_k). Only 25 C data is identified, so the
% identified column is replicated on a 0/25/45 C axis; the temperature axis is NOT identified.
% RC tables: n_rc x N, written as nested JSON arrays ([[...], [...]]) so that jsondecode
% returns n_rc x N for every n_rc >= 1; r1_ohm / tau1_s (the first pair) are kept for
% n_rc >= 1 for backward compatibility. Hysteresis (S6 only): hysteresis = {model
% "oneStateModel", max_v (1xN), instantaneous_v (scalar 0), rate (scalar), initial_state};
% absent for the other stages.
temp_bp_k = [273.15 298.15 318.15];
n_t = numel(temp_bp_k);
n_rc = 0;
if isfield(p, "n_rc") && ~isempty(p.n_rc)
    n_rc = p.n_rc;
elseif isfield(p, "has_rc") && p.has_rc
    n_rc = 1;
end
src = sprintf("identification study (%s), %s", label, st.data_used);
if strlength(source) > 0
    src = src + ". Data: " + source;
end
c = struct("stage", string(p.stage), "source", string(src), ...
    "capacity_ah", p.capacity_ah, "soc_bp", p.soc_bp(:)', "temp_bp_k", temp_bp_k, ...
    "ocv_v", repmat(p.ocv_v(:), 1, n_t), "r0_ohm", repmat(p.r0_ohm(:), 1, n_t), "n_rc", n_rc, ...
    "r_rc_ohm", {{}}, "tau_rc_s", {{}}, "v_range_v", [0 inf], "has_rc", n_rc >= 1, ...
    "notes", string(st.model) + ". SOC breakpoints refined below 0.2; RC values held flat below the lowest relaxation SOC of a used (non-truncated) pulse. Temperature axis NOT identified: 25 C data only, the identified 25 C column is replicated at 0 C and 45 C so that the breakpoints are strictly increasing. " + hyst_note(p) + " v_range_v upper bound Inf is stored as null (m50t_cell_params restores Inf).");
if n_rc >= 1
    if isfield(p, "r_rc_ohm") && size(p.r_rc_ohm, 1) == n_rc
        R = p.r_rc_ohm;
        T = p.tau_rc_s;
    else
        R = p.r1_ohm(:)';
        T = p.tau1_s(:)';
    end
    c.r_rc_ohm = num2cell(R, 2);
    c.tau_rc_s = num2cell(T, 2);
    c.r1_ohm = R(1, :);
    c.tau1_s = T(1, :);
end
if has_hyst(p)
    hy = p.hysteresis;
    c.hysteresis = struct("model", string(hy.model), "max_v", hy.max_v(:)', "instantaneous_v", hy.instantaneous_v, ...
        "rate", hy.rate, "initial_state", hy.initial_state);
end
fid = fopen(file, "w", "n", "UTF-8");
fwrite(fid, jsonencode(c, "PrettyPrint", true), "char");
fclose(fid);
end


function tf = has_hyst(p)
tf = isfield(p, "hysteresis") && isstruct(p.hysteresis) && isfield(p.hysteresis, "model") && string(p.hysteresis.model) ~= "none";
end


function s = hyst_note(p)
if has_hyst(p)
    s = sprintf("One-state OCV hysteresis (Simscape oneStateModel): ocv_v is the CENTRE OCV and h * max_v is added (h -> +1 while charging, -1 while discharging); instantaneous_v 0 (a parallel group cannot run a nonzero instantaneous term in R2026a); rate %.4g (dimensionless, per capacity throughput); initial_state %g = the state after the CC-CV charge that defines SOC 1.", p.hysteresis.rate, p.hysteresis.initial_state);
else
    s = "No hysteresis model.";
end
end


function recs = hysteresis_records(data, cap_ah)
% identification records of the S6 hysteresis fit with their SOC and hysteresis start state
d = data.c10_dis;
c = data.c10_chg;
h0_d = 1;
b_d = "+1: the C/10 discharge starts at SOC 1 right after the CC-CV charge to 4.2 V";
if isfield(d, "h0") && ~isempty(d.h0)
    h0_d = d.h0;
end
if isfield(d, "h0_basis") && ~isempty(d.h0_basis)
    b_d = string(d.h0_basis);
end
h0_c = -1;
b_c = "-1: the charge starts rested after a discharge to the cut-off";
if isfield(c, "h0") && ~isempty(c.h0)
    h0_c = c.h0;
end
if isfield(c, "h0_basis") && ~isempty(c.h0_basis)
    b_c = string(c.h0_basis);
end
tc = c.t(:);
ah_fwd = sum(c.i(1:end - 1) .* diff(tc)) / 3600;     % forward ZOH, as ecm_simulate counts
soc0_c = 1 - ah_fwd / cap_ah;                        % end-anchored: the CC-CV charge ends at SOC 1
recs = struct("t", {d.t(:), tc}, "i", {d.i(:), c.i(:)}, "v", {d.v(:), c.v(:)}, "soc0", {1, soc0_c}, ...
    "h0", {h0_d, h0_c}, "h0_basis", {b_d, b_c}, "label", {"C/10 discharge", "charge record (c10_chg)"});
end
