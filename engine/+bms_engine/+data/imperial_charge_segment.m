function seg = imperial_charge_segment(rec, opts)
%IMPERIAL_CHARGE_SEGMENT Initial CC-CV charge of an Imperial GITT record, as a record struct.
%   seg = bms_engine.data.imperial_charge_segment(rec)
%
%   The GITT files start with a 0.3C (1.5 A) CC-CV charge to 4.2 V (C/100 cut-off) followed
%   by a rest, then the discharge pulses. This returns the part from the first sample with
%   i > opts.ChargeCurrentA (default 0.1 A) to the last sample before the first discharge
%   pulse onset (found with imperial_gitt_pulses), so the segment ends rested at SOC 1.
%
%   seg.t [s] (rebased to 0), seg.i [A], seg.v [V], seg.temp_c, seg.q_ah (file column, as
%   logged), seg.n, seg.idx_range (indices into rec), seg.ah_charged (Ah moved over the
%   segment, trapezoid), seg.v_end (last sample), seg.i_end, seg.cv_end_idx /
%   seg.i_cv_cutoff / seg.v_cv_cutoff / seg.t_cv_end_s (last sample with |i| >= RestCurrentA,
%   i.e. the CV cut-off), seg.rest_s (rest after the cut-off). SOC anchoring is left to the
%   caller: the charge ends at SOC 1 after the CV phase, so soc(end) = 1 and
%   soc(k) = 1 - (ah_charged - ah(k)) / capacity_ah.

arguments
    rec struct
    opts.ChargeCurrentA (1, 1) double = 0.1
    opts.RestCurrentA (1, 1) double = 0.05
end

t = rec.t(:);
i = rec.i(:);
v = rec.v(:);
[~, info] = bms_engine.data.imperial_gitt_pulses(rec, NaN, RestCurrentA = opts.RestCurrentA);
k_end = info.before_idx(1);                        % last rest sample before the first pulse onset
k0 = find(i(1:k_end) > opts.ChargeCurrentA, 1);
assert(~isempty(k0), "bms_engine:data:noCharge", "no charge current > %.2f A before the first pulse", opts.ChargeCurrentA);
idx = k0:k_end;

seg = struct();
seg.t = t(idx) - t(k0);
seg.i = i(idx);
seg.v = v(idx);
if isfield(rec, "temp_c")
    seg.temp_c = rec.temp_c(idx);
end
if isfield(rec, "q_ah")
    seg.q_ah = rec.q_ah(idx);
end
seg.n = numel(idx);
seg.idx_range = [k0, k_end];
seg.ah_charged = trapz(seg.t, seg.i) / 3600;
seg.v_end = seg.v(end);
seg.i_end = seg.i(end);
cv = find(abs(seg.i) >= opts.RestCurrentA, 1, "last");
seg.cv_end_idx = cv;
seg.i_cv_cutoff = seg.i(cv);
seg.v_cv_cutoff = seg.v(cv);
seg.t_cv_end_s = seg.t(cv);
seg.rest_s = seg.t(end) - seg.t(cv);
seg.first_onset_idx = info.onset_idx(1);
end
