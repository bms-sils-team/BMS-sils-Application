function result = build_bms_1s4p_closed_loop(cfg)
%BUILD_BMS_1S4P_CLOSED_LOOP Build and run one unified protection SIL model.
%   The plant is a generic, unvalidated 1S4P model. This test verifies the
%   C-code/plant closed loop and protection timing, not M50T model accuracy.

project_dir = fileparts(mfilename('fullpath'));
old_dir = pwd;
restore_dir = onCleanup(@() cd(old_dir)); %#ok<NASGU>
cd(project_dir);

lib_file = fullfile(project_dir, 'battery_lib', 'bms_1s4p_lib.slx');
assert(isfile(lib_file), 'Run build_generic_1s4p.m first.');
addpath(fullfile(project_dir, 'battery_lib'));
load_system(lib_file);
load_system('fl_lib');
load_system('nesl_utility');

scenario_key = lower(char(cfg.scenario));
output_dir = fullfile(project_dir, 'Output', upper(scenario_key));
if ~isfolder(output_dir)
    mkdir(output_dir);
end
model_name = ['bms_' scenario_key '_1s4p_unified'];
model_file = fullfile(output_dir, [model_name '.slx']);
if bdIsLoaded(model_name)
    close_system(model_name, 0);
end
if isfile(model_file)
    delete(model_file);
end

new_system(model_name);
% Simulink resolves relative custom-code paths from the folder of a saved
% model. Save it in Output/<SCENARIO>/ first so every update and sim
% resolves them from there, two levels below project_dir.
save_system(model_name, model_file);
set_param(model_name, 'SolverType', 'Variable-step', 'Solver', 'ode23t', ...
    'MaxStep', '0.05', 'StopTime', num2str(cfg.stop_time_s));
set_param(model_name, ...
    'SimCustomHeaderCode', '#include "bms_protection.h"', ...
    'SimUserSources', '../../dut/Core/Src/bms_protection.c', ...
    'SimUserIncludeDirs', '../../dut/Core/Inc');

pack = [model_name '/Generic 1S4P'];
add_block('bms_1s4p_lib/ParallelAssembly1', pack, ...
    'Position', [150 315 265 385]);
set_param(pack, 'socCell_specify', 'on', ...
    'socCell', num2str(cfg.initial_soc));

voltage_sensor = add_named_block('fl_lib', 'Voltage Sensor', ...
    [model_name '/Voltage sensor'], [155 145 245 200]);
current_sensor = add_named_block('fl_lib', 'Current Sensor', ...
    [model_name '/Current sensor'], [400 315 490 370]);
current_source = add_named_block('fl_lib', 'Controlled Current Source', ...
    [model_name '/Controlled current source'], [580 310 690 380]);
reference = add_named_block('fl_lib', 'Electrical Reference', ...
    [model_name '/Electrical reference'], [165 475 215 510]);
solver_config = add_named_block('nesl_utility', 'Solver Configuration', ...
    [model_name '/Solver configuration'], [285 465 345 510]);
voltage_converter = add_named_block('nesl_utility', ...
    'PS-Simulink Converter', [model_name '/Measured voltage V'], ...
    [295 150 380 190]);
current_converter = add_named_block('nesl_utility', ...
    'PS-Simulink Converter', [model_name '/Measured current A'], ...
    [520 425 605 465]);
command_converter = add_named_block('nesl_utility', ...
    'Simulink-PS Converter', [model_name '/Command current A'], ...
    [745 445 840 485]);
set_param(voltage_converter, 'Unit', 'V');
set_param(current_converter, 'Unit', 'A');
set_param(command_converter, 'Unit', 'A');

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

caller_name = 'BMS protection C code';
caller = [model_name '/' caller_name];
add_block('simulink/User-Defined Functions/C Caller', caller, ...
    'Position', [700 45 945 365]);
set_param(caller, 'FunctionName', 'bms_protection_caller_step', ...
    'SampleTime', num2str(cfg.sample_time_s));
port_spec = get_param(caller, 'FunctionPortSpecification');
port_spec.InputArguments(4).Size = '8';
port_spec.InputArguments(5).Size = '8';
port_spec.InputArguments(6).Size = '4';
port_spec.InputArguments(7).Size = '4';
output_sizes = {'4', '4', '1', '1', '1'};
for k = 8:12
    port_spec.InputArguments(k).Scope = 'Output';
    port_spec.InputArguments(k).Size = output_sizes{k - 7};
end
set_param(model_name, 'SimulationCommand', 'update');
ports = get_param(caller, 'Ports');
assert(ports(1) == 7 && ports(2) == 6, ...
    'Unexpected unified C Caller port layout.');

add_block('simulink/Signal Attributes/Data Type Conversion', ...
    [model_name '/Voltage as single'], 'OutDataTypeStr', 'single', ...
    'Position', [445 150 545 180]);
add_block('simulink/Signal Attributes/Data Type Conversion', ...
    [model_name '/Current as single'], 'OutDataTypeStr', 'single', ...
    'Position', [520 385 620 415]);
add_line(model_name, 'Measured voltage V/1', 'Voltage as single/1', ...
    'autorouting', 'on');
add_line(model_name, 'Measured current A/1', 'Current as single/1', ...
    'autorouting', 'on');
add_line(model_name, 'Voltage as single/1', ...
    [caller_name '/1'], 'autorouting', 'on');
add_line(model_name, 'Voltage as single/1', ...
    [caller_name '/2'], 'autorouting', 'on');
add_line(model_name, 'Current as single/1', ...
    [caller_name '/3'], 'autorouting', 'on');

threshold_value = ['single(' mat2str(cfg.thresholds, 8) ')'];
delay_value = ['uint32(' mat2str(cfg.delays) ')'];
add_block('simulink/Sources/Constant', [model_name '/Threshold vector'], ...
    'Value', threshold_value, 'Position', [460 215 580 245]);
add_block('simulink/Sources/Constant', [model_name '/Delay vector'], ...
    'Value', delay_value, 'Position', [460 265 580 295]);
add_block('simulink/Discrete/Unit Delay', [model_name '/Count states'], ...
    'InitialCondition', 'uint32([0 0 0 0])', ...
    'SampleTime', num2str(cfg.sample_time_s), ...
    'Position', [1015 125 1085 155]);
add_block('simulink/Discrete/Unit Delay', [model_name '/Trip states'], ...
    'InitialCondition', 'int32([0 0 0 0])', ...
    'SampleTime', num2str(cfg.sample_time_s), ...
    'Position', [1015 185 1085 215]);
add_line(model_name, 'Threshold vector/1', [caller_name '/4'], ...
    'autorouting', 'on');
add_line(model_name, 'Delay vector/1', [caller_name '/5'], ...
    'autorouting', 'on');
add_line(model_name, 'Count states/1', [caller_name '/6'], ...
    'autorouting', 'on');
add_line(model_name, 'Trip states/1', [caller_name '/7'], ...
    'autorouting', 'on');
add_line(model_name, [caller_name '/2'], 'Count states/1', ...
    'autorouting', 'on');
add_line(model_name, [caller_name '/3'], 'Trip states/1', ...
    'autorouting', 'on');

% Requested current uses the pack convention: positive = charge,
% negative = discharge.
assert(any(cfg.current_mode == ["charge" "discharge"]), ...
    'current_mode must be "charge" or "discharge".');
assert((cfg.current_mode == "charge" && cfg.command_current_a > 0) || ...
    (cfg.current_mode == "discharge" && cfg.command_current_a < 0), ...
    ['command_current_a must be positive for charge and negative for ' ...
    'discharge.']);

% The permission output is applied one BMS tick later to break the physical
% algebraic loop and represent a sampled actuator command.
if cfg.current_mode == "charge"
    permission_port = 4;
    permission_name = 'Charge';
else
    permission_port = 5;
    permission_name = 'Discharge';
end
add_block('simulink/Discrete/Unit Delay', [model_name '/Actuator delay'], ...
    'InitialCondition', 'int32(1)', ...
    'SampleTime', num2str(cfg.sample_time_s), ...
    'Position', [1015 285 1085 315]);
add_block('simulink/Signal Attributes/Data Type Conversion', ...
    [model_name '/Allow as double'], 'OutDataTypeStr', 'double', ...
    'Position', [1135 285 1230 315]);
add_block('simulink/Sources/Constant', [model_name '/Requested current A'], ...
    'Value', num2str(cfg.command_current_a), ...
    'Position', [1135 345 1230 375]);
add_block('simulink/Math Operations/Product', ...
    [model_name '/Apply FET permission'], ...
    'Position', [1280 305 1340 365]);
% The Controlled Current Source is wired so that a positive source command
% discharges the pack. Negate the pack-convention request at this boundary.
add_block('simulink/Math Operations/Gain', ...
    [model_name '/Pack to source sign'], 'Gain', '-1', ...
    'Position', [1385 320 1435 350]);
add_line(model_name, sprintf('%s/%d', caller_name, permission_port), ...
    'Actuator delay/1', 'autorouting', 'on');
add_line(model_name, 'Actuator delay/1', 'Allow as double/1', ...
    'autorouting', 'on');
add_line(model_name, 'Allow as double/1', 'Apply FET permission/1', ...
    'autorouting', 'on');
add_line(model_name, 'Requested current A/1', ...
    'Apply FET permission/2', 'autorouting', 'on');
add_line(model_name, 'Apply FET permission/1', ...
    'Pack to source sign/1', 'autorouting', 'on');
add_line(model_name, 'Pack to source sign/1', ...
    'Command current A/1', 'autorouting', 'on');

log_signal(model_name, 'Measured voltage V/1', 'pack_voltage_v', ...
    [620 535 760 565]);
log_signal(model_name, 'Measured current A/1', 'pack_current_a', ...
    [620 585 760 615]);
log_signal(model_name, [caller_name '/1'], 'protection_status', ...
    [1115 45 1250 75]);
log_signal(model_name, [caller_name '/3'], 'protection_trips', ...
    [1115 90 1250 120]);
log_signal(model_name, [caller_name '/4'], 'charge_enable', ...
    [1285 90 1415 120]);
log_signal(model_name, [caller_name '/5'], 'discharge_enable', ...
    [1285 135 1415 165]);
log_signal(model_name, [caller_name '/6'], 'fault_mask', ...
    [1285 180 1415 210]);

set_param(model_name, 'SimulationCommand', 'update');
save_system(model_name, model_file);
sim_out = sim(model_name, 'ReturnWorkspaceOutputs', 'on');

voltage = sim_out.get('pack_voltage_v');
current = sim_out.get('pack_current_a');
status = sim_out.get('protection_status');
trips = sim_out.get('protection_trips');
charge = sim_out.get('charge_enable');
discharge = sim_out.get('discharge_enable');
fault_mask = sim_out.get('fault_mask');

trip_data = normalize_channel_data(trips.Data, 4);
target_trip = trip_data(:, cfg.target_index);
non_target = setdiff(1:4, cfg.target_index);

fprintf('Voltage range: %.4f to %.4f V\n', ...
    min(voltage.Data(:)), max(voltage.Data(:)));
fprintf('Measured current range: %.4f to %.4f A\n', ...
    min(current.Data(:)), max(current.Data(:)));
assert(all(status.Data(:) == 0), ...
    'Unified protection code reported invalid input.');
assert(~any(trip_data(:, non_target) ~= 0, 'all'), ...
    'A non-target protection tripped and masked the selected scenario.');

first_trip = find(target_trip == 1, 1, 'first');
assert(~isempty(first_trip), 'No %s Trip occurred.', cfg.scenario);
trip_time = trips.Time(first_trip);
assert(abs(trip_time - cfg.expected_trip_time_s) < 1e-6, ...
    '%s did not Trip on the configured qualification tick.', cfg.scenario);

mask_at_trip = uint32(fault_mask.Data(first_trip));
assert(bitand(mask_at_trip, cfg.target_fault_bit) ~= uint32(0), ...
    'Target fault bit was not reported at Trip.');

if cfg.current_mode == "charge"
    permission = charge;
    other_permission = discharge;
    resume_sign = 1;
else
    permission = discharge;
    other_permission = charge;
    resume_sign = -1;
end
assert(all(other_permission.Data(:) == 1), ...
    'The unrelated FET permission was unexpectedly removed.');
assert(all(permission.Data(permission.Time < trip_time) == 1), ...
    '%s FET permission was removed before the Trip delay elapsed.', ...
    permission_name);

recovery_time = NaN;
if cfg.expect_recovery
    recovery_index = find(trips.Time > trip_time & target_trip == 0, ...
        1, 'first');
    assert(~isempty(recovery_index), 'No %s Recovery occurred.', cfg.scenario);
    recovery_time = trips.Time(recovery_index);
    assert(abs(recovery_time - cfg.expected_recovery_time_s) < 1e-6, ...
        '%s did not recover on the configured qualification tick.', ...
        cfg.scenario);
    assert(all(permission.Data(permission.Time >= trip_time & ...
        permission.Time < recovery_time) == 0), ...
        '%s FET permission was not inhibited while the fault was active.', ...
        permission_name);
    assert(all(permission.Data(permission.Time >= recovery_time) == 1), ...
        '%s FET permission did not return after Recovery.', permission_name);
    cutoff = current.Time >= trip_time + cfg.sample_time_s & ...
        current.Time <= recovery_time;
    assert(any(cutoff) && all(abs(current.Data(cutoff)) < 1e-6), ...
        'Physical current was not zero during the FET cutoff interval.');
    resumed = current.Time >= recovery_time + cfg.sample_time_s;
    assert(any(resumed) && ...
        any(resume_sign * current.Data(resumed) > 1.0), ...
        'Physical current did not resume after Recovery.');
else
    assert(all(permission.Data(permission.Time >= trip_time) == 0), ...
        '%s FET permission did not remain inhibited after Trip.', ...
        permission_name);
    cutoff = current.Time >= trip_time + cfg.sample_time_s;
    assert(any(cutoff) && all(abs(current.Data(cutoff)) < 1e-6), ...
        'Physical current did not reach zero after the actuator delay.');
    assert(all(target_trip(first_trip:end) == 1), ...
        '%s unexpectedly recovered in this scenario.', cfg.scenario);
end

figure_file = fullfile(output_dir, ...
    [scenario_key '_1s4p_unified_result.png']);
fig = figure('Visible', 'off', 'Color', 'white', ...
    'Position', [100 100 950 760]);
tiledlayout(4, 1, 'TileSpacing', 'compact');
nexttile;
plot(voltage.Time, voltage.Data, 'LineWidth', 1.4);
if cfg.target_index == 1
    yline(double(cfg.thresholds(1)), '--r', 'COV Trip');
elseif cfg.target_index == 2
    yline(double(cfg.thresholds(3)), '--r', 'CUV Trip');
end
ylabel('Voltage (V)'); grid on;
title(sprintf('Unified 1S4P %s closed-loop SIL test', cfg.scenario));
nexttile;
plot(current.Time, current.Data, 'LineWidth', 1.4);
if cfg.target_index == 3
    yline(double(cfg.thresholds(5)), '--r', 'OCC Trip');
elseif cfg.target_index == 4
    yline(double(cfg.thresholds(7)), '--r', 'OCD Trip');
end
ylabel('Current (A)'); grid on;
nexttile;
stairs(trips.Time, trip_data, 'LineWidth', 1.2);
ylabel('Fault Trip'); ylim([-0.1 1.1]); grid on;
legend('COV', 'CUV', 'OCC', 'OCD', 'Location', 'eastoutside');
nexttile;
stairs(charge.Time, charge.Data, 'LineWidth', 1.3); hold on;
stairs(discharge.Time, discharge.Data, 'LineWidth', 1.3); hold off;
ylabel('FET enable'); xlabel('Time (s)'); ylim([-0.1 1.1]); grid on;
legend('Charge', 'Discharge', 'Location', 'eastoutside');
exportgraphics(fig, figure_file, 'Resolution', 160);
close(fig);

result_file = fullfile(output_dir, ...
    [scenario_key '_1s4p_unified_result.mat']);
result = struct( ...
    'scenario', cfg.scenario, ...
    'passed', true, ...
    'trip_time_s', trip_time, ...
    'recovery_time_s', recovery_time, ...
    'model_file', string(model_file), ...
    'figure_file', string(figure_file), ...
    'result_file', string(result_file));
save(result_file, 'result');

if isnan(recovery_time)
    fprintf(['PASS: %s Trip at %.3f s, target FET cutoff, and all ' ...
        'non-target protections clear.\n'], cfg.scenario, trip_time);
else
    fprintf(['PASS: %s Trip at %.3f s, Recovery at %.3f s, target FET ' ...
        'control, and all non-target protections clear.\n'], ...
        cfg.scenario, trip_time, recovery_time);
end
end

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

function data = normalize_channel_data(raw, channel_count)
data = squeeze(raw);
if isvector(data) && channel_count == 1
    data = data(:);
elseif size(data, 2) ~= channel_count && size(data, 1) == channel_count
    data = data.';
end
assert(size(data, 2) == channel_count, ...
    'Unexpected protection-state signal dimensions.');
end
