function name = build_heat_paths(ns, np, pairs, plate, directory)
%BUILD_HEAT_PATHS Write (or reuse) the Simscape component with the heat paths of a thermal network file.
%   name = bms_engine.build_heat_paths(3, 4, [1 1 1 2; 1 1 2 1], true, lib.dir)
%
%   A thermal network file of the layout editor (pack repository, schema bms-sils/thermal-network/draft) names the
%   pairs of cells that exchange heat, in any group and between any two groups, each with a resistance of its own,
%   and with a base plate one resistance from every cell to the plate. This function writes the one Simscape
%   component that holds all of them:
%
%     ns, np      the pack: ns series groups of np cells
%     pairs       M x 4, the rows [k1 j1 k2 j2] of the file's paths in the file's order: one thermal resistance
%                 between cell (k1, j1) and cell (k2, j2). Every cell is in the pack, the first cell comes before
%                 the second in the order (k, then j), and the rows are sorted without a pair twice, as the file
%                 has them. M may be 0 when there is a plate.
%     plate       true: one thermal resistance from every cell to the node Plate
%
%   Nodes of the component: G1 ... G<ns>, each an array of np thermal nodes, G<k>(j) being cell (k, j) (the port
%   InterCellH of group k of the pack, bms_engine.build_pack_library Thermal = true), and Plate when plate is true.
%   Parameters: Resistance, 1 x M in K/W, one value per path in the order of the rows of pairs (only when M > 0),
%   and PlateResistance in K/W (only with the plate). The values stay parameters of the block, so one file serves
%   every network with the same pairs.
%
%   The pairs and the plate are compile-time structure of a Simscape component (they decide its members), so there
%   is one file per ns, np, set of pairs and plate flag:
%     <directory>/+bms_thermal_net_<ns>s<np>p/HeatPaths_<first 8 hex of the SHA-256 of the pairs and the plate>.ssc
%   The same arguments give the same bytes. The file is written only when it is missing or differs; `directory` is
%   put on the MATLAB path. The harness places the component in a "Simscape Component" block
%   (simscape.setBlockComponent) by the class name returned here, for example
%   "bms_thermal_net_3s4p.HeatPaths_1f0c9a2b".

arguments
    ns (1, 1) double {mustBeInteger, mustBePositive}
    np (1, 1) double {mustBeInteger, mustBePositive}
    pairs (:, 4) double {mustBeInteger, mustBePositive}
    plate (1, 1) logical
    directory (1, 1) string
end

id = "bms_engine:buildHeatPaths:pairs";
m = size(pairs, 1);
assert(m > 0 || plate, "bms_engine:buildHeatPaths:empty", "a heat path component needs a path or the plate");
if m > 0
    assert(all(pairs(:, [1 3]) <= ns, "all"), id, "a heat path names group %d, the pack has %d", ...
        max(pairs(:, [1 3]), [], "all"), ns);
    assert(all(pairs(:, [2 4]) <= np, "all"), id, "a heat path names cell %d of a group, the groups have %d cells", ...
        max(pairs(:, [2 4]), [], "all"), np);
    first = (pairs(:, 1) - 1) * np + pairs(:, 2);    % the place of a cell in the order (k, then j)
    second = (pairs(:, 3) - 1) * np + pairs(:, 4);
    bad = find(first >= second, 1);
    assert(isempty(bad), id, "heat path %d names cell (%d, %d) after cell (%d, %d): the first cell comes first", ...
        bad, pairs(max(bad, 1), 1), pairs(max(bad, 1), 2), pairs(max(bad, 1), 3), pairs(max(bad, 1), 4));
    key = first * (ns * np) + second;
    bad = find(diff(key) <= 0, 1);
    assert(isempty(bad), id, "heat paths %d and %d are not in the order of the file (sorted, no pair twice)", ...
        bad, bad + 1);
end

pkg = sprintf("bms_thermal_net_%ds%dp", ns, np);
md = java.security.MessageDigest.getInstance("SHA-256");
md.update(unicode2native(char(sprintf("%d-%d-%d-%d;", pairs.') + "|plate " + string(plate)), "UTF-8"));
digest = string(lower(reshape(dec2hex(typecast(md.digest(), "uint8"))', 1, [])));
comp = "HeatPaths_" + extractBefore(digest, 9);
name = string(pkg) + "." + comp;

groups = "G" + string(1:ns);
lines = [
    "component " + comp
    "% Heat paths of a thermal network"
    "% One thermal resistance per pair of cells of a thermal network file, in the order of its paths" + ...
        string(ifelse(plate, ", and one from every cell to the base plate.", "."))
    "% Written by bms_engine.build_heat_paths; do not edit."
    ];
if m > 0 || plate
    lines(end + 1) = "    parameters";
    if m > 0
        lines(end + 1) = sprintf("        Resistance = {10 * ones(1, %d), 'K/W'}; %% Resistance of each heat path, in the order of the paths", m);
    end
    if plate
        lines(end + 1) = "        PlateResistance = {10, 'K/W'}; % Resistance from every cell to the plate";
    end
    lines(end + 1) = "    end";
end
lines = [lines
    "    parameters(Access=private, ExternalAccess=none)"
    sprintf("        P = %d; %% Cells per group", np)
    "    end"
    "    nodes"
    groups.' + " = repmat(foundation.thermal.thermal, 1, P); % " + groups.'
    ];
if plate
    lines(end + 1) = "        Plate = foundation.thermal.thermal; % Plate";
end
lines = [lines
    "    end"
    "    annotations"
    "        [" + join(groups, ", ") + "] : Side = top;"
    ];
if plate
    lines(end + 1) = "        [Plate] : Side = bottom;";
end
lines(end + 1) = "    end";
if m > 0
    idx = string(1:m).';
    lines = [lines
        "    components(ExternalAccess=observe)"
        "        Path" + idx + " = foundation.thermal.elements.resistance(resistance = Resistance(" + idx + "));"
        "    end"
        "    connections"
        ];
    for r = 1:m
        lines = [lines
            sprintf("        connect(G%d(%d), Path%d.A);", pairs(r, 1), pairs(r, 2), r)
            sprintf("        connect(Path%d.B, G%d(%d));", r, pairs(r, 3), pairs(r, 4))]; %#ok<AGROW>
    end
    lines(end + 1) = "    end";
end
if plate
    for k = 1:ns
        lines = [lines
            "    for j = 1:P"
            "        components(ExternalAccess=observe)"
            sprintf("            ToPlate%d(j) = foundation.thermal.elements.resistance(resistance = PlateResistance);", k)
            "        end"
            "        connections"
            sprintf("            connect(G%d(j), ToPlate%d(j).A);", k, k)
            sprintf("            connect(ToPlate%d(j).B, Plate);", k)
            "        end"
            "    end"]; %#ok<AGROW>
    end
end
lines(end + 1) = "end";
text = join(lines, newline) + newline;

folder = fullfile(directory, "+" + pkg);
file = fullfile(folder, comp + ".ssc");
if ~isfolder(folder)
    mkdir(folder);
end
if ~isfile(file) || ~strcmp(fileread(file), char(text))
    fid = fopen(file, "w", "n", "UTF-8");
    assert(fid > 0, "bms_engine:buildHeatPaths:write", "cannot write %s", file);
    fwrite(fid, unicode2native(char(text), "UTF-8"));
    fclose(fid);
    rehash;   % the new class of the package is visible to this session
end
addpath(char(directory));
end


function out = ifelse(condition, a, b)
if condition
    out = a;
else
    out = b;
end
end
