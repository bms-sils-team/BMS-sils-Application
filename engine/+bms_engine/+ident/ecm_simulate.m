function [v, soc, st] = ecm_simulate(p, t, i, soc0, h0)
%ECM_SIMULATE Terminal voltage of an equivalent-circuit cell model (OCV + R0 + 0..2 RC [+ hysteresis]).
%   [v, soc] = bms_engine.ident.ecm_simulate(p, t, i, soc0)
%   [v, soc, st] = bms_engine.ident.ecm_simulate(p, t, i, soc0, h0)
%
%   The model is the Simscape Battery R2026a "Battery Equivalent Circuit" cell
%   (batt.cells.batteryRCEquivalentCircuitTableBased with constant temperature, no current
%   dependence, no self-discharge, no aging, HysteresisModel none | oneStateModel):
%     v       = OCV(SOC) + h * Mmax(SOC) + sign(i) * Minst(SOC) + R0(SOC) * i + sum_j v_j
%     dSOC/dt = i / Q                                       (Q = capacity_ah * 3600 [A s])
%     tau_j(SOC) * dv_j/dt + v_j = R_j(SOC) * i             (j = 1..n_rc)
%     dh/dt   = rate(SOC) / Q * (i - |i| * h)               (one-state hysteresis, h in [-1, 1])
%   Sign convention: i [A] +charge / -discharge. While charging h tends to +1 (OCV raised by
%   up to Mmax), while discharging to -1; sign(0) = 0, so the instantaneous term vanishes
%   at rest. rate is dimensionless: h moves by about rate * (charge passed / Q).
%
%   p (struct):
%     capacity_ah, soc_bp (1xN), ocv_v (1xN), r0_ohm (1xN)                         (required)
%     RC pairs, by precedence:
%       n_rc (0, 1 or 2) with r_rc_ohm, tau_rc_s (n_rc x N); n_rc = 1 may instead use
%         r1_ohm, tau1_s (1xN)
%       has_rc (v1): false -> no RC; true -> r_rc_ohm / tau_rc_s if present, else r1_ohm / tau1_s
%       neither: r_rc_ohm / tau_rc_s if present (one row per pair), else no RC
%     hysteresis (optional struct): model "none" | "oneStateModel", max_v and
%       instantaneous_v (1xN or scalar, V, >= 0), rate (scalar or 1xN, > 0),
%       initial_state (in [-1, 1], default 0)
%     temp_bp_k (1xM) and temperature_k (default 298.15): used only when ocv_v / r0_ohm is
%       an N x M table, which is then interpolated linearly over temperature (clamped)
%   t [s] (column), i [A] (column), soc0 initial SOC, h0 initial hysteresis state
%   (optional; overrides p.hysteresis.initial_state).
%
%   Discretisation (unchanged from v1 for OCV, R0 and RC): the current i(k-1) is held over
%   [t(k-1), t(k)]; SOC is Coulomb counted on the same grid (clamped to [0, 1]); each RC
%   state is advanced with the exact zero-order-hold step a = exp(-dt / tau_j(SOC(k))),
%   v_j(k) = a v_j(k-1) + (1 - a) R_j(SOC(k)) i(k-1); the hysteresis state with its exact
%   step for a constant current, h(k) = s + (h(k-1) - s) exp(-rate |i(k-1)| dt / Q),
%   s = sign(i(k-1)), rate at the mid-step SOC. Tables are interpolated linearly in SOC
%   (linear extrapolation, as in v1; the plant tables span SOC 0..1).
%
%   st (struct): n_rc, v_rc (n x n_rc), h (n x 1), v_hyst (n x 1), hysteresis (logical).

t = t(:);
i = i(:);
n = numel(t);
assert(numel(i) == n, "bms_engine:ecm", "t and i must have the same length");
soc = zeros(n, 1);
q = p.capacity_ah * 3600;
soc(1) = soc0;
for k = 2:n
    dt = t(k) - t(k - 1);
    soc(k) = min(max(soc(k - 1) + i(k - 1) * dt / q, 0), 1);
end
bp = p.soc_bp(:)';
nb = numel(bp);
ocv = interp1(bp, table_at_temperature(p, p.ocv_v, nb), soc, "linear", "extrap");
r0 = interp1(bp, table_at_temperature(p, p.r0_ohm, nb), soc, "linear", "extrap");

% ---- RC pairs (exact ZOH)
[r_rc, tau_rc] = rc_tables(p, nb);
n_rc = size(r_rc, 1);
v_rc = zeros(n, n_rc);
for j = 1:n_rc
    rj = interp1(bp, r_rc(j, :), soc, "linear", "extrap");
    tauj = interp1(bp, tau_rc(j, :), soc, "linear", "extrap");
    vj = 0;
    for k = 2:n
        dt = t(k) - t(k - 1);
        a = exp(-dt / tauj(k));
        vj = a * vj + (1 - a) * rj(k) * i(k - 1);
        v_rc(k, j) = vj;
    end
end

% ---- one-state hysteresis (exact step for a held current)
hy = hysteresis_params(p, nb);
h = zeros(n, 1);
v_hyst = zeros(n, 1);
if hy.on
    if nargin >= 5 && ~isempty(h0)
        h(1) = h0;
    else
        h(1) = hy.initial_state;
    end
    assert(abs(h(1)) <= 1, "bms_engine:ecm", "initial hysteresis state %g outside [-1, 1]", h(1));
    rate = interp1(bp, hy.rate, 0.5 * (soc(1:end - 1) + soc(2:end)), "linear", "extrap");
    for k = 2:n
        s = sign(i(k - 1));
        h(k) = s + (h(k - 1) - s) * exp(-rate(k - 1) * abs(i(k - 1)) * (t(k) - t(k - 1)) / q);
    end
    mmax = interp1(bp, hy.max_v, soc, "linear", "extrap");
    minst = interp1(bp, hy.instantaneous_v, soc, "linear", "extrap");
    v_hyst = h .* mmax + sign(i) .* minst;
end

v = ocv + r0 .* i + sum(v_rc, 2) + v_hyst;
st = struct("n_rc", n_rc, "v_rc", v_rc, "h", h, "v_hyst", v_hyst, "hysteresis", hy.on);
end


function [r, tau] = rc_tables(p, nb)
% n_rc x N RC tables from the v2 fields (n_rc, r_rc_ohm, tau_rc_s) or the v1 fields
has_v2 = isfield(p, "r_rc_ohm") && ~isempty(p.r_rc_ohm);
has_v1 = isfield(p, "r1_ohm") && ~isempty(p.r1_ohm);
if isfield(p, "n_rc") && ~isempty(p.n_rc)
    n_rc = double(p.n_rc);
elseif isfield(p, "has_rc") && ~isempty(p.has_rc)
    n_rc = double(logical(p.has_rc));
    if n_rc == 1 && has_v2
        n_rc = size(as_rows(p.r_rc_ohm, nb), 1);
    end
elseif has_v2
    n_rc = size(as_rows(p.r_rc_ohm, nb), 1);
else
    n_rc = 0;
end
assert(any(n_rc == [0 1 2]), "bms_engine:ecm", "n_rc must be 0, 1 or 2 (got %g)", n_rc);
if n_rc == 0
    r = zeros(0, nb);
    tau = zeros(0, nb);
    return
end
if has_v2
    r = as_rows(p.r_rc_ohm, nb);
    tau = as_rows(p.tau_rc_s, nb);
else
    assert(n_rc == 1 && has_v1, "bms_engine:ecm", "n_rc = %d needs r_rc_ohm / tau_rc_s (n_rc x N)", n_rc);
    r = double(p.r1_ohm(:)');
    tau = double(p.tau1_s(:)');
end
assert(size(r, 1) == n_rc && isequal(size(r), size(tau)) && size(r, 2) == nb, ...
    "bms_engine:ecm", "RC tables must be n_rc x N (n_rc = %d, N = %d)", n_rc, nb);
assert(all(tau(:) > 0), "bms_engine:ecm", "RC time constants must be positive");
end


function m = as_rows(x, nb)
% n_rc x N; a vector of N elements is one pair (jsondecode returns 1-row matrices as columns)
x = double(x);
if isvector(x) && numel(x) == nb
    m = x(:)';
elseif size(x, 2) == nb
    m = x;
elseif size(x, 1) == nb
    m = x';
else
    error("bms_engine:ecm", "RC table of size %dx%d does not match N = %d", size(x, 1), size(x, 2), nb);
end
end


function hy = hysteresis_params(p, nb)
hy = struct("on", false, "max_v", zeros(1, nb), "instantaneous_v", zeros(1, nb), "rate", ones(1, nb), "initial_state", 0);
if ~isfield(p, "hysteresis") || isempty(p.hysteresis) || ~isstruct(p.hysteresis) || ~isfield(p.hysteresis, "model")
    return
end
model = string(p.hysteresis.model);
if model == "none" || model == ""
    return
end
assert(model == "oneStateModel", "bms_engine:ecm", "unsupported hysteresis model %s", model);
hy.on = true;
hy.max_v = expand(p.hysteresis.max_v, nb);
hy.instantaneous_v = expand(p.hysteresis.instantaneous_v, nb);
hy.rate = expand(p.hysteresis.rate, nb);
if isfield(p.hysteresis, "initial_state") && ~isempty(p.hysteresis.initial_state)
    hy.initial_state = double(p.hysteresis.initial_state);
end
assert(all(hy.max_v >= 0) && all(hy.instantaneous_v >= 0) && all(hy.rate > 0), ...
    "bms_engine:ecm", "hysteresis voltages must be >= 0 and the rate > 0");
end


function y = expand(x, nb)
x = double(x(:)');
if isscalar(x)
    y = x * ones(1, nb);
else
    assert(numel(x) == nb, "bms_engine:ecm", "hysteresis table has %d elements, expected 1 or %d", numel(x), nb);
    y = x;
end
end


function y = table_at_temperature(p, tab, nb)
% 1xN vector, or an N x M table interpolated at p.temperature_k (default 298.15 K)
if isvector(tab) && numel(tab) == nb
    y = double(tab(:)');
    return
end
assert(size(tab, 1) == nb && isfield(p, "temp_bp_k"), "bms_engine:ecm", ...
    "table must be 1xN or N x M with p.temp_bp_k");
tk = 298.15;
if isfield(p, "temperature_k") && ~isempty(p.temperature_k)
    tk = p.temperature_k;
end
tb = p.temp_bp_k(:)';
tk = min(max(tk, tb(1)), tb(end));
y = interp1(tb, double(tab)', tk, "linear");
y = y(:)';
end
