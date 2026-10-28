% Build and run a host-executed OCC/Simulink smoke test.
% Positive current means charge; negative current means discharge.

project_dir = fileparts(mfilename('fullpath'));
cd(project_dir);
model_name = 'bms_occ_sil_smoke';

if bdIsLoaded(model_name)
    close_system(model_name, 0);
end
new_system(model_name);
set_param(model_name, 'SolverType', 'Fixed-step', ...
    'Solver', 'FixedStepDiscrete', 'FixedStep', '0.1', ...
    'StopTime', '8');
set_param(model_name, 'SimCustomHeaderCode', '#include "occ.h"', ...
    'SimUserSources', 'src/occ.c', 'SimUserIncludeDirs', 'src');

caller = [model_name '/OCC C code'];
add_block('simulink/User-Defined Functions/C Caller', caller, ...
    'Position', [420 100 640 465]);
set_param(caller, 'FunctionName', 'occ_step', 'SampleTime', '0.1');

port_spec = get_param(caller, 'FunctionPortSpecification');
for k = 8:10
    port_spec.InputArguments(k).Scope = 'Output';
    port_spec.InputArguments(k).Size = '1';
end
set_param(model_name, 'SimulationCommand', 'update');
assert(isequal(get_param(caller, 'Ports'), [7 4 0 0 0 0 0 0 0 0]), ...
    'Unexpected C Caller port layout.');

sample_time_s = 0.1;
time_s = (0:sample_time_s:8)';
current_a = single(10.0 * ones(size(time_s)));
current_a(time_s >= 2.0 & time_s < 4.0) = single(45.0);
current_a(time_s >= 4.0 & time_s < 6.0) = single(20.0);
current_a(time_s >= 6.0) = single(5.0);
assignin('base', 'occ_current_stimulus', timeseries(current_a, time_s));

add_block('simulink/Sources/From Workspace', ...
    [model_name '/Measured pack current'], ...
    'VariableName', 'occ_current_stimulus', ...
    'Position', [45 100 225 140]);
add_block('simulink/Sources/Constant', [model_name '/Trip current'], ...
    'Value', 'single(40.0)', 'Position', [45 170 225 205]);
add_block('simulink/Sources/Constant', [model_name '/Recovery current'], ...
    'Value', 'single(5.0)', 'Position', [45 230 225 265]);
add_block('simulink/Sources/Constant', [model_name '/Trip delay ticks'], ...
    'Value', 'uint32(20)', 'Position', [45 290 225 325]);
add_block('simulink/Sources/Constant', [model_name '/Recovery delay ticks'], ...
    'Value', 'uint32(10)', 'Position', [45 350 225 385]);
add_block('simulink/Discrete/Unit Delay', [model_name '/Count state'], ...
    'InitialCondition', 'uint32(0)', 'SampleTime', '0.1', ...
    'Position', [285 405 335 435]);
add_block('simulink/Discrete/Unit Delay', [model_name '/Trip state'], ...
    'InitialCondition', 'int32(0)', 'SampleTime', '0.1', ...
    'Position', [285 465 335 495]);

add_line(model_name, 'Measured pack current/1', 'OCC C code/1', ...
    'autorouting', 'on');
add_line(model_name, 'Trip current/1', 'OCC C code/2', ...
    'autorouting', 'on');
add_line(model_name, 'Recovery current/1', 'OCC C code/3', ...
    'autorouting', 'on');
add_line(model_name, 'Trip delay ticks/1', 'OCC C code/4', ...
    'autorouting', 'on');
add_line(model_name, 'Recovery delay ticks/1', 'OCC C code/5', ...
    'autorouting', 'on');
add_line(model_name, 'Count state/1', 'OCC C code/6', ...
    'autorouting', 'on');
add_line(model_name, 'Trip state/1', 'OCC C code/7', ...
    'autorouting', 'on');
add_line(model_name, 'OCC C code/2', 'Count state/1', ...
    'autorouting', 'on');
add_line(model_name, 'OCC C code/3', 'Trip state/1', ...
    'autorouting', 'on');

out_names = {'occ_status', 'occ_count', 'occ_trip', 'charge_enable'};
for k = 1:4
    block_name = [model_name '/Log ' out_names{k}];
    add_block('simulink/Sinks/To Workspace', block_name, ...
        'VariableName', out_names{k}, 'SaveFormat', 'Timeseries', ...
        'Position', [760 100 + 75 * (k - 1) 895 130 + 75 * (k - 1)]);
    add_line(model_name, sprintf('OCC C code/%d', k), ...
        sprintf('Log %s/1', out_names{k}), 'autorouting', 'on');
end

set_param(model_name, 'SimulationCommand', 'update');
save_system(model_name, fullfile(project_dir, [model_name '.slx']));

sim_out = sim(model_name, 'ReturnWorkspaceOutputs', 'on');
trip = sim_out.get('occ_trip');
charge = sim_out.get('charge_enable');
status = sim_out.get('occ_status');
trip_index = find(trip.Data(:) == 1, 1, 'first');
assert(~isempty(trip_index), 'OCC did not trip.');
trip_time = trip.Time(trip_index);
recovery_index = find(trip.Time > trip_time & trip.Data(:) == 0, 1, 'first');
assert(~isempty(recovery_index), 'OCC did not recover.');
recovery_time = trip.Time(recovery_index);

assert(all(status.Data(:) == 0), 'OCC C function reported an error.');
assert(abs(trip_time - 3.9) < 1e-6, ...
    'OCC Trip did not occur on the 20th overcurrent tick.');
assert(abs(recovery_time - 6.9) < 1e-6, ...
    'OCC Recovery did not occur on the 10th Recovery tick.');
assert(all(charge.Data(charge.Time < 3.9) == 1), ...
    'Charging was inhibited before the OCC delay elapsed.');
assert(all(charge.Data(charge.Time >= 3.9 & charge.Time < 6.9) == 0), ...
    'Charging was not inhibited while OCC was latched.');
assert(all(charge.Data(charge.Time >= 6.9) == 1), ...
    'Charging did not recover after the OCC Recovery delay.');

fprintf(['PASS: Simulink called occ_step; Trip at %.1f s, ' ...
    'Recovery at %.1f s.\n'], trip_time, recovery_time);
