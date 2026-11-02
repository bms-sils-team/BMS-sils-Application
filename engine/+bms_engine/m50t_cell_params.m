function cell = m50t_cell_params(stage)
%M50T_CELL_PARAMS Cell parameter set for the LG INR21700-M50T plant, by identification stage.
%   cell = bms_engine.m50t_cell_params("S0")
%   cell = bms_engine.m50t_cell_params("S3")
%
%   Stages follow the identification study of the plan (S0..S7). S0 is the datasheet
%   baseline built here; identified stages are loaded from engine/plant/m50t_<stage>.json
%   (written by bms_engine.ident.run_m50t_study), read at call time.
%
%   Fields (units as used by the Simscape Battery "Battery Equivalent Circuit" cell):
%     capacity_ah, soc_bp (1xN), temp_bp_k (1xM), ocv_v (NxM), r0_ohm (NxM),
%     has_rc (logical), r1_ohm (1xN), tau1_s (1xN) when has_rc,
%     r1_table_ohm (NxM), tau1_table_s (NxM): the RC tables the harness uses (1xN vectors
%       replicated over the temperature breakpoints; temperature is not identified),
%     v_range_v [min max], stage, source, validity (struct), notes,
%     file, file_sha256 (identified stages: the plant file and the SHA-256 of the exact
%       bytes the tables were decoded from, so a run can prove which tables it simulated)
%
%   S0 declares NO validity envelope (validity is an empty struct): it was never
%   validated against measurements, so the plant validity gate reports outcome bounds on
%   S0 runs as PLANT_UNVALIDATED. The datasheet operating window is kept, for information
%   only, in operating_window.
%
%   Every harness cell has one RC pair. A stage without RC dynamics (S0, or a file with
%   has_rc false) gets the placeholder R1 = 1e-6 Ohm, tau1 = 1 s: the RC voltage is at
%   most R1 * |i| = 15 uV at the 14.55 A datasheet maximum (electrically negligible
%   against the 1 mV resolution of the checks), R1 > 0 avoids an infinite C1 = tau1/R1,
%   and tau1 = 20 x the 0.05 s solver max step keeps the extra state non-stiff and well
%   resolved.

arguments
    stage (1, 1) string = "S0"
end

repo = bms_engine.repo_root();
file = fullfile(repo, "engine", "plant", "m50t_" + lower(stage) + ".json");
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
    cell.stage = string(stage);
    cell.source = "file:" + file;
    cell.file = string(file);
    cell.file_sha256 = sha256_bytes(bytes);
    cell = add_rc_tables(cell);
    return
end

if stage ~= "S0"
    error("bms_engine:cellParams", ...
        "Stage %s not available yet (%s missing). Run the identification study first.", stage, file);
end

% ---- S0: datasheet-only baseline (NOT identified, NOT validated) ----------------
% M50T spec Rev.0: nominal capacity 5.0 Ah, charge 4.20 V, discharge cut-off 2.50 V,
% AC impedance <= 25 mOhm (1 kHz). OCV approximated as linear in SOC between the
% cut-off and charge voltages; R0 as a scalar. Expect large errors: this stage only
% exists so that the closed loop runs before the identified tables arrive.
cell = struct();
cell.stage = "S0";
cell.source = "M50T spec Rev.0 (2018-07-16): capacity 5.0 Ah, 2.50-4.20 V, AC impedance <= 25 mOhm";
cell.capacity_ah = 5.0;
cell.soc_bp = [0 0.1 0.25 0.5 0.75 0.9 1.0];
cell.temp_bp_k = [273.15 298.15 318.15];
ocv = 2.50 + (4.20 - 2.50) * cell.soc_bp(:);
cell.ocv_v = repmat(ocv, 1, numel(cell.temp_bp_k));
cell.r0_ohm = 0.025 * ones(numel(cell.soc_bp), numel(cell.temp_bp_k));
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
end


function cell = add_rc_tables(cell)
% N x M R1 / tau1 tables for the harness (R1ThermalCell / Tau1ThermalCell)
R1_NEGLIGIBLE_OHM = 1e-6;
TAU1_NEGLIGIBLE_S = 1;
n = numel(cell.soc_bp);
m = numel(cell.temp_bp_k);
has_rc = isfield(cell, "has_rc") && ~isempty(cell.has_rc) && logical(cell.has_rc) ...
    && isfield(cell, "r1_ohm") && isfield(cell, "tau1_s");
cell.has_rc = has_rc;
if has_rc
    cell.r1_table_ohm = to_table(cell.r1_ohm, n, m, "r1_ohm");
    cell.tau1_table_s = to_table(cell.tau1_s, n, m, "tau1_s");
    assert(all(isfinite(cell.r1_table_ohm(:))) && all(cell.r1_table_ohm(:) >= 0), ...
        "bms_engine:cellParams", "r1_ohm must be finite and non-negative");
    assert(all(isfinite(cell.tau1_table_s(:))) && all(cell.tau1_table_s(:) > 0), ...
        "bms_engine:cellParams", "tau1_s must be finite and positive");
else
    cell.r1_table_ohm = R1_NEGLIGIBLE_OHM * ones(n, m);
    cell.tau1_table_s = TAU1_NEGLIGIBLE_S * ones(n, m);
end
end


function t = to_table(v, n, m, name)
if numel(v) == n
    t = repmat(v(:), 1, m);
elseif isequal(size(v), [n m])
    t = v;
else
    error("bms_engine:cellParams", "%s has %d elements, expected %d (1xN) or %dx%d", name, numel(v), n, n, m);
end
t = double(t);
end


function h = sha256_bytes(bytes)
md = java.security.MessageDigest.getInstance("SHA-256");
md.update(bytes(:));
h = string(lower(reshape(dec2hex(typecast(md.digest(), "uint8"))', 1, [])));
end
