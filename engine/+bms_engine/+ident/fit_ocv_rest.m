function [soc_bp, ocv_v, capacity_ah, info] = fit_ocv_rest(rec, anchor_soc, anchor_v, opts)
%FIT_OCV_REST OCV(SOC) table: the low-rate discharge curve shifted onto rested voltages.
%   [soc_bp, ocv_v, capacity_ah, info] = bms_engine.ident.fit_ocv_rest(rec, anchor_soc, anchor_v)
%   ... = bms_engine.ident.fit_ocv_rest(rec, anchor_soc, anchor_v, SocBreakpoints = grid)
%
%   This is the OCV rule "rest", a candidate against the rule "pseudo" of the identification
%   stages S3..S5 (fit_ocv with R0Correction: the low-rate curve plus ONE constant, the mean
%   steady-state resistance times the current). Here the curve is shifted by D(SOC):
%     ocv_v(SOC) = curve(SOC) + D(SOC)
%     curve      the low-rate discharge curve exactly as fit_ocv sees it without any
%                correction (SOC counted from the end of the discharge, linear over SOC)
%     D          at an anchor: rested voltage - curve at the SOC of the anchor;
%                between two anchors linear in SOC; held constant below the lowest and above
%                the highest anchor
%   so that the table goes through every rested voltage (exactly when the SOC of the anchor
%   is a breakpoint, by linear interpolation otherwise).
%
%   rec         low-rate discharge record as for fit_ocv (t [s], i [A] +charge / -discharge, v [V])
%   anchor_soc  SOC of the rested voltages (at least one value; any order)
%   anchor_v    rested voltages [V] at these SOC values. The callers take, for every pulse
%               whose rest enters the RC fit, the mean of the last 60 s of that rest
%               (bms_engine.ident.rest_voltage) at the relaxation SOC, and the rested voltage
%               at SOC 1 when the pulse record starts rested at full charge. Voltages rested
%               after a DISCHARGE pulse lie on the discharge side of the hysteresis, like the
%               low-rate discharge curve; no hysteresis is identified here.
%   opts.SocBreakpoints, opts.NumBreakpoints  the SOC grid, as fit_ocv
%
%   capacity_ah = the charge the record moves, as fit_ocv returns it.
%   The table is NOT repaired when it comes out non-monotone: info.monotone is then false and
%   the warning bms_engine:ident:ocvNotMonotone is raised.
%   info: anchor_soc, anchor_v, anchor_curve_v, anchor_d_v (sorted by SOC; rested voltages at
%   the same SOC are averaged), n_anchors, curve_v (the uncorrected table on soc_bp), d_v (D on
%   soc_bp), d_range_v, monotone, n_bp_below / n_bp_above (breakpoints below the lowest /
%   above the highest anchor, where D is held).

arguments
    rec struct
    anchor_soc (1, :) double
    anchor_v (1, :) double
    opts.NumBreakpoints (1, 1) double = 21
    opts.SocBreakpoints double = []
end
assert(~isempty(anchor_soc) && numel(anchor_soc) == numel(anchor_v) && all(isfinite(anchor_soc)) && all(isfinite(anchor_v)), ...
    "bms_engine:ident:ocvAnchors", "fit_ocv_rest: anchor_soc and anchor_v must be finite and of equal length (at least one anchor)");

% the uncorrected curve on the SOC grid, as fit_ocv makes it
if isempty(opts.SocBreakpoints)
    [soc_bp, curve_v, capacity_ah] = bms_engine.ident.fit_ocv(rec, NumBreakpoints = opts.NumBreakpoints);
else
    [soc_bp, curve_v, capacity_ah] = bms_engine.ident.fit_ocv(rec, SocBreakpoints = opts.SocBreakpoints);
end

% anchors sorted by SOC (several rested voltages at one SOC: their mean)
[xs, ~, grp] = unique(anchor_soc(:)');
vs = accumarray(grp(:), anchor_v(:), [], @mean)';
[~, curve_a] = bms_engine.ident.fit_ocv(rec, SocBreakpoints = xs);     % the same curve at the SOC of the anchors
d_a = vs - curve_a;
if isscalar(xs)
    d_bp = d_a * ones(size(soc_bp));
else
    d_bp = interp1(xs, d_a, min(max(soc_bp, xs(1)), xs(end)), "linear");
end
ocv_v = curve_v + d_bp;

info = struct("anchor_soc", xs, "anchor_v", vs, "anchor_curve_v", curve_a, "anchor_d_v", d_a, "n_anchors", numel(xs), ...
    "curve_v", curve_v, "d_v", d_bp, "d_range_v", [min(d_a), max(d_a)], "monotone", all(diff(ocv_v) > 0), ...
    "n_bp_below", nnz(soc_bp < xs(1)), "n_bp_above", nnz(soc_bp > xs(end)));
if ~info.monotone
    k = find(diff(ocv_v) <= 0);
    warning("bms_engine:ident:ocvNotMonotone", "fit_ocv_rest: the table does not increase with SOC at %d breakpoint(s), first between SOC %.4f and %.4f; it is returned as it is", ...
        numel(k), soc_bp(k(1)), soc_bp(k(1) + 1));
end
end
