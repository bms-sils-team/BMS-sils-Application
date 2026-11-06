function m = validate_ecm(p, holdout, opts)
%VALIDATE_ECM Accuracy of a cell parameter set on a hold-out record (never used for fitting).
%   m = bms_engine.ident.validate_ecm(p, holdout)
%   holdout.t, holdout.i, holdout.v, holdout.soc0 (initial SOC); optional
%     holdout.capacity_ah          measured low-rate capacity for the capacity-error metric
%     holdout.capacity_ref_is_fit  true when that reference is the capacity the parameter
%                                  set was fitted on (then the capacity error is tautological:
%                                  capacity_error_pct = NaN, capacity_applicable = false and
%                                  the capacity criterion is not counted)
%     holdout.capacity_ref_source  text naming the reference (copied into the reason)
%     holdout.h0                   hysteresis state at t(1) from the record's history (+1
%                                  after a charge, -1 after a discharge); used only when p
%                                  has a hysteresis model (default: p.hysteresis.initial_state)
%   opts.SocWindow (default [0.10 0.90]): the RMSE / max error are reported inside this SOC
%   window (the "core"; the ends are reported separately as max_error_ends_mv).
%
%   m.rmse_mv, m.max_abs_mv, m.max_error_ends_mv, m.capacity_error_pct, m.n_samples, the
%   pass flags against the acceptance criteria (rmse <= 20 mV, max <= 50 mV, |capacity error|
%   <= 3 %), and
%     m.window_empty       true when no sample lies inside the SOC window: rmse_mv and
%                          max_abs_mv are then NaN and pass is false (no fallback to all
%                          samples)
%     m.n_window           samples inside the window
%     m.capacity_applicable, m.capacity_na_reason
%     m.regions            struct array, one element per SOC region: bottom (soc < lo),
%                          core (lo <= soc <= hi), top (soc > hi), with fields region,
%                          soc_lo, soc_hi, n_samples, duration_s (sum of the forward time
%                          steps t(k+1) - t(k) of the samples in the region), rmse_mv,
%                          max_abs_mv (NaN when empty), soc_at_max / t_at_max_s (model
%                          SOC and time of the largest |error|), c_rate_min, c_rate_max (per-cell
%                          current / p.capacity_ah over the region's samples), pass_rmse,
%                          pass_max, pass (rmse and max; false when empty)
%     m.bins               struct array, one element per SOC bin of width opts.BinWidth
%                          (default 0.1: [0, 0.1), [0.1, 0.2), ..., [0.9, 1.0], SOC 1 in the
%                          last bin), same fields as the regions plus bin (1-based index);
%                          the input of the strict per-bin validity map (derive_validity_map)
%   SOC is the model SOC (Coulomb counting with p.capacity_ah from holdout.soc0).

arguments
    p struct
    holdout struct
    opts.SocWindow (1, 2) double = [0.10 0.90]
    opts.BinWidth (1, 1) double = 0.1
    opts.Criteria struct = struct("rmse_mv", 20, "max_abs_mv", 50, "capacity_pct", 3)
end

c = opts.Criteria;
h0 = [];                                             % hysteresis start state (stages with hysteresis only)
if isfield(holdout, "h0") && ~isempty(holdout.h0) && ~isnan(holdout.h0)
    h0 = holdout.h0;
end
[v_sim, soc] = bms_engine.ident.ecm_simulate(p, holdout.t, holdout.i, holdout.soc0, h0);
err = (v_sim - holdout.v(:)) * 1e3;
t = holdout.t(:);
i = holdout.i(:);
lo = opts.SocWindow(1);
hi = opts.SocWindow(2);
inwin = soc >= lo & soc <= hi;
m = struct();
m.window_empty = ~any(inwin);
m.n_window = nnz(inwin);
if m.window_empty
    m.rmse_mv = NaN;
    m.max_abs_mv = NaN;
else
    m.rmse_mv = sqrt(mean(err(inwin).^2));
    m.max_abs_mv = max(abs(err(inwin)));
end
m.max_error_ends_mv = max([0; abs(err(~inwin))]);
m.n_samples = numel(err);
m.soc_window = opts.SocWindow;

m.capacity_applicable = false;
m.capacity_na_reason = "";
m.capacity_error_pct = NaN;
has_cap = isfield(holdout, "capacity_ah") && ~isempty(holdout.capacity_ah) && ~isnan(holdout.capacity_ah);
is_fit = isfield(holdout, "capacity_ref_is_fit") && ~isempty(holdout.capacity_ref_is_fit) && logical(holdout.capacity_ref_is_fit);
if ~has_cap
    m.capacity_na_reason = "hold-out has no capacity reference";
elseif is_fit
    src = "";
    if isfield(holdout, "capacity_ref_source")
        src = " (" + string(holdout.capacity_ref_source) + ")";
    end
    m.capacity_na_reason = "hold-out capacity reference is the fitting capacity" + src + ": the error would be tautological";
else
    m.capacity_applicable = true;
    m.capacity_error_pct = 100 * (p.capacity_ah - holdout.capacity_ah) / holdout.capacity_ah;
end

m.pass_rmse = ~m.window_empty && m.rmse_mv <= c.rmse_mv;
m.pass_max = ~m.window_empty && m.max_abs_mv <= c.max_abs_mv;
m.pass_capacity = ~m.capacity_applicable || abs(m.capacity_error_pct) <= c.capacity_pct;
m.pass = m.pass_rmse && m.pass_max && m.pass_capacity;
m.criteria = c;

% ---- region metrics (bottom / core / top)
dt = [diff(t); 0];                                   % forward step of every sample (last: 0)
c_rate = i / p.capacity_ah;
names = ["bottom", "core", "top"];
masks = {soc < lo, inwin, soc > hi};
bounds = [0 lo; lo hi; hi 1];
regions = struct([]);
for r = 1:3
    k = masks{r};
    g = struct("region", names(r), "soc_lo", bounds(r, 1), "soc_hi", bounds(r, 2), "n_samples", nnz(k), ...
        "duration_s", sum(dt(k)), "rmse_mv", NaN, "max_abs_mv", NaN, "soc_at_max", NaN, "t_at_max_s", NaN, "c_rate_min", NaN, "c_rate_max", NaN, ...
        "pass_rmse", false, "pass_max", false, "pass", false);
    if any(k)
        g.rmse_mv = sqrt(mean(err(k).^2));
        idx = find(k);
        [g.max_abs_mv, jm] = max(abs(err(idx)));
        g.soc_at_max = soc(idx(jm));
        g.t_at_max_s = t(idx(jm));
        g.c_rate_min = min(c_rate(k));
        g.c_rate_max = max(c_rate(k));
        g.pass_rmse = g.rmse_mv <= c.rmse_mv;
        g.pass_max = g.max_abs_mv <= c.max_abs_mv;
        g.pass = g.pass_rmse && g.pass_max;
    end
    regions = [regions, g]; %#ok<AGROW>
end
m.regions = regions;

% ---- SOC bins of width opts.BinWidth (strict per-bin validity map)
nb = round(1 / opts.BinWidth);
bin_of = min(floor(soc / opts.BinWidth + 1e-9) + 1, nb);
bin_of = max(bin_of, 1);
bins = struct([]);
for b = 1:nb
    k = bin_of == b;
    g = struct("bin", b, "soc_lo", (b - 1) * opts.BinWidth, "soc_hi", b * opts.BinWidth, "n_samples", nnz(k), ...
        "duration_s", sum(dt(k)), "rmse_mv", NaN, "max_abs_mv", NaN, "soc_at_max", NaN, "t_at_max_s", NaN, "c_rate_min", NaN, "c_rate_max", NaN, ...
        "pass_rmse", false, "pass_max", false, "pass", false);
    if any(k)
        g.rmse_mv = sqrt(mean(err(k).^2));
        idx = find(k);
        [g.max_abs_mv, jm] = max(abs(err(idx)));
        g.soc_at_max = soc(idx(jm));
        g.t_at_max_s = t(idx(jm));
        g.c_rate_min = min(c_rate(k));
        g.c_rate_max = max(c_rate(k));
        g.pass_rmse = g.rmse_mv <= c.rmse_mv;
        g.pass_max = g.max_abs_mv <= c.max_abs_mv;
        g.pass = g.pass_rmse && g.pass_max;
    end
    bins = [bins, g]; %#ok<AGROW>
end
m.bins = bins;
m.bin_width = opts.BinWidth;
m.v_sim = v_sim;
m.soc = soc;
m.err_mv = err;
end
