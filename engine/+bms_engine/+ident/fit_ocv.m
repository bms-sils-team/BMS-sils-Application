function [soc_bp, ocv_v, capacity_ah, info] = fit_ocv(rec, opts)
%FIT_OCV Pseudo-OCV(SOC) table and capacity from a low-rate (C/10 or slower) record.
%   [soc_bp, ocv_v, capacity_ah] = bms_engine.ident.fit_ocv(rec)
%   rec.t [s], rec.i [A] (+charge/-discharge), rec.v [V]; a full discharge (or charge).
%   opts.NumBreakpoints (default 21; ignored when opts.SocBreakpoints is given),
%   opts.SocBreakpoints (explicit strictly increasing SOC breakpoints from 0 to 1, e.g. the
%   grid refined below SOC 0.2 that identification_study uses since 2026-11-02),
%   opts.R0Correction (Ohm, default 0: the IR drop at
%   C/10 is small; stage S2+ can pass the identified R0 to remove it), opts.ChargeRecord
%   (optional second record; the OCV is then the average of charge and discharge curves,
%   which is what stage S4 does to cancel hysteresis).
%
%   Capacity = charge moved over the discharge record (Ah). SOC is counted from the end of
%   the discharge (SOC 0 at the cut-off) so that the table is anchored at the measured bounds.
%
%   Charge record anchoring: a CC-CV charge to the upper cut-off ends at SOC 1 by the SOC
%   convention of this repository, so the charge curve is anchored at its END,
%   soc = 1 - (dq(end) - dq) / cap, with cap = the DISCHARGE capacity. A charge record that
%   moves less than the whole capacity (a "partial" charge) therefore covers only the upper
%   part of the SOC axis; below its first point the averaged OCV falls back to the discharge
%   curve.
%   Full or partial is decided by charge: the charge is FULL when the Ah it moves are at least
%   opts.FullChargeFraction (default 0.98) x the C/10 discharge capacity of rec. (Before
%   2026-11-02 the start voltage was compared with the discharge cut-off; that classified the
%   0.3C charge of the Imperial GITT files, which starts from a rested 2.99 V right after a
%   discharge to the cut-off and moves 99.3 % of the capacity, as partial.) The returned
%   capacity is the mean of the two capacities only when the charge is full; for a partial
%   charge the discharge capacity is returned unchanged. The fourth output says which:
%   [soc_bp, ocv_v, capacity_ah, info] with info.charge_full, info.charge_ah,
%   info.discharge_ah, info.charge_fraction (NaN fields without a charge record).

arguments
    rec struct
    opts.NumBreakpoints (1, 1) double = 21
    opts.SocBreakpoints double = []
    opts.R0Correction (1, 1) double = 0
    opts.ChargeRecord = []
    opts.FullChargeFraction (1, 1) double = 0.98
end

[soc_d, v_d, cap_d] = curve(rec, opts.R0Correction, "discharge", NaN);
capacity_ah = cap_d;
info = struct("charge_full", NaN, "charge_ah", NaN, "discharge_ah", cap_d, "charge_fraction", NaN);
if isempty(opts.SocBreakpoints)
    soc_bp = linspace(0, 1, opts.NumBreakpoints);
else
    soc_bp = opts.SocBreakpoints(:)';
    assert(all(diff(soc_bp) > 0), "bms_engine:ident:socBreakpoints", "fit_ocv: SocBreakpoints must be strictly increasing");
end
ocv_v = interp1(soc_d, v_d, soc_bp, "linear", "extrap");
if ~isempty(opts.ChargeRecord)
    [soc_c, v_c, cap_c] = curve(opts.ChargeRecord, opts.R0Correction, "charge", cap_d);
    partial = cap_c < opts.FullChargeFraction * cap_d;
    info.charge_full = ~partial;
    info.charge_ah = cap_c;
    info.charge_fraction = cap_c / cap_d;
    ocv_c = interp1(soc_c, v_c, soc_bp, "linear", NaN);
    covered = ~isnan(ocv_c);
    ocv_v(covered) = 0.5 * (ocv_v(covered) + ocv_c(covered));
    if ~partial
        capacity_ah = 0.5 * (cap_d + cap_c);
    end
end
ocv_v = ocv_v(:)';
soc_bp = soc_bp(:)';
end


function [soc, v, cap_ah] = curve(rec, r0, direction, cap_ref)
t = rec.t(:);
i = rec.i(:);
v = rec.v(:);
dq = [0; cumsum(0.5 * (i(1:end - 1) + i(2:end)) .* diff(t))] / 3600;   % Ah moved (+charge)
cap_ah = abs(dq(end) - dq(1));
if direction == "discharge"
    soc = (dq - dq(end)) / cap_ah;          % 1 at the start, 0 at the cut-off
else
    if isnan(cap_ref)
        cap_ref = cap_ah;
    end
    soc = 1 - (dq(end) - dq) / cap_ref;     % 1 at the end of the charge (CC-CV cut-off)
end
v = v - r0 * i;                             % remove the ohmic drop (0 unless R0 given)
[soc, order] = sort(soc);
v = v(order);
[soc, iu] = unique(soc);
v = v(iu);
end
