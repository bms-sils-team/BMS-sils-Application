function name = build_intergroup_heat(np, paths, directory)
%BUILD_INTERGROUP_HEAT Write (or reuse) the Simscape component with the heat paths between two neighbouring groups.
%   name = bms_engine.build_intergroup_heat(4, [1 1; 2 2; 3 3; 4 4], lib.dir)
%
%   The pack of the harness is Ns parallel groups, each a block of its own (bms_engine.build_pack_library). A group
%   with heat paths has the port InterCellH: an array of np thermal nodes, the temperature nodes of its cells. This
%   component connects two such ports through thermal resistances:
%
%     paths       M x 2, a row [a b] is one resistance between cell a of the first group (port A) and cell b of
%                 the second one (port B)
%     Resistance  the one parameter of the component, in K/W, the same for every path
%
%   The number of cells and the paths are compile-time constants of a Simscape component (they size its arrays),
%   so there is one file per np and set of paths:
%     <directory>/+bms_thermal_heat_<np>p/InterGroup_<first 8 hex of the SHA-256 of the paths>.ssc
%   The file is written only when it is missing or differs; `directory` is put on the MATLAB path. The harness
%   places the component in a "Simscape Component" block (simscape.setBlockComponent) and gets the class name
%   returned here, for example "bms_thermal_heat_4p.InterGroup_1f0c9a2b".

arguments
    np (1, 1) double {mustBeInteger, mustBePositive}
    paths (:, 2) double {mustBeInteger, mustBePositive}
    directory (1, 1) string
end

assert(~isempty(paths), "bms_engine:buildIntergroupHeat:paths", "a heat path component needs at least one path");
assert(all(paths(:) <= np), "bms_engine:buildIntergroupHeat:paths", ...
    "a heat path names cell %d, the groups have %d cells", max(paths(:)), np);
paths = unique(paths, "rows");   % sorted, no path twice
pkg = sprintf("bms_thermal_heat_%dp", np);
md = java.security.MessageDigest.getInstance("SHA-256");
md.update(unicode2native(char(sprintf("%d-%d;", paths.')), "UTF-8"));
digest = string(lower(reshape(dec2hex(typecast(md.digest(), "uint8"))', 1, [])));
comp = "InterGroup_" + extractBefore(digest, 9);
name = string(pkg) + "." + comp;

lines = [
    "component " + comp
    "% Inter-group heat paths"
    "% One thermal resistance between each pair of neighbouring cells of two parallel groups."
    "% Written by bms_engine.build_intergroup_heat; do not edit."
    "    parameters"
    "        Resistance = {10, 'K/W'}; % Resistance of one heat path"
    "    end"
    "    parameters(Access=private, ExternalAccess=none)"
    sprintf("        P = %d; %% Cells per group", np)
    sprintf("        NumPaths = %d; %% Number of heat paths", size(paths, 1))
    "        Mapping = " + string(mat2str([paths(:, 1).'; paths(:, 2).'])) + "; % Cell of group A (row 1) to cell of group B (row 2)"
    "    end"
    "    nodes"
    "        A = repmat(foundation.thermal.thermal, 1, P); % A"
    "        B = repmat(foundation.thermal.thermal, 1, P); % B"
    "    end"
    "    annotations"
    "        [A] : Side = top;"
    "        [B] : Side = bottom;"
    "    end"
    "    for idx = 1:NumPaths"
    "        components(ExternalAccess=observe)"
    "            Path(idx) = foundation.thermal.elements.resistance(resistance = Resistance);"
    "        end"
    "        connections"
    "            connect(A(Mapping(1, idx)), Path(idx).A);"
    "            connect(Path(idx).B, B(Mapping(2, idx)));"
    "        end"
    "    end"
    "end"
    ];
text = join(lines, newline) + newline;

folder = fullfile(directory, "+" + pkg);
file = fullfile(folder, comp + ".ssc");
if ~isfolder(folder)
    mkdir(folder);
end
if ~isfile(file) || ~strcmp(fileread(file), char(text))
    fid = fopen(file, "w", "n", "UTF-8");
    assert(fid > 0, "bms_engine:buildIntergroupHeat:write", "cannot write %s", file);
    fwrite(fid, unicode2native(char(text), "UTF-8"));
    fclose(fid);
    rehash;   % the new class of the package is visible to this session
end
addpath(char(directory));
end
