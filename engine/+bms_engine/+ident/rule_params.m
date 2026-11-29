function [p, info] = rule_params(data, rc_rule, ocv_rule, opts)
%RULE_PARAMS Cell parameters of the structure of stage S5 by one RC rule and one OCV rule.
%   [p, info] = bms_engine.ident.rule_params(data, "tau_pulse", "rest")
%   [p, info] = bms_engine.ident.rule_params(data, rc_rule, ocv_rule, SocBreakpoints = grid)
%
%   ONE definition of how a pair of identification rules becomes a parameter set, for the two
%   callers that need it: bms_engine.ident.run_rule_candidates (the eight candidates of
%   2026-11-30) and stage S7 of bms_engine.ident.identification_study (the pair selected from
%   them, "tau_pulse" and "rest"). ("s5", "pseudo") gives the tables of stage S5 and
%   ("one_pair", "pseudo") those of stage S3, number for number.
%
%   data      the identification set as identification_study takes it: c10_dis (low-rate
%             discharge record t, i, v), gitt (pulse struct array of fit_pulses), optional
%             gitt_capacity_ah (capacity of the SOC axis of the pulses)
%   rc_rule   "s5" | "tau_pulse" | "sat_cap" | "one_pair": how the RC pairs come from the rests
%             (bms_engine.ident.fit_rc_rule)
%   ocv_rule  how the OCV table comes from the low-rate discharge:
%     "pseudo"  fit_ocv with one constant: the mean over the SOC grid of (R0 + sum of the RC
%               resistances of the RC rule in use) times the current (the rule of S3 and S5)
%     "rest"    bms_engine.ident.fit_ocv_rest: the curve shifted by D(SOC) onto rested
%               voltages. Anchors: the mean of the last 60 s of the rest after every pulse
%               that enters the RC tables, at the SOC of that rest (its relaxation SOC: the
%               onset SOC plus the charge of the pulse over the capacity, computed here
%               whatever RelaxSocShift of the fit says, so it needs the duration of every
%               used pulse and a capacity), and, when the first pulse starts at SOC 1, its
%               v_before (the last rest sample before its onset) at SOC 1. One sample and not
%               a mean there: in the identification study the earlier samples of the rest at
%               full charge belong to a hold-out.
%   Everything else as stage S5: capacity = the charge of the low-rate discharge; R0 from the
%   pulse steps, linear over the onset SOC with linear extrapolation; the RC values over the
%   relaxation SOC of the used pulses, linear inside, held flat below the lowest and
%   extrapolated linearly above the highest one (the rc_interp of identification_study). Two
%   rules cover what S5 never met (written down on 2026-11-30 before any candidate result;
%   info.tables counts how often each acted):
%     - a row whose extrapolation above the highest relaxation SOC gives a resistance or a
%       time constant that is not positive is held flat above that SOC instead
%     - a resistance below 1e-7 Ohm (the non-negative least squares can return 0) is written
%       as 1e-7 Ohm, the plant value of an RC pair without effect
%   A third rule, for the RC rule "tau_pulse" only, was added after the candidate results (a
%   review of 2026-11-30); it does not act on the data of that day, so no result changed:
%     - tau2 <= the duration of the pulse holds at every used pulse and so between them, but
%       the linear extrapolation above the highest relaxation SOC can pass the longest one.
%       There tau2 is written as at most Tau2MaxPulseRatio (1 for this rule) x the longest
%       duration of the used pulses. Where that leaves tau2 <= Tau2MinRatio x tau1, the tau1
%       row is held flat above the highest relaxation SOC; the pulse there has Tau2MinRatio x
%       tau1 < tau2 <= its duration, and the clip only acts where tau2 rises above that
%       pulse, so tau2 > Tau2MinRatio x tau1 holds again. info.tables.tau2_clip records it; the
%       field is there only when the rule acted, so the files written before it keep their
%       bytes.
%
%   opts.SocBreakpoints  the SOC grid (default the grid of identification_study)
%   opts.PulseFit        struct of further fit_pulses options (sensitivity runs of the study;
%                        default none). CapacityAh in it is used when given, else
%                        data.gitt_capacity_ah, as identification_study does.
%   opts.Rc              a fit_rc_rule output of this rule on data.gitt to use instead of
%                        fitting again (run_rule_candidates fits once per RC rule)
%
%   p     the parameter struct of identification_study: stage ("S5", or "S3" for "one_pair":
%         the stage whose structure the parameters have; a caller that makes its own stage
%         renames it), capacity_ah, soc_bp, ocv_v, r0_ohm, has_rc, n_rc, r_rc_ohm, tau_rc_s
%         (n_rc x N), r1_ohm, tau1_s (the first pair)
%   info  rc (the fit_rc_rule output), ocv (rule, text, r_dc_ohm and correction_mv (NaN for
%         "rest"), monotone, anchors: soc, v_rest, curve_v, d_v, kind; empty for "pseudo"),
%         tables (rc_soc_range, held_flat_above, n_r_floored, r_floor_ohm, n_grid_below,
%         n_grid_above; tau2_clip = bound_s, n_clipped, tau1_held_above only when the third
%         rule acted)

arguments
    data struct
    rc_rule (1, 1) string {mustBeMember(rc_rule, ["s5", "tau_pulse", "sat_cap", "one_pair"])}
    ocv_rule (1, 1) string {mustBeMember(ocv_rule, ["pseudo", "rest"])}
    opts.SocBreakpoints (1, :) double = [0:0.025:0.2, 0.25:0.05:1]
    opts.PulseFit struct = struct()
    opts.Rc struct = struct([])
end

R_NEGLIGIBLE_OHM = 1e-7;                                   % bms_engine.m50t_cell_params: an RC pair without effect
grid = opts.SocBreakpoints;
assert(isfield(data, "c10_dis") && ~isempty(data.c10_dis) && isfield(data, "gitt") && ~isempty(data.gitt), ...
    "bms_engine:ident:ruleParams", "rule_params: data needs c10_dis and gitt");

% ---- the RC pairs of the rule
rc = opts.Rc;
if isempty(rc)
    gcap = NaN;
    if isfield(opts.PulseFit, "CapacityAh")
        gcap = opts.PulseFit.CapacityAh;
    elseif isfield(data, "gitt_capacity_ah") && ~isempty(data.gitt_capacity_ah)
        gcap = data.gitt_capacity_ah;
    end
    rc = bms_engine.ident.fit_rc_rule(data.gitt, rc_rule, CapacityAh = gcap, PulseFit = opts.PulseFit);
end
assert(rc.rule == rc_rule, "bms_engine:ident:ruleParams", "rule_params: the fit handed in is of the rule %s, not %s", rc.rule, rc_rule);
u = rc.used;
assert(nnz(u) >= 2, "bms_engine:ident:pulses", "rule_params: RC rule %s has %d usable pulses, at least 2 are needed", rc_rule, nnz(u));

% ---- capacity (stage S1), the same for every rule
[~, ~, cap] = bms_engine.ident.fit_ocv(data.c10_dis, SocBreakpoints = grid);
io = data.c10_dis.i(:);

% ---- R0 as stage S2: linear over the onset SOC, linear extrapolation (the same for every RC rule)
r0 = interp1(rc.fit.soc_bp, rc.fit.r0_ohm, grid, "linear", "extrap");

% ---- RC tables as stage S5 (rc_interp of identification_study), with the written-down rules
s_rc = rc.soc_relax(u);
r_rc = zeros(rc.n_rc, numel(grid));
tau_rc = zeros(rc.n_rc, numel(grid));
tau_top = zeros(rc.n_rc, 1);                               % each tau row at the highest relaxation SOC
held = strings(1, 0);
for j = 1:rc.n_rc
    [r_rc(j, :), held_r] = rc_interp_study(s_rc, rc.r_ohm(j, u), grid);
    [tau_rc(j, :), held_tau, tau_top(j)] = rc_interp_study(s_rc, rc.tau_s(j, u), grid);
    if held_r
        held(end + 1) = sprintf("R%d", j); %#ok<AGROW>
    end
    if held_tau
        held(end + 1) = sprintf("tau%d", j); %#ok<AGROW>
    end
end
% the third rule (RC rule "tau_pulse" only, see the help text): above the highest relaxation SOC
% tau2 is at most the longest used pulse; where that breaks tau2 > Tau2MinRatio x tau1, the
% tau1 row is held flat above that SOC
clip = [];
above = grid > max(s_rc);
if rc_rule == "tau_pulse" && rc.n_rc >= 2 && any(above)
    t_max = rc.fit.tau2_max_pulse_ratio * max(rc.duration_s(u));      % NaN when no used pulse has a duration: no bound
    over = above & tau_rc(2, :) > t_max;
    if isfinite(t_max) && any(over)
        tau_rc(2, over) = t_max;
        tau1_held = any(tau_rc(2, over) <= rc.fit.two_rc.tau2_min_ratio * tau_rc(1, over));
        if tau1_held
            tau_rc(1, above) = tau_top(1);
        end
        clip = struct("bound_s", t_max, "n_clipped", nnz(over), "tau1_held_above", tau1_held);
    end
end
floored = r_rc < R_NEGLIGIBLE_OHM;
r_rc(floored) = R_NEGLIGIBLE_OHM;
assert(all(r0 > 0) && all(isfinite(r_rc(:))) && all(tau_rc(:) > 0) && all(isfinite(tau_rc(:))), ...
    "bms_engine:ident:tables", "rule_params: RC rule %s: the tables are not finite and positive", rc_rule);
tables = struct("rc_soc_range", rc.soc_range, "held_flat_above", {cellstr(held)}, "n_r_floored", nnz(floored), "r_floor_ohm", R_NEGLIGIBLE_OHM, ...
    "n_grid_below", nnz(grid < min(s_rc)), "n_grid_above", nnz(grid > max(s_rc)));
if ~isempty(clip)
    tables.tau2_clip = clip;                               % only when the third rule acted (the files of 2026-11-30 do not have it)
end

% ---- the OCV table of the rule
if ocv_rule == "pseudo"
    r_dc = mean(r0 + sum(r_rc, 1));
    [soc_bp, ocv_v, cap2] = bms_engine.ident.fit_ocv(data.c10_dis, R0Correction = r_dc, SocBreakpoints = grid);
    ocv = struct("rule", "pseudo", "text", "the C/10 discharge curve plus one constant: mean over the SOC grid of (R0 + sum of the RC resistances) times the current", ...
        "r_dc_ohm", r_dc, "correction_mv", -1e3 * r_dc * mean(io), "monotone", all(diff(ocv_v) > 0), ...
        "anchors", struct("soc", zeros(1, 0), "v_rest", zeros(1, 0), "curve_v", zeros(1, 0), "d_v", zeros(1, 0), "kind", strings(1, 0)));
else
    % the SOC of the rest after every used pulse: its onset SOC plus the charge of the pulse
    % over the capacity. Not rc.soc_relax: that is the onset SOC when the fit ran with
    % RelaxSocShift = false or without a capacity or a pulse duration (where the RC values sit
    % is then the choice of that run; the rested voltage still comes after the pulse). The
    % operations are those of the shift in fit_pulses, in the same order, so that with its
    % defaults a_soc is rc.soc_relax(u) bit for bit.
    cap_r = rc.fit.capacity_ah;
    assert(~isnan(cap_r) && all(isfinite(rc.duration_s(u))), "bms_engine:ident:ocvAnchors", ...
        "rule_params: the SOC of a rest needs the pulse duration and the capacity");
    a_soc = rc.soc_onset(u) + rc.i_pulse_a(u) .* rc.duration_s(u) / 3600 / cap_r;
    a_v = rc.v_rest_end(u);
    a_kind = repmat("end of the rest after a pulse", 1, nnz(u));
    % the rest at full charge is recognised by the SOC of the first pulse: data.gitt holds no
    % current before the onset, so the rest test of identify_piombo_cell cannot be made here.
    % The Imperial reader counts the SOC from the first onset (imperial_gitt_pulses), so the
    % first pulse of a GITT from full charge has SOC 1 exactly.
    if abs(data.gitt(1).soc - 1) < 1e-9
        a_soc(end + 1) = 1;
        a_v(end + 1) = data.gitt(1).v_before;
        a_kind(end + 1) = "last rest sample before the first pulse (the rest at full charge)";
    end
    assert(all(isfinite(a_v)), "bms_engine:ident:ocvAnchors", "rule_params: a rest that enters the RC fit has no rested voltage");
    [soc_bp, ocv_v, cap2, oi] = bms_engine.ident.fit_ocv_rest(data.c10_dis, a_soc, a_v, SocBreakpoints = grid);
    [~, ia] = ismember(oi.anchor_soc, a_soc);
    ocv = struct("rule", "rest", "text", "the C/10 discharge curve shifted by D(SOC) onto the rested voltages; D linear in SOC between the anchors, held beyond them", ...
        "r_dc_ohm", NaN, "correction_mv", NaN, "monotone", oi.monotone, ...
        "anchors", struct("soc", oi.anchor_soc, "v_rest", oi.anchor_v, "curve_v", oi.anchor_curve_v, "d_v", oi.anchor_d_v, "kind", a_kind(ia)));
end
assert(cap2 == cap, "bms_engine:ident:capacity", "rule_params: the capacity must not depend on the OCV rule");

p = struct("stage", rc.stage, "capacity_ah", cap, "soc_bp", soc_bp, "ocv_v", ocv_v, "r0_ohm", r0, "has_rc", true, "n_rc", rc.n_rc);
p.r_rc_ohm = r_rc;
p.tau_rc_s = tau_rc;
p.r1_ohm = r_rc(1, :);
p.tau1_s = tau_rc(1, :);
info = struct("rc", rc, "ocv", ocv, "tables", tables);
end


function [y, held, top] = rc_interp_study(soc_rc, val, soc_bp)
%RC_INTERP_STUDY The table rule of identification_study (its local rc_interp): linear inside,
%   held flat below the lowest relaxation SOC, linear extrapolation above the highest one.
%   Written-down exception: when that extrapolation gives a value that is not positive, the
%   row is held flat above the highest relaxation SOC (held = true). top is the value at the
%   highest relaxation SOC (the value a row held flat above it takes).
[x, o] = sort(soc_rc(:)');
v = val(:)';
v = v(o);
[x, iu] = unique(x);
v = v(iu);
y = interp1(x, v, soc_bp, "linear", "extrap");
y(soc_bp < x(1)) = v(1);
above = soc_bp > x(end);
held = any(y(above) <= 0);
if held
    y(above) = v(end);
end
top = v(end);
end
