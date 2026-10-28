function cfg = bms_scenario_config(scenario)
%BMS_SCENARIO_CONFIG Return isolated settings for one protection scenario.
%   All four protections remain active. Non-target thresholds are moved
%   outside the requested operating condition so the selected fault is not
%   masked by another protection.
%
%   Settings shared by every scenario and the expected Trip/Recovery time
%   calculation are defined here. Scenario-specific settings are defined in
%   Scenarios/scenario_<name>.m, for example Scenarios/scenario_cov.m.

scenario = upper(string(scenario));
if ~isscalar(scenario)
    error('Scenario must be one scalar string.');
end

supported_scenarios = ["COV" "CUV" "OCC" "OCD"];
if ~any(scenario == supported_scenarios)
    error('Unsupported scenario "%s". Use COV, CUV, OCC, or OCD.', ...
        scenario);
end
addpath(fullfile(fileparts(mfilename('fullpath')), 'Scenarios'));

cfg = struct;
cfg.scenario = scenario;
cfg.sample_time_s = 0.1;
cfg.delays = uint32([50 20 50 20 20 10 20 10]);
cfg.stop_time_s = 8;
cfg.expect_recovery = true;

% These first structural scenarios intentionally satisfy the selected Trip
% condition from t=0. Future drive-cycle scenarios must derive the condition
% onset from the sampled signal before calculating an expected Trip time.
cfg.fault_condition_start_s = 0;

scenario_function = ['scenario_' lower(char(scenario))];
cfg = feval(scenario_function, cfg);

trip_delay_indices = [1 3 5 7];
recovery_delay_indices = [2 4 6 8];
cfg.expected_trip_time_s = ...
    cfg.fault_condition_start_s + ...
    (double(cfg.delays(trip_delay_indices(cfg.target_index))) - 1) * ...
    cfg.sample_time_s;
cfg.expected_recovery_time_s = cfg.expected_trip_time_s + ...
    double(cfg.delays(recovery_delay_indices(cfg.target_index))) * ...
    cfg.sample_time_s;
cfg.target_fault_bit = bitshift(uint32(1), cfg.target_index - 1);
end
