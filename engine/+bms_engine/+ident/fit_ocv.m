function [soc_bp, ocv_v, capacity_ah] = fit_ocv(rec, opts)
%FIT_OCV Pseudo-OCV(SOC) table and capacity from a low-rate (C/10 or slower) record.
%   [soc_bp, ocv_v, capacity_ah] = bms_engine.ident.fit_ocv(rec)
%   rec.t [s], rec.i [A] (+charge/-discharge), rec.v [V]; a full discharge (or charge).
%   opts.NumBreakpoints (default 21), opts.R0Correction (Ohm, default 0: the IR drop at
%   C/10 is small; stage S2+ can pass the identified R0 to remove it), opts.ChargeRecord
%   (optional second record; the OCV is then the average of charge and discharge curves,
%   which is what stage S4 does to cancel hysteresis).
%
%   Capacity = charge moved over the record (Ah). SOC is counted from the end of the
%   discharge (SOC 0 at the cut-off) so that the table is anchored at the measured bounds.

arguments
    rec struct
    opts.NumBreakpoints (1, 1) double = 21
    opts.R0Correction (1, 1) double = 0
    opts.ChargeRecord = []
end

[soc_d, v_d, cap_d] = curve(rec, opts.R0Correction, "discharge");
capacity_ah = cap_d;
soc_bp = linspace(0, 1, opts.NumBreakpoints);
ocv_v = interp1(soc_d, v_d, soc_bp, "linear", "extrap");
if ~isempty(opts.ChargeRecord)
    [soc_c, v_c, cap_c] = curve(opts.ChargeRecord, opts.R0Correction, "charge");
    ocv_c = interp1(soc_c, v_c, soc_bp, "linear", "extrap");
    ocv_v = 0.5 * (ocv_v + ocv_c);
    capacity_ah = 0.5 * (cap_d + cap_c);
end
ocv_v = ocv_v(:)';
soc_bp = soc_bp(:)';
end


function [soc, v, cap_ah] = curve(rec, r0, direction)
t = rec.t(:);
i = rec.i(:);
v = rec.v(:);
dq = [0; cumsum(0.5 * (i(1:end - 1) + i(2:end)) .* diff(t))] / 3600;   % Ah moved (+charge)
cap_ah = abs(dq(end) - dq(1));
if direction == "discharge"
    soc = (dq - dq(end)) / cap_ah;          % 1 at the start, 0 at the cut-off
else
    soc = (dq - dq(1)) / cap_ah;            % 0 at the start, 1 at the end
end
v = v - r0 * i;                             % remove the ohmic drop (0 unless R0 given)
[soc, order] = sort(soc);
v = v(order);
[soc, iu] = unique(soc);
v = v(iu);
end
