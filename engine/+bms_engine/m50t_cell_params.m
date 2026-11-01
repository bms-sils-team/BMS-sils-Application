function cell = m50t_cell_params(stage)
%M50T_CELL_PARAMS Cell parameter set for the LG INR21700-M50T plant, by identification stage.
%   cell = bms_engine.m50t_cell_params("S0")
%
%   Stages follow the identification study of the plan (S0..S7). Only S0 (datasheet
%   baseline) is available until the public datasets are processed; identified stages
%   are loaded from engine/plant/m50t_<stage>.json when present.
%
%   Fields (units as used by the Simscape Battery "Battery Equivalent Circuit" cell):
%     capacity_ah, soc_bp (1xN), temp_bp_k (1xM), ocv_v (NxM), r0_ohm (NxM),
%     v_range_v [min max], stage, source, validity (struct), notes

arguments
    stage (1, 1) string = "S0"
end

repo = bms_engine.repo_root();
file = fullfile(repo, "engine", "plant", "m50t_" + lower(stage) + ".json");
if isfile(file)
    cell = jsondecode(fileread(file));
    % JSON has no Inf: jsonencode writes the open upper voltage bound as null, which
    % jsondecode returns as NaN; restore Inf so the plant gets [0 Inf], not [0 NaN]
    if isfield(cell, "v_range_v")
        vr = cell.v_range_v(:)';
        vr(isnan(vr)) = inf;
        cell.v_range_v = vr;
    end
    cell.stage = string(stage);
    cell.source = "file:" + file;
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
cell.v_range_v = [0 inf];
cell.validity = struct("soc", [0 1], "temperature_c", [25 25], ...
    "current_c_rate", [-2.91 0.679], ...
    "basis", "S0: datasheet operating window at 25 C (max continuous discharge 14.55 A, charge 3.395 A); not validated against measurements");
cell.notes = "S0 baseline; replaced by identified tables (S1..S4) from Imperial M50T data";
end
