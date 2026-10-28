function m = validate_ecm(p, holdout, opts)
%VALIDATE_ECM Accuracy of a cell parameter set on a hold-out record (never used for fitting).
%   m = bms_engine.ident.validate_ecm(p, holdout)
%   holdout.t, holdout.i, holdout.v, holdout.soc0 (initial SOC); optional holdout.capacity_ah
%   (measured low-rate capacity for the capacity-error metric).
%   opts.SocWindow (default [0.10 0.90]): the RMSE / max error are reported inside this SOC
%   window (the ends are reported separately as max_error_ends_mv).
%
%   m.rmse_mv, m.max_abs_mv, m.max_error_ends_mv, m.capacity_error_pct, m.n_samples, plus
%   the pass flags against the draft acceptance criteria of the plan (3.2b):
%   rmse <= 20 mV, max <= 50 mV, |capacity error| <= 3 %.

arguments
    p struct
    holdout struct
    opts.SocWindow (1, 2) double = [0.10 0.90]
    opts.Criteria struct = struct("rmse_mv", 20, "max_abs_mv", 50, "capacity_pct", 3)
end

[v_sim, soc] = bms_engine.ident.ecm_simulate(p, holdout.t, holdout.i, holdout.soc0);
err = (v_sim - holdout.v(:)) * 1e3;
inwin = soc >= opts.SocWindow(1) & soc <= opts.SocWindow(2);
if ~any(inwin)
    inwin = true(size(soc));
end
m = struct();
m.rmse_mv = sqrt(mean(err(inwin).^2));
m.max_abs_mv = max(abs(err(inwin)));
m.max_error_ends_mv = max([0; abs(err(~inwin))]);
m.n_samples = numel(err);
m.soc_window = opts.SocWindow;
if isfield(holdout, "capacity_ah") && ~isempty(holdout.capacity_ah)
    m.capacity_error_pct = 100 * (p.capacity_ah - holdout.capacity_ah) / holdout.capacity_ah;
else
    m.capacity_error_pct = NaN;
end
c = opts.Criteria;
m.pass_rmse = m.rmse_mv <= c.rmse_mv;
m.pass_max = m.max_abs_mv <= c.max_abs_mv;
m.pass_capacity = isnan(m.capacity_error_pct) || abs(m.capacity_error_pct) <= c.capacity_pct;
m.pass = m.pass_rmse && m.pass_max && m.pass_capacity;
m.criteria = c;
m.v_sim = v_sim;
m.soc = soc;
end
