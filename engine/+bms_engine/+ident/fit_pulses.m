function fit = fit_pulses(pulses, opts)
%FIT_PULSES R0(SOC) from the instantaneous step of GITT/HPPC pulses and, optionally, one RC
%   pair (R1, tau1)(SOC) and two RC pairs (R1, tau1, R2, tau2)(SOC) from the relaxation after
%   each pulse.
%   fit = bms_engine.ident.fit_pulses(pulses)
%   fit = bms_engine.ident.fit_pulses(pulses, CapacityAh = 4.86)
%
%   pulses: struct array, one per pulse, fields
%     soc        SOC at the pulse onset (0..1)
%     i_pulse    pulse current [A] (+charge/-discharge)
%     v_before   voltage just before the current step [V]
%     v_step     voltage right after the step (first sample, ~0.1 s) [V]
%     t_relax    time since the end of the pulse [s] (column, starts at 0), up to the sample
%                before the next onset
%     v_relax    voltage during the relaxation [V] (column)
%     duration_s pulse duration Tp [s] (onset sample to the first rest sample); optional, see
%                below
%   opts.FitRC (default true), opts.RelaxWindowS (default 600: the ONE-pair fit uses the
%   first 10 minutes), opts.FitRC2 (default true: also fit two pairs), opts.RelaxWindow2S
%   (default 3600: the TWO-pair fit uses the whole rest up to the next onset or this limit),
%   opts.Tau2MinRatio (default 3: tau2 > 3 x tau1), opts.MinDurationFraction (default 0.9:
%   a pulse shorter than this fraction of the nominal duration, the median duration_s, does
%   not enter either RC fit; its R0 is kept), opts.CapacityAh (capacity of the pulses' SOC
%   axis; default NaN = estimated from the SOC steps between consecutive pulses),
%   opts.SaturationCorrection (default true) and opts.RelaxSocShift (default true) switch the
%   two corrections below off for sensitivity runs only.
%   Two options for candidate identification rules (2026-11-30; with their defaults every
%   number is the one of the fit as it was, the bounded fit is a code path of its own):
%   opts.Tau2MaxPulseRatio (default Inf: no bound) bounds the slow time constant of the
%   TWO-pair fit by the pulse before the rest, tau2 <= Tau2MaxPulseRatio x Tp (a pulse of Tp
%   seconds cannot identify a time constant longer than Tp); with tau2 > Tau2MinRatio x tau1
%   this also keeps tau1 below Tau2MaxPulseRatio x Tp / Tau2MinRatio. A pulse without
%   duration_s is not bounded. opts.SaturationFactorMax (default Inf: no cap) caps the
%   saturation factor 1 / (1 - exp(-Tp / tau)) of every pair, in the one-pair and in the
%   two-pair fit: no relaxation amplitude is scaled up by more than this factor
%   (1 / (1 - exp(-1)) = 1.582 is the factor of a pulse that lasts one time constant).
%
%   Relaxation model (sign convention of ecm_simulate, v = ocv + R0 * i + sum_k v_k). During a
%   pulse of duration Tp from a rested state each RC voltage grows to v_k(Tp) = R_k * i_pulse *
%   (1 - exp(-Tp / tau_k)) and then decays:
%     one pair:   v(t) = v_inf + A * exp(-t / tau1)
%     two pairs:  v(t) = v_inf + A1 * exp(-t / tau1) + A2 * exp(-t / tau2),  tau2 > 3 tau1
%   with A_k = v_k(Tp). Hence, per pair (saturation correction),
%     R_k = A_k / (i_pulse * (1 - exp(-Tp / tau_k)))
%   A discharge pulse relaxes upwards, so R_k > 0; a negative one-pair R1 flags a
%   wrong-direction relaxation. The two-pair fit constrains R1, R2 >= 0 (non-negative least
%   squares on the amplitudes for given time constants; the time constants by Nelder-Mead
%   from a grid start; tau2 = Tau2MinRatio * tau1 * (1 + exp(u)) keeps tau2 > 3 tau1) and
%   weights every sample by its time step, so the 0.1 s logging of the last minute before
%   the next onset does not dominate the 1 s logging of the rest. Without duration_s the
%   pulse is assumed saturated (factor 1) and a warning bms_engine:ident:noPulseDuration is
%   issued. With a bound tau2_max = Tau2MaxPulseRatio x Tp the time constants are instead
%   tau1 = tau2_max / Tau2MinRatio x g(a) and tau2 = Tau2MinRatio x tau1 + (tau2_max -
%   Tau2MinRatio x tau1) x g(b), g the logistic function, so that Tau2MinRatio x tau1 < tau2
%   < tau2_max for every (a, b) in exact arithmetic; in floating point g rounds to 1 for a
%   large argument, so the bounds that hold are Tau2MinRatio x tau1 <= tau2 <= tau2_max, up
%   to about one unit in the last place (the callers that check the upper bound allow 1e-12
%   relative). The start is the grid of the free fit restricted to the bound plus, for every
%   tau1 of the grid, a pair with tau2 close to the bound (fit_two_exp_bounded says which).
%
%   SOC assignment: R0 belongs to the SOC at the onset (pulses.soc). The relaxation happens
%   after the pulse charge has moved, so the RC values belong to the relaxation SOC
%     soc_relax = soc + i_pulse * Tp / 3600 / capacity
%   (without duration_s or capacity: soc_relax = soc, with a warning).
%
%   fit.soc_bp, fit.r0_ohm: onset SOC and R0 of every pulse, sorted by SOC.
%   Per pulse, sorted by the relaxation SOC fit.soc_rc_bp (interpolate RC values over
%   fit.soc_rc_bp, never over fit.soc_bp; use only the pulses with fit.rc_used):
%     fit.rc_used (false for a pulse shorter than MinDurationFraction x nominal; its RC
%     values are NaN), fit.r1_ohm, fit.tau1_s, fit.rmse_relax_mv, fit.amp_v, fit.sat_factor
%     (1 / (1 - exp(-Tp / tau1))), fit.r1_saturated_ohm (A / i_pulse), fit.duration_s (one
%     pair), and fit.two_rc = struct with r_ohm (2 x n), tau_s (2 x n), amp_v (2 x n),
%     sat_factor (2 x n), rmse_relax_mv (1 x n, time-weighted), window_s (1 x n), v_inf (1 x n).
%   fit.soc_rc_lowest_used (lowest relaxation SOC of a used pulse: RC tables are held flat
%   below it), fit.nominal_duration_s, fit.n_rc_excluded, fit.capacity_ah (used for the SOC
%   shift), fit.capacity_source, fit.n_pulses, fit.tau2_max_pulse_ratio and
%   fit.saturation_factor_max (the two options as used; the saturation factors returned are
%   the capped ones).

arguments
    pulses struct
    opts.FitRC (1, 1) logical = true
    opts.RelaxWindowS (1, 1) double = 600
    opts.FitRC2 (1, 1) logical = true
    opts.RelaxWindow2S (1, 1) double = 3600
    opts.Tau2MinRatio (1, 1) double = 3
    opts.MinDurationFraction (1, 1) double = 0.9
    opts.CapacityAh (1, 1) double = NaN
    opts.SaturationCorrection (1, 1) logical = true
    opts.RelaxSocShift (1, 1) logical = true
    opts.Tau2MaxPulseRatio (1, 1) double = Inf
    opts.SaturationFactorMax (1, 1) double = Inf
end
assert(opts.Tau2MaxPulseRatio > 0, "bms_engine:ident:pulseOptions", "fit_pulses: Tau2MaxPulseRatio must be positive (Inf: no bound)");
assert(opts.SaturationFactorMax >= 1, "bms_engine:ident:pulseOptions", "fit_pulses: SaturationFactorMax must be at least 1 (Inf: no cap)");
bound_on = isfinite(opts.Tau2MaxPulseRatio);        % false: the fit as it was
cap_on = isfinite(opts.SaturationFactorMax);        % false: the saturation factors as they were

n = numel(pulses);
soc = zeros(1, n);
r0 = zeros(1, n);
r1 = nan(1, n);
r1_sat = nan(1, n);
tau = nan(1, n);
res = nan(1, n);
amp = nan(1, n);
fac = ones(1, n);
i_p = zeros(1, n);
r2c = nan(2, n);
tau2c = nan(2, n);
amp2c = nan(2, n);
fac2c = ones(2, n);
res2c = nan(1, n);
win2c = nan(1, n);
vinf2c = nan(1, n);
has_dur = isfield(pulses, "duration_s");
dur = nan(1, n);
for k = 1:n
    soc(k) = pulses(k).soc;
    i_p(k) = pulses(k).i_pulse;
    if has_dur && ~isempty(pulses(k).duration_s)
        dur(k) = pulses(k).duration_s;
    end
end
if opts.FitRC && any(isnan(dur)) && opts.SaturationCorrection
    warning("bms_engine:ident:noPulseDuration", ...
        "fit_pulses: pulses without duration_s; R1 assumes a saturated RC voltage and the relaxation SOC equals the onset SOC");
end

% pulses shorter than MinDurationFraction x the nominal (median) duration do not enter the RC fits
nominal = median(dur, "omitnan");
use_rc = true(1, n);
if ~isnan(nominal)
    use_rc = ~(dur < opts.MinDurationFraction * nominal);         % NaN duration: kept
end

% capacity of the SOC axis (for the relaxation SOC shift)
cap = opts.CapacityAh;
cap_src = "opts.CapacityAh";
if isnan(cap) && n >= 2 && all(~isnan(dur))
    dq = -i_p(1:end - 1) .* dur(1:end - 1) / 3600;          % Ah moved by pulse k (> 0 for a discharge pulse)
    ds = soc(1:end - 1) - soc(2:end);                      % SOC step from onset k to onset k + 1
    ok = abs(ds) > 1e-6;
    if any(ok)
        cap = median(dq(ok) ./ ds(ok));
        cap_src = "estimated: median of pulse charge / SOC step between consecutive onsets";
    end
end
if isnan(cap)
    cap_src = "none";
end

fmin = optimset("Display", "off", "MaxFunEvals", 4000, "MaxIter", 4000, "TolX", 1e-8, "TolFun", 1e-12);
for k = 1:n
    p = pulses(k);
    r0(k) = abs((p.v_step - p.v_before) / p.i_pulse);
    if ~(opts.FitRC && use_rc(k) && isfield(p, "t_relax") && numel(p.t_relax) > 10)
        continue
    end
    % ---- one pair over the first RelaxWindowS
    tr = p.t_relax(:);
    vr = p.v_relax(:);
    m = tr <= opts.RelaxWindowS;
    t1 = tr(m);
    v1 = vr(m);
    v_inf0 = v1(end);
    amp0 = v1(1) - v_inf0;
    x0 = [v_inf0, amp0, max(t1(end) / 5, 1)];
    cost = @(x) sum((v1 - (x(1) + x(2) * exp(-t1 / max(x(3), 1e-3)))).^2);
    x = fminsearch(cost, x0, fmin);
    tau(k) = max(x(3), 1e-3);
    amp(k) = x(2);
    r1_sat(k) = x(2) / p.i_pulse;                      % signed: a negative value flags a wrong-direction relaxation
    if opts.SaturationCorrection && ~isnan(dur(k))
        fac(k) = 1 / (1 - exp(-dur(k) / tau(k)));
        if cap_on
            fac(k) = min(fac(k), opts.SaturationFactorMax);
        end
    end
    r1(k) = r1_sat(k) * fac(k);
    res(k) = sqrt(cost(x) / numel(v1)) * 1e3;

    % ---- two pairs over the whole rest (up to RelaxWindow2S)
    if opts.FitRC2
        m2 = tr <= opts.RelaxWindow2S;
        tau2_max = inf;                                 % Inf: the fit as it was
        if bound_on && ~isnan(dur(k))
            tau2_max = opts.Tau2MaxPulseRatio * dur(k);
        end
        f2 = fit_two_exp(tr(m2), vr(m2), sign(p.i_pulse), opts.Tau2MinRatio, tau2_max);
        tau2c(:, k) = f2.tau(:);
        amp2c(:, k) = f2.amp(:);
        if opts.SaturationCorrection && ~isnan(dur(k))
            fac2c(:, k) = 1 ./ (1 - exp(-dur(k) ./ f2.tau(:)));
            if cap_on
                fac2c(:, k) = min(fac2c(:, k), opts.SaturationFactorMax);
            end
        end
        r2c(:, k) = f2.amp(:) / p.i_pulse .* fac2c(:, k);
        res2c(k) = f2.rmse_mv;
        win2c(k) = tr(find(m2, 1, "last"));
        vinf2c(k) = f2.v_inf;
    end
end

soc_rc = soc;
if opts.RelaxSocShift && ~isnan(cap)
    shift = i_p .* dur / 3600 / cap;                      % < 0 for a discharge pulse
    shift(isnan(shift)) = 0;
    soc_rc = soc + shift;
elseif opts.FitRC && opts.RelaxSocShift
    warning("bms_engine:ident:noRelaxSoc", "fit_pulses: no capacity or pulse duration; relaxation SOC = onset SOC");
end

[soc_s, order] = sort(soc);
[soc_rc_s, o] = sort(soc_rc);
two = struct("r_ohm", r2c(:, o), "tau_s", tau2c(:, o), "amp_v", amp2c(:, o), "sat_factor", fac2c(:, o), ...
    "rmse_relax_mv", res2c(o), "window_s", win2c(o), "v_inf", vinf2c(o), "tau2_min_ratio", opts.Tau2MinRatio, ...
    "relax_window_s", opts.RelaxWindow2S, "fitted", opts.FitRC2 && opts.FitRC);
used_s = use_rc(o);
lowest = min(soc_rc_s(used_s));
if isempty(lowest)
    lowest = NaN;
end
fit = struct("soc_bp", soc_s, "r0_ohm", r0(order), ...
    "soc_rc_bp", soc_rc_s, "rc_used", used_s, "r1_ohm", r1(o), "tau1_s", tau(o), "rmse_relax_mv", res(o), ...
    "amp_v", amp(o), "sat_factor", fac(o), "r1_saturated_ohm", r1_sat(o), ...
    "duration_s", dur(o), "two_rc", two, "soc_rc_lowest_used", lowest, "nominal_duration_s", nominal, ...
    "min_duration_fraction", opts.MinDurationFraction, "n_rc_excluded", nnz(~use_rc), ...
    "capacity_ah", cap, "capacity_source", cap_src, "n_pulses", n, ...
    "saturation_correction", opts.SaturationCorrection, "relax_soc_shift", opts.RelaxSocShift, ...
    "tau2_max_pulse_ratio", opts.Tau2MaxPulseRatio, "saturation_factor_max", opts.SaturationFactorMax);
end


function f = fit_two_exp(t, v, s, ratio_min, tau2_max)
%FIT_TWO_EXP v = v_inf + A1 exp(-t/tau1) + A2 exp(-t/tau2), tau2 > ratio_min * tau1,
%   s * A_k >= 0 (s = sign of the pulse current, so that R_k >= 0), time-step weights.
%   tau2_max = Inf: the fit as it was (tau2 not bounded above); a finite tau2_max: the
%   bounded fit of fit_two_exp_bounded, ratio_min * tau1 < tau2 <= tau2_max.
t = t(:);
v = v(:);
if s == 0
    s = -1;
end
dtw = [diff(t); 0];
dtw(end) = dtw(max(end - 1, 1));
w = sqrt(max(dtw, 0) / sum(dtw));
v_ref = v(end);
y = (v - v_ref) .* w;                           % offset removed; the constant term stays free in sign
span = max(t(end), 1);
taus1 = logspace(log10(0.5), log10(span / 4), 16);
ratios = [4 6 10 20 40 100 300];
if isfinite(tau2_max)
    f = fit_two_exp_bounded(t, y, w, s, ratio_min, tau2_max, taus1, ratios, v_ref);
    return
end
best = struct("sse", inf, "x", [0 0]);
for a = taus1
    for r = ratios
        if r * a > 50 * span
            continue
        end
        x = [log(a), log(r / ratio_min - 1)];
        sse = sse_of(x, t, y, w, s, ratio_min);
        if sse < best.sse
            best = struct("sse", sse, "x", x);
        end
    end
end
obj = @(x) sse_of(x, t, y, w, s, ratio_min);
x = fminsearch(obj, best.x, optimset("Display", "off", "MaxFunEvals", 2000, "MaxIter", 2000, "TolX", 1e-7, "TolFun", 1e-14));
[sse, c] = sse_of(x, t, y, w, s, ratio_min);
tau1 = exp(x(1));
tau2 = ratio_min * tau1 * (1 + exp(x(2)));
f = struct("tau", [tau1, tau2], "amp", [c(2), c(3)], "v_inf", v_ref + c(1), ...
    "rmse_mv", sqrt(sse) * 1e3);                % weights sum to 1: sqrt(sse) is the time-weighted RMS
end


function [sse, c] = sse_of(x, t, y, w, s, ratio_min)
tau1 = exp(x(1));
tau2 = ratio_min * tau1 * (1 + exp(x(2)));
e1 = exp(-t / tau1);
e2 = exp(-t / tau2);
% the constant term is free in sign: two non-negative columns (+1, -1)
B = [w, -w, s * e1 .* w, s * e2 .* w];
z = lsqnonneg(B, y);
c = [z(1) - z(2); s * z(3); s * z(4)];
r = y - B * z;
sse = sum(r.^2);
end


function f = fit_two_exp_bounded(t, y, w, s, ratio_min, tau2_max, taus1, ratios, v_ref)
%FIT_TWO_EXP_BOUNDED The two-exponential fit with ratio_min * tau1 < tau2 <= tau2_max.
%   Same model, weights, amplitude solution (non-negative least squares) and optimiser
%   settings as the unbounded fit; only the two time constants are parameterised so that the
%   bound holds for every x (bounded_taus; strict at the lower end in exact arithmetic only).
%   Start: the candidate with the smallest residual among, for every tau1 = a of the grid
%   taus1 with ratio_min * a < tau2_max (room for tau2 below the bound),
%     - tau2 = r * a for every r of ratios with ratio_min * a < r * a <= tau2_max: the grid of
%       the unbounded fit inside the bound, without its limit r * a <= 50 x span (which the
%       bound takes over), so with more pairs than that grid when tau2_max > 50 x span
%     - tau2 at 99.9 % of the way from ratio_min * a to tau2_max: the start "on the bound",
%       which the logistic reaches only at x = Inf; every candidate above 99.9 % (a ratio pair
%       with r * a = tau2_max among them) starts there
%   When no tau1 of the grid leaves room (tau2_max <= ratio_min x its smallest tau1, which is
%   0.5 s for a rest of 2 s or more) or no candidate has a residual below Inf, the start is
%   x = [0 0], the middle of the allowed region.
best = struct("sse", inf, "x", [0 0]);              % x = [0 0]: tau1 = tau2_max / (2 ratio_min), tau2 halfway between ratio_min * tau1 and the bound
for a = taus1
    if ratio_min * a >= tau2_max
        continue                                    % tau1 must leave room for tau2 below the bound
    end
    for tau2 = [ratios * a, tau2_max]
        if tau2 <= ratio_min * a || tau2 > tau2_max
            continue
        end
        frac = min((tau2 - ratio_min * a) / (tau2_max - ratio_min * a), 0.999);   % at most 99.9 % of the way: the start "on the bound"
        x = [-log(tau2_max / (ratio_min * a) - 1), -log(1 / frac - 1)];
        [t1, t2] = bounded_taus(x, ratio_min, tau2_max);
        sse = sse_of_taus(t1, t2, t, y, w, s);
        if sse < best.sse
            best = struct("sse", sse, "x", x);
        end
    end
end
obj = @(x) sse_of_x_bounded(x, t, y, w, s, ratio_min, tau2_max);
x = fminsearch(obj, best.x, optimset("Display", "off", "MaxFunEvals", 2000, "MaxIter", 2000, "TolX", 1e-7, "TolFun", 1e-14));
[tau1, tau2] = bounded_taus(x, ratio_min, tau2_max);
[sse, c] = sse_of_taus(tau1, tau2, t, y, w, s);
f = struct("tau", [tau1, tau2], "amp", [c(2), c(3)], "v_inf", v_ref + c(1), ...
    "rmse_mv", sqrt(sse) * 1e3);
end


function [tau1, tau2] = bounded_taus(x, ratio_min, tau2_max)
% For every real x, in exact arithmetic: 0 < tau1 < tau2_max / ratio_min and
% ratio_min * tau1 < tau2 < tau2_max. In floating point the logistic 1 / (1 + exp(-x)) rounds
% to 1 above x of about 37 and to 0 below about -710, and the products and sums round, so
% what holds is 0 <= tau1 <= tau2_max / ratio_min and ratio_min * tau1 <= tau2 <= tau2_max,
% each up to about one unit in the last place; callers that check the bound allow for it
tau1 = tau2_max / ratio_min / (1 + exp(-x(1)));
tau2 = ratio_min * tau1 + (tau2_max - ratio_min * tau1) / (1 + exp(-x(2)));
end


function sse = sse_of_x_bounded(x, t, y, w, s, ratio_min, tau2_max)
[tau1, tau2] = bounded_taus(x, ratio_min, tau2_max);
sse = sse_of_taus(tau1, tau2, t, y, w, s);
end


function [sse, c] = sse_of_taus(tau1, tau2, t, y, w, s)
% the residual of sse_of for given time constants (same columns, same solver)
e1 = exp(-t / tau1);
e2 = exp(-t / tau2);
B = [w, -w, s * e1 .* w, s * e2 .* w];
z = lsqnonneg(B, y);
c = [z(1) - z(2); s * z(3); s * z(4)];
r = y - B * z;
sse = sum(r.^2);
end
