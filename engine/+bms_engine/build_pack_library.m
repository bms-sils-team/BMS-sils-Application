function lib = build_pack_library(np, cell, opts)
%BUILD_PACK_LIBRARY Build (or reuse) the Simscape Battery library for one Np parallel group.
%   lib = bms_engine.build_pack_library(4, bms_engine.m50t_cell_params("S0"))
%
%   The library holds ONE "Detailed" parallel assembly of np cells with per-cell
%   percent-deviation parameters and a per-cell initial SOC vector (verified in spike
%   S7). The harness instantiates it Ns times in series, so Ns x Np packs need only
%   one library per Np. Cell tables (OCV/R0/R1/tau1) are NOT baked in: they are set on
%   each instance from workspace variables, so the identified stages do not require a
%   rebuild.
%
%   Cell model: Simscape Battery "Battery Equivalent Circuit" (batt_lib/Cells) with
%   CellModelOptions.BlockParameters.RCPairs = "rc1" (one RC pair, R2026a), so every
%   cell is OCV(SOC,T) + R0(SOC,T) + one RC pair R1(SOC,T), Tau1(SOC,T) (Tau1 = R1*C1
%   is given directly, no C1 parameter). On the built assembly the tables are
%   R1ThermalCell and Tau1ThermalCell over ResistanceSOCBreakpointsCell x
%   ResistanceTemperatureBreakpointsCell, each with a ...PercentDeviation vector.
%   The library name carries the dynamics ("bms_pack_<np>p_rc1"), so a stale cache
%   built without RC (the former "bms_pack_<np>p") can never be picked up.
%
%   Returns a struct: name, dir, block (library block path), np, rc_pairs, built.

arguments
    np (1, 1) double {mustBeInteger, mustBePositive}
    cell struct
    opts.Directory string = fullfile(bms_engine.repo_root(), "engine", "harness", "lib")
    opts.Rebuild (1, 1) logical = false
end

rc_pairs = 1;
name = sprintf("bms_pack_%dp_rc%d", np, rc_pairs);
lib = struct("name", name, "dir", string(opts.Directory), ...
    "block", name + "_lib/ParallelAssembly1", "np", np, "rc_pairs", rc_pairs, "built", false);
lib_file = fullfile(lib.dir, name + "_lib.slx");
data_file = fullfile(lib.dir, name + ".mat");
if ~isfolder(lib.dir)
    mkdir(lib.dir);
end
if isfile(lib_file) && isfile(data_file) && ~opts.Rebuild
    addpath(char(lib.dir));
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
c = batteryCell(batteryCylindricalGeometry, Capacity = simscape.Value(cell.capacity_ah, "A*hr"));
% R2026a: the selected cell block exposes BatteryCapacity as its capacity parameter.
c.ForwardCapacityParameter = "BatteryCapacity";
% one-time-constant charge dynamics (R1ThermalCell / Tau1ThermalCell on the assembly)
c.CellModelOptions.BlockParameters.RCPairs = "rc1";
pa = batteryParallelAssembly(c, np, ModelResolution = "Detailed");
pa.CellParameterVariation = "PercentDeviation";
buildBattery(pa, LibraryName = char(name), Directory = char(lib.dir));
addpath(char(lib.dir));
lib.built = true;
fprintf("[bms_engine] built %s (Detailed %dP, 1 RC pair, PercentDeviation) in %.1f s -> %s\n", ...
    name, np, toc(t0), lib.dir);
end
