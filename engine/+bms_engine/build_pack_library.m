function lib = build_pack_library(np, cell, opts)
%BUILD_PACK_LIBRARY Build (or reuse) the Simscape Battery library for one Np parallel group.
%   lib = bms_engine.build_pack_library(4, bms_engine.m50t_cell_params("S0"))
%
%   The library holds ONE "Detailed" parallel assembly of np cells with per-cell
%   percent-deviation parameters and a per-cell initial SOC vector (verified in spike
%   S7). The harness instantiates it Ns times in series, so Ns x Np packs need only
%   one library per Np. Cell tables (OCV/R0) are NOT baked in: they are set on each
%   instance from workspace variables, so the identified stages do not require a
%   rebuild.
%
%   Returns a struct: name, dir, block (library block path), np, built (logical).

arguments
    np (1, 1) double {mustBeInteger, mustBePositive}
    cell struct
    opts.Directory string = fullfile(bms_engine.repo_root(), "engine", "harness", "lib")
    opts.Rebuild (1, 1) logical = false
end

name = sprintf("bms_pack_%dp", np);
lib = struct("name", name, "dir", string(opts.Directory), ...
    "block", name + "_lib/ParallelAssembly1", "np", np, "built", false);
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
pa = batteryParallelAssembly(c, np, ModelResolution = "Detailed");
pa.CellParameterVariation = "PercentDeviation";
buildBattery(pa, LibraryName = char(name), Directory = char(lib.dir));
addpath(char(lib.dir));
lib.built = true;
fprintf("[bms_engine] built %s (Detailed %dP, PercentDeviation) in %.1f s -> %s\n", ...
    name, np, toc(t0), lib.dir);
end
