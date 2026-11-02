function fit = fit_pulses(pulses, opts)
%FIT_PULSES R0(SOC) from the instantaneous step of GITT/HPPC pulses and, optionally,
%   one RC pair (R1, tau1)(SOC) from the relaxation after each pulse.
%   fit = bms_engine.ident.fit_pulses(pulses)
%   fit = bms_engine.ident.fit_pulses(pulses, CapacityAh = 4.86)
%
%   pulses: struct array, one per pulse, fields
%     soc        SOC at the pulse onset (0..1)
%     i_pulse    pulse current [A] (+charge/-discharge)
%     v_before   voltage just before the current step [V]
%     v_step     voltage right after the step (first sample, ~0.1 s) [V]
%     t_relax    time since the end of the pulse [s] (column, starts at 0)
%     v_relax    voltage during the relaxation [V] (column)
%     duration_s pulse duration Tp [s] (onset sample to the first rest sample); optional, see
%                below
%   opts.FitRC (default true), opts.RelaxWindowS (default 600: fit the first 10 minutes),
%   opts.CapacityAh (capacity of the pulses' SOC axis; default NaN = estimated from the SOC
%   steps between consecutive pulses), opts.SaturationCorrection (default true) and
%   opts.RelaxSocShift (default true) switch the two corrections below off for sensitivity
%   runs only.
%
%   Relaxation model (sign convention of ecm_simulate, v = ocv + R0 * i + v1). During a pulse
%   of duration Tp from a rested state the RC voltage grows to v1(Tp) = R1 * i_pulse *
%   (1 - exp(-Tp / tau1)) and then decays: v(t) = v_inf + A * exp(-t / tau1) with
%   A = v1(Tp). Hence
%     R1 = A / (i_pulse * (1 - exp(-Tp / tau1)))      (saturation correction)
%   A discharge pulse relaxes upwards, so R1 > 0; a negative value flags a wrong-direction
%   relaxation. Without duration_s the pulse is assumed saturated (factor 1) and a warning
%   bms_engine:ident:noPulseDuration is issued.
%
%   SOC assignment: R0 belongs to the SOC at the onset (pulses.soc). The relaxation happens
%   after the pulse charge has moved, so R1 and tau1 belong to the relaxation SOC
%     soc_relax = soc + i_pulse * Tp / 3600 / capacity
%   (without duration_s or capacity: soc_relax = soc, with a warning).
%
%   fit.soc_bp, fit.r0_ohm: onset SOC and R0, sorted by SOC.
%   fit.soc_rc_bp, fit.r1_ohm, fit.tau1_s, fit.rmse_relax_mv, fit.amp_v, fit.sat_factor
%   (1 / (1 - exp(-Tp / tau1))), fit.r1_saturated_ohm (A / i_pulse, the uncorrected value),
%   fit.duration_s: per pulse, sorted by the relaxation SOC fit.soc_rc_bp. Interpolate R1 and
%   tau1 over fit.soc_rc_bp, never over fit.soc_bp.
%   fit.capacity_ah (used for the SOC shift), fit.capacity_source, fit.n_pulses.

arguments
    pulses struct
    opts.FitRC (1, 1) logical = true
    opts.RelaxWindowS (1, 1) double = 600
    opts.CapacityAh (1, 1) double = NaN
    opts.SaturationCorrection (1, 1) logical = true
    opts.RelaxSocShift (1, 1) logical = true
end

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

for k = 1:n
    p = pulses(k);
    r0(k) = abs((p.v_step - p.v_before) / p.i_pulse);
    if opts.FitRC && isfield(p, "t_relax") && numel(p.t_relax) > 10
        tr = p.t_relax(:);
        vr = p.v_relax(:);
        m = tr <= opts.RelaxWindowS;
        tr = tr(m);
        vr = vr(m);
        v_inf0 = vr(end);
        amp0 = vr(1) - v_inf0;
        x0 = [v_inf0, amp0, max(tr(end) / 5, 1)];
        cost = @(x) sum((vr - (x(1) + x(2) * exp(-tr / max(x(3), 1e-3)))).^2);
        x = fminsearch(cost, x0, optimset("Display", "off", "MaxFunEvals", 4000, "MaxIter", 4000, "TolX", 1e-8, "TolFun", 1e-12));
        tau(k) = max(x(3), 1e-3);
        amp(k) = x(2);
        r1_sat(k) = x(2) / p.i_pulse;                      % signed: a negative value flags a wrong-direction relaxation
        if opts.SaturationCorrection && ~isnan(dur(k))
            fac(k) = 1 / (1 - exp(-dur(k) / tau(k)));
        end
        r1(k) = r1_sat(k) * fac(k);
        res(k) = sqrt(cost(x) / numel(vr)) * 1e3;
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
[soc_rc_s, order_rc] = sort(soc_rc);
fit = struct("soc_bp", soc_s, "r0_ohm", r0(order), ...
    "soc_rc_bp", soc_rc_s, "r1_ohm", r1(order_rc), "tau1_s", tau(order_rc), "rmse_relax_mv", res(order_rc), ...
    "amp_v", amp(order_rc), "sat_factor", fac(order_rc), "r1_saturated_ohm", r1_sat(order_rc), ...
    "duration_s", dur(order_rc), "capacity_ah", cap, "capacity_source", cap_src, "n_pulses", n, ...
    "saturation_correction", opts.SaturationCorrection, "relax_soc_shift", opts.RelaxSocShift);
end
