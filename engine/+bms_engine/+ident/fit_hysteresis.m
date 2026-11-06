function hy = fit_hysteresis(p, recs, opts)
%FIT_HYSTERESIS One-state OCV hysteresis (Simscape Battery oneStateModel) on top of an RC model.
%   hy = bms_engine.ident.fit_hysteresis(p5, recs)
%
%   p     base parameter set with the dynamics that are kept: capacity_ah, soc_bp (1xN),
%         r0_ohm (1xN), RC pairs (n_rc, r_rc_ohm, tau_rc_s; see ecm_simulate). Its OCV and
%         any hysteresis field are ignored: the OCV is refitted here.
%   recs  struct array of identification records (never hold-outs), fields t, i, v, soc0
%         (model SOC at t(1)), h0 (hysteresis state at t(1), from the record's history:
%         +1 after a charge, -1 after a discharge), label.
%
%   Model (exactly the Simscape R2026a one-state model as ecm_simulate implements it, with
%   the instantaneous term Minst = 0, which is what a parallel group can run):
%     v = OCVc(SOC) + h * Mmax(SOC) + R0(SOC) * i + sum_j v_j
%     dh/dt = rate / Q * (i - |i| * h),  rate scalar (dimensionless), Q = capacity in A s
%   The R0 and RC part is simulated with the base dynamics and subtracted from the measured
%   voltage ("IR/RC corrected" voltage y). SOC and h(t) do not depend on OCVc or Mmax, so for
%   a given rate y is LINEAR in the table values: OCVc on soc_bp (linear interpolation) and
%   Mmax on the coarser knots opts.MaxKnots (linear interpolation; Mmax on soc_bp is the
%   interpolation of the knots, which are a subset of soc_bp). The tables follow from a
%   weighted linear least-squares fit with Mmax >= 0 (active set: negative knots are fixed
%   at 0 and the fit repeated) and a second-difference penalty opts.Smoothness on the Mmax
%   knots; every record carries the same total weight (1 / its sample count per sample). The
%   rate minimises the same cost: a log-spaced scan over opts.RateBounds, refined with
%   fminbnd on log(rate) between the neighbours of the best scan point.
%
%   hy: model "oneStateModel", ocv_v (1xN, the centre OCV), max_v (1xN), max_knots_soc,
%   max_knots_v, instantaneous_v 0, rate, transition_soc_95 (SOC that must pass to move h
%   95 % of the way between the branches, 3 / rate), rmse_mv (per record: S6 fit), and
%   rmse_base_mv (the base set with its own OCV and no hysteresis on the same records),
%   ocv_increasing (true when OCVc increases strictly with SOC), rate_scan (rate, cost),
%   records (label, n, soc0, h0, h_end), smoothness, method text.

arguments
    p struct
    recs struct
    opts.MaxKnots (1, :) double = [0 0.05 0.1:0.1:1]
    opts.RateBounds (1, 2) double = [0.5 2000]
    opts.NumScan (1, 1) double = 41
    opts.Smoothness (1, 1) double = 1e-3
    opts.RateSocMin (1, 1) double = 0.05
end

bp = p.soc_bp(:)';
nb = numel(bp);
kn = opts.MaxKnots(:)';
assert(all(ismember(round(kn, 12), round(bp, 12))), "bms_engine:ident:hystKnots", ...
    "fit_hysteresis: MaxKnots must be a subset of soc_bp");
q = p.capacity_ah * 3600;
base = p;
if isfield(base, "hysteresis")
    base = rmfield(base, "hysteresis");
end
recs = recs(:)';
nr = numel(recs);

% ---- IR/RC-corrected voltage, SOC and the design blocks of every record
D = struct([]);
for r = 1:nr
    x = recs(r);
    t = x.t(:);
    i = x.i(:);
    pz = base;
    pz.ocv_v = zeros(size(bp));
    [v_dyn, soc] = bms_engine.ident.ecm_simulate(pz, t, i, x.soc0);      % R0 * i + sum v_j
    [v_base, ~] = bms_engine.ident.ecm_simulate(base, t, i, x.soc0);      % base set, own OCV
    y = x.v(:) - v_dyn;
    D(r).t = t;
    D(r).i = i;
    D(r).y = y;
    D(r).soc = soc;
    D(r).h0 = x.h0;
    dt = diff(t);
    dt = [dt; dt(end)];                              % forward step of every sample
    D(r).w = dt / sum(dt);                           % time weights, total 1 per record
    D(r).win = soc >= opts.RateSocMin;
    D(r).Bo = hat(soc, bp);
    D(r).Bm = hat(soc, kn);
    D(r).rmse_base_mv = 1e3 * sqrt(mean((v_base - x.v(:)).^2));
end

% ---- second-difference penalty on the Mmax knots (non-uniform spacing)
nk = numel(kn);
P = zeros(max(nk - 2, 0), nb + nk);
for k = 2:nk - 1
    h1 = kn(k) - kn(k - 1);
    h2 = kn(k + 1) - kn(k);
    P(k - 1, nb + (k - 1:k + 1)) = 2 * [1 / (h1 * (h1 + h2)), -1 / (h1 * h2), 1 / (h2 * (h1 + h2))] * 0.01;   % curvature per (0.1 SOC)^2
end
P = sqrt(opts.Smoothness) * P;

lr_scan = linspace(log(opts.RateBounds(1)), log(opts.RateBounds(2)), opts.NumScan);
c_scan = zeros(size(lr_scan));
for k = 1:numel(lr_scan)
    [~, c_scan(k)] = solve_at(exp(lr_scan(k)), D, q, nb, nk, P);
end
[~, kb] = min(c_scan);
lo = lr_scan(max(kb - 1, 1));
hi = lr_scan(min(kb + 1, numel(lr_scan)));
[lr_best, ~] = fminbnd(@(lr) window_cost(exp(lr), D, q, nb, nk, P), lo, hi, optimset("TolX", 1e-4));
rate = exp(lr_best);
[~, ~, xs, H] = solve_at(rate, D, q, nb, nk, P);

ocv_c = xs(1:nb)';
mk = xs(nb + 1:end)';
mmax = interp1(kn, mk, bp, "linear");

% ---- fit quality per record (full S6 model through ecm_simulate)
p6 = base;
p6.ocv_v = ocv_c;
p6.hysteresis = struct("model", "oneStateModel", "max_v", mmax, "instantaneous_v", 0, "rate", rate, "initial_state", 0);
rmse = zeros(1, nr);
rec_info = struct([]);
for r = 1:nr
    x = recs(r);
    [v6, ~, st] = bms_engine.ident.ecm_simulate(p6, x.t, x.i, x.soc0, x.h0);
    rmse(r) = 1e3 * sqrt(mean((v6 - x.v(:)).^2));
    e_win = v6(D(r).win) - x.v(D(r).win);
    assert(max(abs(st.h - H{r})) < 1e-9, "bms_engine:ident:hystState", "fit_hysteresis: state trajectory differs from ecm_simulate");
    rec_info = [rec_info, struct("label", string(x.label), "n", numel(x.t), "soc0", x.soc0, "h0", x.h0, ...
        "h_end", st.h(end), "rmse_mv", rmse(r), "rmse_window_mv", 1e3 * sqrt(mean(e_win.^2)), "max_abs_window_mv", 1e3 * max(abs(e_win)), "rmse_base_mv", D(r).rmse_base_mv, "max_abs_mv", 1e3 * max(abs(v6 - x.v(:))))]; %#ok<AGROW>
end

hy = struct("model", "oneStateModel", "ocv_v", ocv_c, "max_v", mmax, "max_knots_soc", kn, "max_knots_v", mk, ...
    "instantaneous_v", 0, "rate", rate, "transition_soc_95", 3 / rate, ...
    "rmse_mv", rmse, "rmse_base_mv", [D.rmse_base_mv], "ocv_increasing", all(diff(ocv_c) > 0), ...
    "rate_scan", struct("rate", exp(lr_scan), "cost", c_scan), "records", rec_info, "smoothness", opts.Smoothness, ...
    "method", sprintf(['one-state hysteresis (Simscape oneStateModel, Minst = 0) on the base R0/RC dynamics: voltage ', ...
    'corrected by the simulated R0 * i + RC voltages, then OCVc(SOC) on %d breakpoints and Mmax(SOC) on %d knots ', ...
    '(>= 0, second-difference penalty %g) by weighted linear least squares for a given rate; rate by a log scan over ', ...
    '%g..%g and fminbnd; each record weighted equally'], nb, nk, opts.Smoothness, opts.RateBounds));
end


function c = window_cost(rate, D, q, nb, nk, P)
[~, c] = solve_at(rate, D, q, nb, nk, P);
end


function [c, c_win, xs, H] = solve_at(rate, D, q, nb, nk, P)
% cost (weighted residual sum + penalty) of the best tables for this rate, and the weighted
% residual sum over the rate window (samples with SOC >= RateSocMin)
A = [];
b = [];
win = [];
H = cell(1, numel(D));
for r = 1:numel(D)
    h = state(D(r).i, D(r).t, D(r).h0, rate, q);
    H{r} = h;
    sw = sqrt(D(r).w);
    A = [A; sw .* [D(r).Bo, h .* D(r).Bm]]; %#ok<AGROW>
    b = [b; sw .* D(r).y]; %#ok<AGROW>
    win = [win; D(r).win]; %#ok<AGROW>
end
n_data = numel(b);
A = [A; P];
b = [b; zeros(size(P, 1), 1)];
free = true(1, nb + nk);
xs = zeros(nb + nk, 1);
for it = 1:nk + 1
    xs(:) = 0;
    xs(free) = A(:, free) \ b;
    neg = find(xs(nb + 1:end) < 0) + nb;
    if isempty(neg)
        break
    end
    free(neg) = false;
end
res = A * xs - b;
c = sum(res.^2);
c_win = sum(res(logical(win)).^2);
assert(numel(win) == n_data);
end


function h = state(i, t, h0, rate, q)
% exact one-state step for a held current, as ecm_simulate (scalar rate)
n = numel(t);
h = zeros(n, 1);
h(1) = h0;
for k = 2:n
    s = sign(i(k - 1));
    h(k) = s + (h(k - 1) - s) * exp(-rate * abs(i(k - 1)) * (t(k) - t(k - 1)) / q);
end
end


function B = hat(s, x)
% linear-interpolation weights of the values at the knots x for the points s (n x numel(x))
x = x(:);
s = min(max(s(:), x(1)), x(end));
n = numel(s);
j = discretize(s, x);
j(isnan(j)) = numel(x) - 1;
j = min(j, numel(x) - 1);
w = (s - x(j)) ./ (x(j + 1) - x(j));
B = zeros(n, numel(x));
B(sub2ind(size(B), (1:n)', j)) = 1 - w;
B(sub2ind(size(B), (1:n)', j + 1)) = w;
end
