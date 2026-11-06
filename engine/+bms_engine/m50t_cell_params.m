function cell = m50t_cell_params(stage, opts)
%M50T_CELL_PARAMS Cell parameter set for the LG INR21700-M50T plant, by identification stage.
%   cell = bms_engine.m50t_cell_params("S0")
%   cell = bms_engine.m50t_cell_params("S3")
%   cell = bms_engine.m50t_cell_params("S6", File = "C:/tmp/plant.json")   % any plant file
%
%   Stages follow the identification study of the plan (S0..S7). S0 is the datasheet
%   baseline built here; identified stages are loaded from engine/plant/m50t_<stage>.json
%   (or from opts.File), read at call time. Both plant-file contracts are read:
%     v1: has_rc + r1_ohm, tau1_s (1xN)                          (one RC pair or none)
%     v2: n_rc (0, 1 or 2) + r_rc_ohm, tau_rc_s (n_rc x N) [+ r1_ohm, tau1_s kept for
%         n_rc >= 1], hysteresis {model, max_v, instantaneous_v, rate, initial_state}
%
%   Fields returned (units as used by the Simscape Battery "Battery Equivalent Circuit" cell):
%     capacity_ah, soc_bp (1xN), temp_bp_k (1xM), ocv_v (NxM), r0_ohm (NxM),
%     n_rc (0..2), has_rc (n_rc >= 1), r_rc_ohm, tau_rc_s (n_rc x N),
%     r1_ohm, tau1_s (1xN, when n_rc >= 1),
%     hysteresis struct {model "none" | "oneStateModel", max_v (1xN), instantaneous_v (1xN),
%       rate (1xN), initial_state} (always present; model "none" and zeros when unused),
%     harness tables (N x M, the 1xN identified vectors replicated over temperature;
%       temperature is not identified):
%       r1_table_ohm, tau1_table_s, r2_table_ohm, tau2_table_s,
%       hyst_max_table_v, hyst_inst_table_v, hyst_rate_table, hyst_initial_state
%     v_range_v [min max], stage, source, validity (struct), notes,
%     file, file_sha256 (identified stages: the plant file and the SHA-256 of the exact
%       bytes the tables were decoded from, so a run can prove which tables it simulated)
%
%   S0 declares NO validity envelope (validity is an empty struct): it was never
%   validated against measurements, so the plant validity gate reports outcome bounds on
%   S0 runs as PLANT_UNVALIDATED. The datasheet operating window is kept, for information
%   only, in operating_window.
%
%   Every harness cell has two RC pairs and the one-state hysteresis model (library
%   bms_pack_<np>p_rc2h). Parts a stage does not use get electrically negligible values:
%     RC pair j unused:  R_j = 1e-7 Ohm, tau_j = 1 s. The RC voltage is at most R_j |i|
%       = 1.5 uV at the 14.55 A datasheet maximum (0.5 uV at 1C of 4.86 A), far below the
%       1 mV resolution of the checks; R_j > 0 is required by the block (and avoids an
%       infinite C_j = tau_j / R_j); tau_j = 20 x the 0.05 s solver max step keeps the
%       extra state non-stiff and well resolved.
%     hysteresis unused: Mmax = 0 V, Minst = 0 V, rate = 1, initial state 0. The
%       hysteresis voltage h * Mmax + sign(i) * Minst is then exactly 0 (the state still
%       evolves but has no electrical effect); rate > 0 is required by the block.

arguments
    stage (1, 1) string = "S0"
    opts.File string = ""
end

repo = bms_engine.repo_root();
if strlength(opts.File) > 0
    file = opts.File;
    assert(isfile(file), "bms_engine:cellParams", "plant file %s not found", file);
else
    file = fullfile(repo, "engine", "plant", "m50t_" + lower(stage) + ".json");
end
if isfile(file)
    fid = fopen(file, "r");
    assert(fid > 0, "bms_engine:cellParams", "cannot read %s", file);
    bytes = fread(fid, inf, "uint8=>uint8");
    fclose(fid);
    cell = jsondecode(native2unicode(bytes(:)', "UTF-8"));
    % JSON has no Inf: jsonencode writes the open upper voltage bound as null, which
    % jsondecode returns as NaN; restore Inf so the plant gets [0 Inf], not [0 NaN]
    if isfield(cell, "v_range_v")
        vr = cell.v_range_v(:)';
        vr(isnan(vr)) = inf;
        cell.v_range_v = vr;
    end
    cell.soc_bp = cell.soc_bp(:)';
    cell.temp_bp_k = cell.temp_bp_k(:)';
    n = numel(cell.soc_bp);
    m = numel(cell.temp_bp_k);
    cell.ocv_v = nm_table(cell.ocv_v, n, m, "ocv_v");
    cell.r0_ohm = nm_table(cell.r0_ohm, n, m, "r0_ohm");
    cell.stage = string(stage);
    cell.source_citation = "";
    if isfield(cell, "source")
        cell.source_citation = string(cell.source);
    end
    cell.source = "file:" + file;
    cell.file = string(file);
    cell.file_sha256 = sha256_bytes(bytes);
    cell = add_rc_tables(cell);
    cell = add_hysteresis_tables(cell);
    return
end

if stage ~= "S0"
    error("bms_engine:cellParams", ...
        "Stage %s not available yet (%s missing). Run the identification study first.", stage, file);
end

% ---- S0: datasheet-only baseline (NOT identified, NOT validated) ----------------
% M50T spec Rev.0: nominal energy 18.2 Wh at the nominal 3.63 V (the spec gives no Ah
% capacity; 18.2 Wh / 3.63 V = 5.0 Ah; its C-rate currents use 1C = 4,850 mA), charge
% 4.20 V, discharge cut-off 2.50 V, AC impedance <= 25 mOhm (1 kHz). OCV approximated as
% linear in SOC between the cut-off and charge voltages; R0 as a scalar. Expect large
% errors: this stage only exists so that the closed loop runs before the identified tables
% arrive.
cell = struct();
cell.stage = "S0";
cell.source = "M50T spec Rev.0 (2018-07-16): 18.2 Wh at 3.63 V (5.0 Ah nominal), 2.50-4.20 V, AC impedance <= 25 mOhm";
cell.capacity_ah = 5.0;
cell.soc_bp = [0 0.1 0.25 0.5 0.75 0.9 1.0];
cell.temp_bp_k = [273.15 298.15 318.15];
ocv = 2.50 + (4.20 - 2.50) * cell.soc_bp(:);
cell.ocv_v = repmat(ocv, 1, numel(cell.temp_bp_k));
cell.r0_ohm = 0.025 * ones(numel(cell.soc_bp), numel(cell.temp_bp_k));
cell.n_rc = 0;
cell.has_rc = false;
cell.v_range_v = [0 inf];
% not validated: no envelope (the gate reports PLANT_UNVALIDATED); the datasheet window
% below is information only and must not be read as a validity envelope
cell.validity = struct();
cell.operating_window = struct("soc", [0 1], "temperature_c", [25 25], ...
    "current_c_rate", [-2.91 0.679], ...
    "basis", "S0: datasheet operating window at 25 C (max continuous discharge 14.55 A, charge 3.395 A); not validated against measurements");
cell.notes = "S0 baseline; replaced by identified tables (S1..S4) from Imperial M50T data";
cell = add_rc_tables(cell);
cell = add_hysteresis_tables(cell);
end


function cell = add_rc_tables(cell)
% n_rc, r_rc_ohm / tau_rc_s (n_rc x N) and the N x M harness tables of both RC pairs
R_NEGLIGIBLE_OHM = 1e-7;
TAU_NEGLIGIBLE_S = 1;
n = numel(cell.soc_bp);
m = numel(cell.temp_bp_k);
if isfield(cell, "n_rc") && ~isempty(cell.n_rc)
    n_rc = double(cell.n_rc);
elseif isfield(cell, "has_rc") && ~isempty(cell.has_rc) && logical(cell.has_rc) ...
        && isfield(cell, "r1_ohm") && isfield(cell, "tau1_s")
    n_rc = 1;                                         % v1 file with one RC pair
else
    n_rc = 0;
end
assert(any(n_rc == [0 1 2]), "bms_engine:cellParams", "n_rc must be 0, 1 or 2 (got %g)", n_rc);
if n_rc >= 1
    if isfield(cell, "r_rc_ohm") && ~isempty(cell.r_rc_ohm)
        r = rows(cell.r_rc_ohm, n, "r_rc_ohm");
        tau = rows(cell.tau_rc_s, n, "tau_rc_s");
    else
        assert(n_rc == 1 && isfield(cell, "r1_ohm") && isfield(cell, "tau1_s"), "bms_engine:cellParams", ...
            "n_rc = %d needs r_rc_ohm / tau_rc_s (n_rc x N)", n_rc);
        r = rows(cell.r1_ohm, n, "r1_ohm");
        tau = rows(cell.tau1_s, n, "tau1_s");
    end
    assert(size(r, 1) == n_rc && isequal(size(r), size(tau)), "bms_engine:cellParams", ...
        "r_rc_ohm / tau_rc_s must be n_rc x N (n_rc = %d, N = %d)", n_rc, n);
    assert(all(isfinite(r(:))) && all(r(:) > 0), "bms_engine:cellParams", "RC resistances must be finite and positive");
    assert(all(isfinite(tau(:))) && all(tau(:) > 0), "bms_engine:cellParams", "RC time constants must be finite and positive");
else
    r = zeros(0, n);
    tau = zeros(0, n);
end
cell.n_rc = n_rc;
cell.has_rc = n_rc >= 1;
cell.r_rc_ohm = r;
cell.tau_rc_s = tau;
if n_rc >= 1
    cell.r1_ohm = r(1, :);
    cell.tau1_s = tau(1, :);
end
placeholder_r = R_NEGLIGIBLE_OHM * ones(n, m);
placeholder_tau = TAU_NEGLIGIBLE_S * ones(n, m);
cell.r1_table_ohm = placeholder_r;
cell.tau1_table_s = placeholder_tau;
cell.r2_table_ohm = placeholder_r;
cell.tau2_table_s = placeholder_tau;
if n_rc >= 1
    cell.r1_table_ohm = repmat(r(1, :)', 1, m);
    cell.tau1_table_s = repmat(tau(1, :)', 1, m);
end
if n_rc >= 2
    cell.r2_table_ohm = repmat(r(2, :)', 1, m);
    cell.tau2_table_s = repmat(tau(2, :)', 1, m);
end
end


function cell = add_hysteresis_tables(cell)
% normalised hysteresis struct and the N x M harness tables (zeros when unused)
n = numel(cell.soc_bp);
m = numel(cell.temp_bp_k);
hy = struct("model", "none", "max_v", zeros(1, n), "instantaneous_v", zeros(1, n), ...
    "rate", ones(1, n), "initial_state", 0);
if isfield(cell, "hysteresis") && isstruct(cell.hysteresis) && isfield(cell.hysteresis, "model") ...
        && ~any(string(cell.hysteresis.model) == ["none", ""])
    src = cell.hysteresis;
    assert(string(src.model) == "oneStateModel", "bms_engine:cellParams", ...
        "hysteresis.model must be ""none"" or ""oneStateModel"" (got %s)", string(src.model));
    hy.model = "oneStateModel";
    hy.max_v = vec(src, "max_v", n, 0);
    hy.instantaneous_v = vec(src, "instantaneous_v", n, 0);
    hy.rate = vec(src, "rate", n, 1);
    if isfield(src, "initial_state") && ~isempty(src.initial_state)
        hy.initial_state = double(src.initial_state);
    end
    assert(all(isfinite([hy.max_v hy.instantaneous_v hy.rate])) && all(hy.max_v >= 0) ...
        && all(hy.instantaneous_v >= 0) && all(hy.rate > 0), "bms_engine:cellParams", ...
        "hysteresis: max_v and instantaneous_v must be >= 0 V, rate > 0");
    assert(abs(hy.initial_state) <= 1, "bms_engine:cellParams", "hysteresis.initial_state must be in [-1, 1]");
end
hy.model = string(hy.model);
cell.hysteresis = hy;
cell.hyst_max_table_v = repmat(hy.max_v(:), 1, m);
cell.hyst_inst_table_v = repmat(hy.instantaneous_v(:), 1, m);
cell.hyst_rate_table = repmat(hy.rate(:), 1, m);
cell.hyst_initial_state = hy.initial_state;
end


function y = vec(s, name, n, default)
if ~isfield(s, name) || isempty(s.(name))
    y = default * ones(1, n);
    return
end
x = double(s.(name)(:)');
if isscalar(x)
    y = x * ones(1, n);
else
    assert(numel(x) == n, "bms_engine:cellParams", "hysteresis.%s has %d elements, expected 1 or %d", name, numel(x), n);
    y = x;
end
end


function r = rows(x, n, name)
% n_rc x N from a JSON-decoded value (a 1-row JSON matrix or a plain vector decodes as
% a vector of N elements; 2 x N stays 2 x N; an N x n_rc layout is transposed)
x = double(x);
if isvector(x) && numel(x) == n
    r = x(:)';
elseif size(x, 2) == n
    r = x;
elseif size(x, 1) == n
    r = x';
else
    error("bms_engine:cellParams", "%s has size %dx%d, expected n_rc x %d", name, size(x, 1), size(x, 2), n);
end
end


function t = nm_table(v, n, m, name)
% N x M table; a 1xN vector is replicated over the temperature breakpoints
v = double(v);
if isequal(size(v), [n m])
    t = v;
elseif numel(v) == n
    t = repmat(v(:), 1, m);
elseif isequal(size(v), [m n])
    t = v';
else
    error("bms_engine:cellParams", "%s has size %dx%d, expected %dx%d (N x M) or 1x%d", name, size(v, 1), size(v, 2), n, m, n);
end
end


function h = sha256_bytes(bytes)
md = java.security.MessageDigest.getInstance("SHA-256");
md.update(bytes(:));
h = string(lower(reshape(dec2hex(typecast(md.digest(), "uint8"))', 1, [])));
end
