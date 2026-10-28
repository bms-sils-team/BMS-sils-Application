% Connect the COV C code to a GENERIC (unvalidated) 1S4P Simscape battery.
% This is a structural integration test, not an M50T accuracy claim.

project_dir = fileparts(mfilename('fullpath'));
% Legacy script: the shared battery library is in the parent folder.
root_dir = fileparts(project_dir);
cd(project_dir);
lib_file = fullfile(root_dir, 'battery_lib', 'bms_1s4p_lib.slx');
assert(isfile(lib_file), ...
    'Run build_generic_1s4p.m in the parent folder first.');
addpath(fullfile(root_dir, 'battery_lib'));
load_system(lib_file);
load_system('fl_lib');
load_system('nesl_utility');

model_name = 'bms_cov_1s4p_generic';
if bdIsLoaded(model_name)
    close_system(model_name, 0);
end
new_system(model_name);
set_param(model_name, 'SolverType', 'Variable-step', 'Solver', 'ode23t', ...
    'MaxStep', '0.05', 'StopTime', '8');
set_param(model_name, 'SimCustomHeaderCode', '#include "cov.h"', ...
    'SimUserSources', 'src/cov.c', 'SimUserIncludeDirs', 'src');

pack = [model_name '/Generic 1S4P'];
add_block('bms_1s4p_lib/ParallelAssembly1', pack, ...
    'Position', [170 300 285 370]);
set_param(pack, 'socCell_specify', 'on', 'socCell', '0.95');

voltage_sensor = add_named_block('fl_lib', 'Voltage Sensor', ...
    [model_name '/Voltage sensor'], [175 140 265 195]);
current_sensor = add_named_block('fl_lib', 'Current Sensor', ...
    [model_name '/Current sensor'], [420 300 510 355]);
current_source = add_named_block('fl_lib', 'Controlled Current Source', ...
    [model_name '/Controlled charger'], [600 295 710 365]);
reference = add_named_block('fl_lib', 'Electrical Reference', ...
    [model_name '/Electrical reference'], [185 460 235 495]);
solver_config = add_named_block('nesl_utility', 'Solver Configuration', ...
    [model_name '/Solver configuration'], [305 450 365 495]);
voltage_converter = add_named_block('nesl_utility', 'PS-Simulink Converter', ...
    [model_name '/Measured voltage V'], [315 145 400 185]);
current_converter = add_named_block('nesl_utility', 'PS-Simulink Converter', ...
    [model_name '/Measured current A'], [540 415 625 455]);
command_converter = add_named_block('nesl_utility', 'Simulink-PS Converter', ...
    [model_name '/Command current A'], [755 435 850 475]);
set_param(voltage_converter, 'Unit', 'V');
set_param(current_converter, 'Unit', 'A');
set_param(command_converter, 'Unit', 'A');

% Battery electrical network. Named Simscape connections support branches.
% The source is oriented so positive requested current enters the pack + node.
simscape.addConnection(pack, 'p', voltage_sensor, 'p');
simscape.addConnection(pack, 'p', current_sensor, 'n');
simscape.addConnection(pack, 'n', voltage_sensor, 'n');
simscape.addConnection(pack, 'n', current_source, 'head');
simscape.addConnection(pack, 'n', reference, 'V');
simscape.addConnection(pack, 'n', solver_config, 'port');
simscape.addConnection(current_source, 'tail', current_sensor, 'p');
simscape.addConnection(voltage_sensor, 'V', voltage_converter, 'input');
simscape.addConnection(current_sensor, 'I', current_converter, 'input');
simscape.addConnection(command_converter, 'output', current_source, 'iT');

caller = [model_name '/COV C code'];
add_block('simulink/User-Defined Functions/C Caller', caller, ...
    'Position', [700 70 900 325]);
set_param(caller, 'FunctionName', 'cov_step', 'SampleTime', '0.1');
port_spec = get_param(caller, 'FunctionPortSpecification');
for k = 8:10
    port_spec.InputArguments(k).Scope = 'Output';
    port_spec.InputArguments(k).Size = '1';
end
set_param(model_name, 'SimulationCommand', 'update');
assert(isequal(get_param(caller, 'Ports'), [7 4 0 0 0 0 0 0 0 0]), ...
    'Unexpected C Caller port layout.');

add_block('simulink/Signal Attributes/Data Type Conversion', ...
    [model_name '/Voltage as single'], 'OutDataTypeStr', 'single', ...
    'Position', [470 145 565 180]);
add_line(model_name, 'Measured voltage V/1', 'Voltage as single/1', ...
    'autorouting', 'on');
add_line(model_name, 'Voltage as single/1', 'COV C code/1', ...
    'autorouting', 'on');

add_block('simulink/Sources/Constant', [model_name '/Trip voltage'], ...
    'Value', 'single(4.20)', 'Position', [460 205 560 235]);
add_block('simulink/Sources/Constant', [model_name '/Recovery voltage'], ...
    'Value', 'single(4.10)', 'Position', [460 255 560 285]);
add_block('simulink/Sources/Constant', [model_name '/Trip delay ticks'], ...
    'Value', 'uint32(50)', 'Position', [460 305 560 335]);
add_block('simulink/Sources/Constant', [model_name '/Recovery delay ticks'], ...
    'Value', 'uint32(20)', 'Position', [460 355 560 385]);
add_block('simulink/Discrete/Unit Delay', [model_name '/Count state'], ...
    'InitialCondition', 'uint32(0)', 'SampleTime', '0.1', ...
    'Position', [975 160 1025 190]);
add_block('simulink/Discrete/Unit Delay', [model_name '/Trip state'], ...
    'InitialCondition', 'int32(0)', 'SampleTime', '0.1', ...
    'Position', [975 215 1025 245]);

add_line(model_name, 'Trip voltage/1', 'COV C code/2', ...
    'autorouting', 'on');
add_line(model_name, 'Recovery voltage/1', 'COV C code/3', ...
    'autorouting', 'on');
add_line(model_name, 'Trip delay ticks/1', 'COV C code/4', ...
    'autorouting', 'on');
add_line(model_name, 'Recovery delay ticks/1', 'COV C code/5', ...
    'autorouting', 'on');
add_line(model_name, 'Count state/1', 'COV C code/6', ...
    'autorouting', 'on');
add_line(model_name, 'Trip state/1', 'COV C code/7', ...
    'autorouting', 'on');
add_line(model_name, 'COV C code/2', 'Count state/1', ...
    'autorouting', 'on');
add_line(model_name, 'COV C code/3', 'Trip state/1', ...
    'autorouting', 'on');

% One-tick actuator delay breaks the instantaneous voltage/current algebraic
% loop and represents control-command application at the next BMS tick.
add_block('simulink/Discrete/Unit Delay', [model_name '/Actuator delay'], ...
    'InitialCondition', 'int32(1)', 'SampleTime', '0.1', ...
    'Position', [975 300 1025 330]);
add_block('simulink/Signal Attributes/Data Type Conversion', ...
    [model_name '/Allow as double'], 'OutDataTypeStr', 'double', ...
    'Position', [1080 300 1175 330]);
add_block('simulink/Sources/Constant', [model_name '/Requested current A'], ...
    'Value', '-50', 'Position', [1080 365 1175 395]);
add_block('simulink/Math Operations/Product', ...
    [model_name '/Apply charge permission'], ...
    'Position', [1230 325 1285 375]);
add_line(model_name, 'COV C code/4', 'Actuator delay/1', ...
    'autorouting', 'on');
add_line(model_name, 'Actuator delay/1', 'Allow as double/1', ...
    'autorouting', 'on');
add_line(model_name, 'Allow as double/1', 'Apply charge permission/1', ...
    'autorouting', 'on');
add_line(model_name, 'Requested current A/1', ...
    'Apply charge permission/2', 'autorouting', 'on');
add_line(model_name, 'Apply charge permission/1', ...
    'Command current A/1', 'autorouting', 'on');

log_signal(model_name, 'Measured voltage V/1', 'pack_voltage_v', [650 535 790 565]);
log_signal(model_name, 'Measured current A/1', 'pack_current_a', [650 590 790 620]);
log_signal(model_name, 'COV C code/1', 'cov_status', [1090 70 1220 100]);
log_signal(model_name, 'COV C code/3', 'cov_trip', [1090 115 1220 145]);
log_signal(model_name, 'COV C code/4', 'charge_enable', [1090 165 1220 195]);

set_param(model_name, 'SimulationCommand', 'update');
save_system(model_name, fullfile(project_dir, [model_name '.slx']));
sim_out = sim(model_name, 'ReturnWorkspaceOutputs', 'on');

voltage = sim_out.get('pack_voltage_v');
current = sim_out.get('pack_current_a');
trip = sim_out.get('cov_trip');
status = sim_out.get('cov_status');
charge = sim_out.get('charge_enable');
fprintf('Voltage range: %.4f to %.4f V\n', ...
    min(voltage.Data(:)), max(voltage.Data(:)));
fprintf('Current range: %.4f to %.4f A\n', ...
    min(current.Data(:)), max(current.Data(:)));
assert(all(status.Data(:) == 0), 'COV code reported invalid input.');
first_trip = find(trip.Data(:) == 1, 1, 'first');
if isempty(first_trip)
    error('No COV trip occurred; adjust initial SOC/current for demo.');
else
    trip_time = trip.Time(first_trip);
    fprintf('First COV trip at %.3f s.\n', trip_time);
end
assert(abs(trip_time - 4.9) < 1e-6, ...
    'COV did not trip on the 50th consecutive high-voltage tick.');
assert(all(charge.Data(charge.Time < trip_time) == 1), ...
    'Charge permission was removed before the COV delay elapsed.');
assert(all(charge.Data(charge.Time >= trip_time) == 0), ...
    'Charge permission did not remain inhibited after COV trip.');
assert(all(abs(current.Data(current.Time >= trip_time + 0.1)) < 1e-6), ...
    'Physical charge current did not reach zero after actuator delay.');
assert(all(trip.Data(trip.Time >= trip_time) == 1), ...
    'Trip unexpectedly recovered above the recovery threshold.');

fig = figure('Visible', 'off', 'Color', 'white', ...
    'Position', [100 100 900 650]);
tiledlayout(3, 1, 'TileSpacing', 'compact');
nexttile;
plot(voltage.Time, voltage.Data, 'LineWidth', 1.5);
yline(4.20, '--r', 'COV threshold');
ylabel('Voltage (V)'); grid on;
title('Generic 1S4P COV closed-loop smoke test');
nexttile;
stairs(current.Time, current.Data, 'LineWidth', 1.5);
ylabel('Charge current (A)'); grid on;
nexttile;
stairs(trip.Time, trip.Data, 'LineWidth', 1.5);
ylabel('COV trip'); xlabel('Time (s)'); ylim([-0.1 1.1]); grid on;
exportgraphics(fig, fullfile(project_dir, 'cov_1s4p_result.png'), ...
    'Resolution', 160);
close(fig);
fprintf('PASS: voltage, 5 s delay, COV trip, and current cutoff verified.\n');

function block = add_named_block(lib, name, target, pos)
    matches = find_system(lib, 'LookUnderMasks', 'all', ...
        'FollowLinks', 'on', 'Name', name);
    assert(numel(matches) == 1, 'Expected one matching library block.');
    block = target;
    add_block(matches{1}, block, 'Position', pos);
end

function log_signal(model, source, variable, pos)
    sink = [model '/Log ' variable];
    add_block('simulink/Sinks/To Workspace', sink, ...
        'VariableName', variable, 'SaveFormat', 'Timeseries', ...
        'Position', pos);
    add_line(model, source, ['Log ' variable '/1'], 'autorouting', 'on');
end
