% Build a structural 1S4P Simscape Battery block for integration experiments.
% This uses generic table-based cell data. It is NOT an identified or
% validated LG INR21700-M50T model.

project_dir = fileparts(mfilename('fullpath'));
output_dir = fullfile(project_dir, 'battery_lib');
if ~isfolder(output_dir)
    mkdir(output_dir);
end

library_file = fullfile(output_dir, 'bms_1s4p_lib.slx');
data_file = fullfile(output_dir, 'bms_1s4p.mat');
if isfile(library_file) && isfile(data_file)
    fprintf('Using existing generic 1S4P library in %s\n', output_dir);
    return;
end
if isfile(library_file) || isfile(data_file)
    error(['The generated battery library is incomplete. Back up or remove ' ...
        'both bms_1s4p_lib.slx and bms_1s4p.mat, then rebuild.']);
end

generic_cell = batteryCell(batteryCylindricalGeometry, ...
    Capacity=simscape.Value(5, 'A*hr'));
% R2026a's selected cell block exposes BatteryCapacity as its capacity
% parameter. The builder rejects AH for this block.
generic_cell.ForwardCapacityParameter = 'BatteryCapacity';
assembly_1s4p = batteryParallelAssembly(generic_cell, 4, ...
    ModelResolution='Lumped');

buildBattery(assembly_1s4p, LibraryName='bms_1s4p', ...
    Directory=output_dir);
fprintf('Built generic 1S4P library in %s\n', output_dir);
