function fit = fit_pulses(pulses, opts)
%FIT_PULSES R0(SOC) from the instantaneous step of GITT/HPPC pulses and, optionally,
%   one RC pair (R1, tau1)(SOC) from the relaxation after each pulse.
%   fit = bms_engine.ident.fit_pulses(pulses)
%
%   pulses: struct array, one per pulse, fields
%     soc        SOC at the pulse (0..1)
%     i_pulse    pulse current [A] (+charge/-discharge)
%     v_before   voltage just before the current step [V]
%     v_step     voltage right after the step (first sample, ~0.1 s) [V]
%     t_relax    time since the end of the pulse [s] (column, starts at 0)
%     v_relax    voltage during the relaxation [V] (column)
%   opts.FitRC (default true), opts.RelaxWindowS (default 600: fit the first 10 minutes).
%
%   fit.soc_bp, fit.r0_ohm, fit.r1_ohm, fit.tau1_s (sorted by SOC), fit.rmse_relax_mv.

arguments
    pulses struct
    opts.FitRC (1, 1) logical = true
    opts.RelaxWindowS (1, 1) double = 600
end

n = numel(pulses);
soc = zeros(1, n);
r0 = zeros(1, n);
r1 = nan(1, n);
tau = nan(1, n);
res = nan(1, n);
for k = 1:n
    p = pulses(k);
    soc(k) = p.soc;
    r0(k) = abs((p.v_step - p.v_before) / p.i_pulse);
    if opts.FitRC && isfield(p, "t_relax") && numel(p.t_relax) > 10
        tr = p.t_relax(:);
        vr = p.v_relax(:);
        m = tr <= opts.RelaxWindowS;
        tr = tr(m);
        vr = vr(m);
        % relaxation after a pulse that ended with current i_pulse (RC voltage v1 = R1 * i_pulse
        % at the pulse end, sign convention of ecm_simulate: v = ocv + R0 * i + v1):
        %   v(t) = v_inf + i_pulse * R1 * exp(-t / tau)   (the RC voltage decays to zero)
        % so x(2) / i_pulse is R1 and must be positive (a discharge pulse relaxes upwards).
        % Assumes the RC voltage saturated during the pulse (pulse duration >> tau); for a
        % pulse of duration Tp the amplitude is R1 * i_pulse * (1 - exp(-Tp / tau)).
        v_inf0 = vr(end);
        amp0 = vr(1) - v_inf0;
        x0 = [v_inf0, amp0, max(tr(end) / 5, 1)];
        cost = @(x) sum((vr - (x(1) + x(2) * exp(-tr / max(x(3), 1e-3)))).^2);
        x = fminsearch(cost, x0, optimset("Display", "off", "MaxFunEvals", 4000, "MaxIter", 4000, "TolX", 1e-8, "TolFun", 1e-12));
        r1(k) = x(2) / p.i_pulse;            % signed: a negative value flags a wrong-direction relaxation
        tau(k) = max(x(3), 1e-3);
        res(k) = sqrt(cost(x) / numel(vr)) * 1e3;
    end
end
[soc, order] = sort(soc);
fit = struct("soc_bp", soc, "r0_ohm", r0(order), "r1_ohm", r1(order), "tau1_s", tau(order), ...
    "rmse_relax_mv", res(order), "n_pulses", n);
end
