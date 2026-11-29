function v = rest_voltage(t, v_rest, opts)
%REST_VOLTAGE Rested voltage at the end of a rest: the mean of its last 60 s.
%   v = bms_engine.ident.rest_voltage(t, v_rest)
%   v = bms_engine.ident.rest_voltage(t, v_rest, SpanS = 60)
%
%   t, v_rest  time [s] and voltage [V] of the samples of one rest (any time origin, t
%              increasing; the last sample is the end of the rest)
%   opts.SpanS length of the window before the end of the rest (default 60 s)
%
%   The mean is weighted by time (trapezoid over the samples with t >= t(end) - SpanS), so
%   that a rest logged at 1 s whose last minute is logged at 0.1 s is not weighted by its
%   sample count. A rest shorter than SpanS is averaged as a whole; a single sample is
%   returned as it is; an empty rest gives NaN.
%   Used for the anchors of the OCV rule "rest" (bms_engine.ident.fit_ocv_rest).

arguments
    t double
    v_rest double
    opts.SpanS (1, 1) double = 60
end

t = t(:);
v_rest = v_rest(:);
assert(numel(t) == numel(v_rest), "bms_engine:ident:restVoltage", "rest_voltage: t and v_rest must have the same length");
if isempty(t)
    v = NaN;
    return
end
k = t >= t(end) - opts.SpanS;
tt = t(k);
vv = v_rest(k);
if numel(tt) >= 2 && tt(end) > tt(1)
    v = trapz(tt, vv) / (tt(end) - tt(1));
else
    v = vv(end);
end
end
