function lib = build_pack_library(np, cell, opts)
%BUILD_PACK_LIBRARY Build (or reuse) the Simscape Battery library for one Np parallel group.
%   lib = bms_engine.build_pack_library(4, bms_engine.m50t_cell_params("S0"))
%
%   The library holds ONE "Detailed" parallel assembly of np cells with per-cell
%   percent-deviation parameters and a per-cell initial SOC vector (verified in spike
%   S7). The harness instantiates it Ns times in series, so Ns x Np packs need only
%   one library per Np. Cell tables (OCV/R0/RC/hysteresis) are NOT baked in: they are set
%   on each instance from workspace variables, so the identified stages do not require a
%   rebuild.
%
%   Cell model: Simscape Battery "Battery Equivalent Circuit" (batt_lib/Cells) with
%   CellModelOptions.BlockParameters.RCPairs = "rc2" (two RC pairs) and
%   HysteresisModel = "oneStateModel" (R2026a), so every cell is
%   OCV(SOC,T) + hysteresis + R0(SOC,T) + RC pairs (R1, Tau1) and (R2, Tau2) (Tau = R*C is
%   given directly, no C parameter). On the built assembly the tables are R1ThermalCell,
%   Tau1ThermalCell, R2ThermalCell, Tau2ThermalCell over ResistanceSOCBreakpointsCell x
%   ResistanceTemperatureBreakpointsCell, MaximumHysteresisVoltageThermalCell,
%   InstantaneousHysteresisVoltageThermalCell (SOCBreakpointsCell x
%   TemperatureBreakpointsCell), HysteresisRateThermalCell (scalar or N x M), each with a
%   ...PercentDeviation vector, and the per-cell initial state hysteresisState (np x 1).
%   A stage with fewer dynamics gets electrically negligible values (m50t_cell_params).
%   The library name carries the dynamics ("bms_pack_<np>p_rc2h"), so a stale cache
%   built with other dynamics (bms_pack_<np>p, bms_pack_<np>p_rc1) is never picked up.
%
%   Thermal = true builds the variant with heat paths instead, under a name of its own
%   ("bms_thermal_pack_<np>p_rc2h", so that neither variant ever touches the files of the other): every cell has a
%   lumped thermal mass (ThermalModel "LumpedThermalMass") instead of one fixed temperature, a thermal resistance to
%   the ambient node AmbH of the group (AmbientThermalPath "CellBasedThermalResistance") and, for np > 1, a thermal
%   resistance to each neighbour in the row of the group (InterCellThermalPath "On", Topology "Square", Rows 1). The
%   block then has the parameters BatteryThermalMassCell, AmbientResistance (scalar or 1 x np) and
%   InterCellThermalResistance, the initial state batteryTemperature (np x 1) and the ports AmbH and InterCellH
%   (the np temperature nodes of the cells, for heat paths to other groups), and no SimulationTemperatureCell. The
%   geometry and the mass given to the builder (21700 format, 70 g) only set defaults of those parameters: the
%   harness sets them from workspace variables. The electrical side is the same cell block with the same tables.
%
%   Returns a struct: name, dir, block (library block path), np, rc_pairs, hysteresis, built, and thermal with
%   intercell (the block has InterCellThermalResistance) and intercell_port (it has the port InterCellH).

arguments
    np (1, 1) double {mustBeInteger, mustBePositive}
    cell struct
    opts.Directory string = fullfile(bms_engine.repo_root(), "engine", "harness", "lib")
    opts.Rebuild (1, 1) logical = false
    opts.Thermal (1, 1) logical = false
end

rc_pairs = 2;
hysteresis = "oneStateModel";
name = sprintf("bms_pack_%dp_rc%dh", np, rc_pairs);
if opts.Thermal
    name = sprintf("bms_thermal_pack_%dp_rc%dh", np, rc_pairs);
end
lib = struct("name", name, "dir", string(opts.Directory), ...
    "block", name + "_lib/ParallelAssembly1", "np", np, "rc_pairs", rc_pairs, "hysteresis", hysteresis, "built", false, ...
    "thermal", opts.Thermal, "intercell", false, "intercell_port", false);
lib_file = fullfile(lib.dir, name + "_lib.slx");
data_file = fullfile(lib.dir, name + ".mat");
if ~isfolder(lib.dir)
    mkdir(lib.dir);
end
if isfile(lib_file) && isfile(data_file) && ~opts.Rebuild
    addpath(char(lib.dir));
    lib = heat_ports(lib);
    return
end
if isfile(lib_file) || isfile(data_file)
    delete(fullfile(lib.dir, name + "*"));
    pkg = fullfile(lib.dir, "+" + name);
    if isfolder(pkg)
        rmdir(pkg, "s");
    end
    pkg2 = fullfile(lib.dir, "+" + name + "LumpingAdapters");
    if isfolder(pkg2)
        rmdir(pkg2, "s");
    end
end

t0 = tic;
if opts.Thermal
    geometry = batteryCylindricalGeometry(simscape.Value(0.070, "m"), simscape.Value(0.0105, "m"));
    c = batteryCell(geometry, Capacity = simscape.Value(cell.capacity_ah, "A*hr"), Mass = simscape.Value(0.070, "kg"));
else
    c = batteryCell(batteryCylindricalGeometry, Capacity = simscape.Value(cell.capacity_ah, "A*hr"));
end
% R2026a: the selected cell block exposes BatteryCapacity as its capacity parameter.
c.ForwardCapacityParameter = "BatteryCapacity";
% two-time-constant charge dynamics (R1/Tau1/R2/Tau2ThermalCell on the assembly) and the
% one-state hysteresis model (MaximumHysteresisVoltage / InstantaneousHysteresisVoltage /
% HysteresisRate ThermalCell tables, hysteresisState initial state)
c.CellModelOptions.BlockParameters.RCPairs = "rc" + rc_pairs;
c.CellModelOptions.BlockParameters.HysteresisModel = hysteresis;
if opts.Thermal
    c.CellModelOptions.BlockParameters.ThermalModel = "LumpedThermalMass";
    pa = batteryParallelAssembly(c, np, "ModelResolution", "Detailed", "Topology", "Square", "Rows", 1, ...
        "InterCellGap", simscape.Value(0.002, "m"), "AmbientThermalPath", "CellBasedThermalResistance", ...
        "InterCellThermalPath", "On");
else
    pa = batteryParallelAssembly(c, np, ModelResolution = "Detailed");
end
pa.CellParameterVariation = "PercentDeviation";
buildBattery(pa, LibraryName = char(name), Directory = char(lib.dir));
addpath(char(lib.dir));
lib.built = true;
lib = heat_ports(lib);
kind = "";
if opts.Thermal
    kind = ", heat paths";
end
fprintf("[bms_engine] built %s (Detailed %dP, %d RC pairs, hysteresis %s, PercentDeviation%s) in %.1f s -> %s\n", ...
    name, np, rc_pairs, hysteresis, kind, toc(t0), lib.dir);
end


function lib = heat_ports(lib)
% What the generated group of a library with heat paths offers, read from its component file: the resistance
% between neighbours of a row (absent for one cell per group) and the port with the temperature nodes of the cells.
if ~lib.thermal
    return
end
text = string(fileread(fullfile(lib.dir, "+" + lib.name, "ParallelAssembly1.ssc")));
lib.intercell = contains(text, "InterCellThermalResistance =");
lib.intercell_port = contains(text, "InterCellH =");
end
