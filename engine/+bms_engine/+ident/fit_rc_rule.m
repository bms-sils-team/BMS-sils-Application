function rc = fit_rc_rule(pulses, rule, opts)
%FIT_RC_RULE RC pairs of a set of pulses with their rests, by one of four candidate rules.
%   rc = bms_engine.ident.fit_rc_rule(pulses)                        % rule "s5"
%   rc = bms_engine.ident.fit_rc_rule(pulses, "tau_pulse", CapacityAh = 4.86)
%
%   pulses  struct array for fit_pulses (soc, i_pulse, v_before, v_step, t_relax, v_relax,
%           duration_s)
%   rule    how the RC pairs come from the rest after a pulse (candidates fixed on 2026-11-30
%           before any of their results; nothing in them is tuned):
%     "s5"         the rule of identification stage S5: two exponentials over the rest up to
%                  3600 s, tau2 > 3 tau1, full saturation correction (fit_pulses defaults)
%     "tau_pulse"  the same fit with tau2 bounded by the duration Tp of the pulse before the
%                  rest (a pulse of Tp seconds cannot identify a time constant longer than
%                  Tp); tau2 > 3 tau1 stays, so tau1 < Tp / 3; saturation correction as in
%                  "s5" (fit_pulses Tau2MaxPulseRatio = 1)
%     "sat_cap"    the fit of "s5"; the saturation factor of each pair capped at
%                  1 / (1 - exp(-1)) = 1.582, the factor of a pulse of one time constant
%                  (fit_pulses SaturationFactorMax)
%     "one_pair"   one RC pair only, by the rule of stage S3: one exponential over the first
%                  600 s of the rest, saturation correction
%   opts.CapacityAh  capacity of the SOC axis of the pulses (fit_pulses CapacityAh)
%   opts.RestEndS    window of the rested voltage at the end of a rest (default 60 s)
%   opts.PulseFit    struct of further fit_pulses options, for the sensitivity runs of the
%                    identification study (default none: the rule as it is). The options of
%                    the rule itself win over a field of the same name; CapacityAh in it is
%                    used only when opts.CapacityAh is not given.
%
%   rc (per pulse, sorted by the relaxation SOC like the outputs of fit_pulses):
%     rule, n_rc (2, or 1 for "one_pair"), stage ("S5" or "S3": the stage whose structure the
%     parameters have), text (the rule in words), fit_options (the fit_pulses options that
%     differ from the defaults, as a struct)
%     soc_onset, soc_relax, used (the pulse enters the RC tables: not shorter than 90 % of the
%     nominal duration and a finite result), order (index into pulses)
%     r_ohm, tau_s, sat_factor, amp_v (n_rc x n), rmse_relax_mv, window_s (for "one_pair" the
%     rest up to RelaxWindowS, NaN for a pulse without a rest), v_inf (NaN for "one_pair": that
%     fit does not return it), duration_s, i_pulse_a
%     v_rest_end  rested voltage at the end of the rest after the pulse: the mean of its last
%                 RestEndS seconds (bms_engine.ident.rest_voltage); rest_s, relax_n its length
%     n, n_used, n_excluded_short, n_excluded_no_fit, nominal_duration_s, soc_range (of the
%     used pulses), fit (the fit_pulses output)

arguments
    pulses struct
    rule (1, 1) string {mustBeMember(rule, ["s5", "tau_pulse", "sat_cap", "one_pair"])} = "s5"
    opts.CapacityAh (1, 1) double = NaN
    opts.RestEndS (1, 1) double = 60
    opts.PulseFit struct = struct()
end

switch rule
    case "s5"
        extra = struct();
        text = "two exponentials over the rest up to 3600 s, tau2 > 3 tau1, full saturation correction (the rule of stage S5)";
    case "tau_pulse"
        extra = struct("Tau2MaxPulseRatio", 1);
        text = "two exponentials over the rest up to 3600 s, tau2 > 3 tau1 and tau2 <= the duration of the pulse before the rest, full saturation correction";
    case "sat_cap"
        extra = struct("SaturationFactorMax", 1 / (1 - exp(-1)));
        text = "two exponentials over the rest up to 3600 s, tau2 > 3 tau1, saturation factor of each pair capped at 1 / (1 - exp(-1)) = 1.582";
    case "one_pair"
        extra = struct("FitRC2", false);
        text = "one exponential over the first 600 s of the rest, saturation correction (the rule of stage S3)";
end
% fit_pulses options: those handed in (none by default), then the options of the rule, then
% the capacity. With no PulseFit this is the rule's own call, field for field.
call = opts.PulseFit;
cap_ah = opts.CapacityAh;
if isfield(call, "CapacityAh")
    if isnan(cap_ah)
        cap_ah = call.CapacityAh;
    end
    call = rmfield(call, "CapacityAh");
end
for f = string(fieldnames(extra))'
    call.(f) = extra.(f);
end
call.CapacityAh = cap_ah;
args = namedargs2cell(call);
fit = bms_engine.ident.fit_pulses(pulses, args{:});
assert(rule == "one_pair" || fit.two_rc.fitted, "bms_engine:ident:pulses", ...
    "fit_rc_rule: the rule %s needs the two-pair fit of fit_pulses (FitRC2 must not be switched off)", rule);

% the order of fit_pulses (ascending relaxation SOC), to line up what it does not return
n = numel(pulses);
soc = [pulses.soc];
i_p = [pulses.i_pulse];
dur = nan(1, n);
if isfield(pulses, "duration_s")
    for k = 1:n
        if ~isempty(pulses(k).duration_s)
            dur(k) = pulses(k).duration_s;
        end
    end
end
soc_rc = soc;
if fit.relax_soc_shift && ~isnan(fit.capacity_ah)
    shift = i_p .* dur / 3600 / fit.capacity_ah;
    shift(isnan(shift)) = 0;
    soc_rc = soc + shift;
end
[srt, o] = sort(soc_rc);
assert(isequaln(srt, fit.soc_rc_bp), "bms_engine:ident:order", "fit_rc_rule: the pulses are not in the order of fit_pulses");

v_end = nan(1, n);
rest_s = nan(1, n);
relax_n = zeros(1, n);
for q = 1:n
    p = pulses(o(q));
    relax_n(q) = numel(p.t_relax);
    if relax_n(q) >= 1
        rest_s(q) = p.t_relax(end) - p.t_relax(1);
        v_end(q) = bms_engine.ident.rest_voltage(p.t_relax, p.v_relax, SpanS = opts.RestEndS);
    end
end

if rule == "one_pair"
    n_rc = 1;
    stage = "S3";
    r = fit.r1_ohm;
    tau = fit.tau1_s;
    fac = fit.sat_factor;
    amp = fit.amp_v;
    res = fit.rmse_relax_mv;
    % the window of the one-pair fit: the rest up to RelaxWindowS of fit_pulses (its default
    % 600 s unless PulseFit hands another one in); NaN for a pulse without a rest (min would
    % return the window for its NaN rest length)
    relax_window_s = 600;
    if isfield(call, "RelaxWindowS")
        relax_window_s = call.RelaxWindowS;
    end
    win = min(rest_s, relax_window_s);
    win(isnan(rest_s)) = NaN;
    v_inf = nan(1, n);
else
    n_rc = 2;
    stage = "S5";
    tw = fit.two_rc;
    r = tw.r_ohm;
    tau = tw.tau_s;
    fac = tw.sat_factor;
    amp = tw.amp_v;
    res = tw.rmse_relax_mv;
    win = tw.window_s;
    v_inf = tw.v_inf;
end
finite_fit = all(isfinite(r), 1) & all(isfinite(tau), 1);
used = fit.rc_used & finite_fit;
s_used = fit.soc_rc_bp(used);
soc_range = [NaN NaN];
if any(used)
    soc_range = [min(s_used), max(s_used)];
end

rc = struct("rule", rule, "n_rc", n_rc, "stage", stage, "text", text, "fit_options", extra, ...
    "soc_onset", soc(o), "soc_relax", fit.soc_rc_bp, "used", used, "order", o, ...
    "r_ohm", r, "tau_s", tau, "sat_factor", fac, "amp_v", amp, "rmse_relax_mv", res, "window_s", win, "v_inf", v_inf, ...
    "duration_s", fit.duration_s, "i_pulse_a", i_p(o), "v_rest_end", v_end, "rest_s", rest_s, "relax_n", relax_n, ...
    "n", n, "n_used", nnz(used), "n_excluded_short", nnz(~fit.rc_used), "n_excluded_no_fit", nnz(fit.rc_used & ~finite_fit), ...
    "nominal_duration_s", fit.nominal_duration_s, "soc_range", soc_range, "fit", fit);
end
