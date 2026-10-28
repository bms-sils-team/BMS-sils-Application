function [v, soc] = ecm_simulate(p, t, i, soc0)
%ECM_SIMULATE Terminal voltage of an equivalent-circuit cell model (OCV + R0 [+ 1 RC]).
%   [v, soc] = bms_engine.ident.ecm_simulate(p, t, i, soc0)
%
%   p.capacity_ah, p.soc_bp (1xN), p.ocv_v (1xN), p.r0_ohm (1xN);
%   optional p.r1_ohm (1xN) and p.tau1_s (1xN) for one RC pair (set p.has_rc = true).
%   t [s] (column), i [A] (+charge / -discharge, column), soc0 initial SOC.
%   Coulomb counting on the same grid; RC state integrated with the exact discrete step.

t = t(:);
i = i(:);
n = numel(t);
soc = zeros(n, 1);
v = zeros(n, 1);
q = p.capacity_ah * 3600;
soc(1) = soc0;
for k = 2:n
    dt = t(k) - t(k - 1);
    soc(k) = min(max(soc(k - 1) + i(k - 1) * dt / q, 0), 1);
end
ocv = interp1(p.soc_bp, p.ocv_v, soc, "linear", "extrap");
r0 = interp1(p.soc_bp, p.r0_ohm, soc, "linear", "extrap");
has_rc = isfield(p, "has_rc") && p.has_rc;
if has_rc
    r1 = interp1(p.soc_bp, p.r1_ohm, soc, "linear", "extrap");
    tau = interp1(p.soc_bp, p.tau1_s, soc, "linear", "extrap");
    v1 = 0;
    for k = 1:n
        if k > 1
            dt = t(k) - t(k - 1);
            a = exp(-dt / tau(k));
            v1 = a * v1 + (1 - a) * r1(k) * i(k - 1);
        end
        v(k) = ocv(k) + r0(k) * i(k) + v1;
    end
else
    v = ocv + r0 .* i;
end
end
