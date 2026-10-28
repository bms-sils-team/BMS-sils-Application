% Build and run a host-executed CUV/Simulink smoke test.
% The illustrative voltage stimulus is deliberately separate from the
% eventual calibrated 1S4P battery model.

project_dir = fileparts(mfilename('fullpath'));
cd(project_dir);
model_name = 'bms_cuv_sil_smoke';

if bdIsLoaded(model_name)
    close_system(model_name, 0);
end
new_system(model_name);
set_param(model_name, 'SolverType', 'Fixed-step', ...
    'Solver', 'FixedStepDiscrete', 'FixedStep', '0.1', ...
    'StopTime', '12');
set_param(model_name, 'SimCustomHeaderCode', '#include "cuv.h"', ...
    'SimUserSources', 'src/cuv.c', 'SimUserIncludeDirs', 'src');

caller = [model_name '/CUV C code'];
add_block('simulink/User-Defined Functions/C Caller', caller, ...
    'Position', [420 100 640 465]);
set_param(caller, 'FunctionName', 'cuv_step', 'SampleTime', '0.1');

% Pointer arguments are outputs only. The default is InputOutput, which
% would add three unwanted input ports to the block.
port_spec = get_param(caller, 'FunctionPortSpecification');
for k = 8:10
    port_spec.InputArguments(k).Scope = 'Output';
    port_spec.InputArguments(k).Size = '1';
end
set_param(model_name, 'SimulationCommand', 'update');
assert(isequal(get_param(caller, 'Ports'), [7 4 0 0 0 0 0 0 0 0]), ...
    'Unexpected C Caller port layout.');

sample_time_s = 0.1;
time_s = (0:sample_time_s:12)';
voltage_v = single(3.30 * ones(size(time_s)));
voltage_v(time_s >= 2.0 & time_s < 7.0) = single(2.95);
voltage_v(time_s >= 7.0 & time_s < 9.0) = single(3.10);
voltage_v(time_s >= 9.0) = single(3.20);
assignin('base', 'cuv_voltage_stimulus', timeseries(voltage_v, time_s));

add_block('simulink/Sources/From Workspace', ...
    [model_name '/Measured group voltage'], ...
    'VariableName', 'cuv_voltage_stimulus', ...
    'Position', [45 100 225 140]);
add_block('simulink/Sources/Constant', [model_name '/Trip voltage'], ...
    'Value', 'single(3.00)', 'Position', [45 170 225 205]);
add_block('simulink/Sources/Constant', [model_name '/Recovery voltage'], ...
    'Value', 'single(3.20)', 'Position', [45 230 225 265]);
add_block('simulink/Sources/Constant', [model_name '/Trip delay ticks'], ...
    'Value', 'uint32(50)', 'Position', [45 290 225 325]);
add_block('simulink/Sources/Constant', [model_name '/Recovery delay ticks'], ...
    'Value', 'uint32(20)', 'Position', [45 350 225 385]);
add_block('simulink/Discrete/Unit Delay', [model_name '/Count state'], ...
    'InitialCondition', 'uint32(0)', 'SampleTime', '0.1', ...
    'Position', [285 405 335 435]);
add_block('simulink/Discrete/Unit Delay', [model_name '/Trip state'], ...
    'InitialCondition', 'int32(0)', 'SampleTime', '0.1', ...
    'Position', [285 465 335 495]);

add_line(model_name, 'Measured group voltage/1', 'CUV C code/1', ...
    'autorouting', 'on');
add_line(model_name, 'Trip voltage/1', 'CUV C code/2', ...
    'autorouting', 'on');
add_line(model_name, 'Recovery voltage/1', 'CUV C code/3', ...
    'autorouting', 'on');
add_line(model_name, 'Trip delay ticks/1', 'CUV C code/4', ...
    'autorouting', 'on');
add_line(model_name, 'Recovery delay ticks/1', 'CUV C code/5', ...
    'autorouting', 'on');
add_line(model_name, 'Count state/1', 'CUV C code/6', ...
    'autorouting', 'on');
add_line(model_name, 'Trip state/1', 'CUV C code/7', ...
    'autorouting', 'on');
add_line(model_name, 'CUV C code/2', 'Count state/1', ...
    'autorouting', 'on');
add_line(model_name, 'CUV C code/3', 'Trip state/1', ...
    'autorouting', 'on');

out_names = {'cuv_status', 'cuv_count', 'cuv_trip', 'discharge_enable'};
for k = 1:4
    block_name = [model_name '/Log ' out_names{k}];
    add_block('simulink/Sinks/To Workspace', block_name, ...
        'VariableName', out_names{k}, 'SaveFormat', 'Timeseries', ...
        'Position', [760 100 + 75 * (k - 1) 895 130 + 75 * (k - 1)]);
    add_line(model_name, sprintf('CUV C code/%d', k), ...
        sprintf('Log %s/1', out_names{k}), 'autorouting', 'on');
end

set_param(model_name, 'SimulationCommand', 'update');
save_system(model_name, fullfile(project_dir, [model_name '.slx']));

sim_out = sim(model_name, 'ReturnWorkspaceOutputs', 'on');
trip = sim_out.get('cuv_trip');
discharge = sim_out.get('discharge_enable');
status = sim_out.get('cuv_status');
trip_index = find(trip.Data(:) == 1, 1, 'first');
assert(~isempty(trip_index), 'CUV did not trip.');
trip_time = trip.Time(trip_index);
recovery_index = find(trip.Time > trip_time & trip.Data(:) == 0, 1, 'first');
assert(~isempty(recovery_index), 'CUV did not recover.');
recovery_time = trip.Time(recovery_index);

assert(all(status.Data(:) == 0), 'C function reported an error.');
assert(abs(trip_time - 6.9) < 1e-6, ...
    'CUV trip did not occur on the 50th low-voltage tick.');
assert(abs(recovery_time - 10.9) < 1e-6, ...
    'CUV recovery did not occur on the 20th recovery-voltage tick.');
assert(all(discharge.Data(discharge.Time < 6.9) == 1), ...
    'Discharging was inhibited before the delay elapsed.');
assert(all(discharge.Data(discharge.Time >= 6.9 & ...
    discharge.Time < 10.9) == 0), ...
    'Discharging was not inhibited while CUV was latched.');
assert(all(discharge.Data(discharge.Time >= 10.9) == 1), ...
    'Discharging did not recover after the recovery delay.');

fprintf(['PASS: Simulink called cuv_step; trip at %.1f s, ' ...
    'recovery at %.1f s.\n'], trip_time, recovery_time);
