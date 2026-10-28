function results = run_bms_scenario(scenario)
%RUN_BMS_SCENARIO Run one or all unified 1S4P protection SIL scenarios.
%
% Examples from the bms_sils folder:
%   result  = run_bms_scenario("COV");
%   result  = run_bms_scenario("CUV");
%   result  = run_bms_scenario("OCC");
%   result  = run_bms_scenario("OCD");
%   results = run_bms_scenario("ALL");
%
% Scenario settings are in scenarios/scenario_<name>.m. Each run writes its
% model, result figure, and result MAT file to Output/<SCENARIO>/.

if nargin ~= 1
    error('Specify COV, CUV, OCC, OCD, or ALL.');
end

scenario = upper(string(scenario));
if ~isscalar(scenario)
    error('Scenario must be one scalar string.');
end

if verLessThan('matlab', '26.1')
    error(['This project requires MATLAB R2026a or newer. Start R2026a ' ...
        'and run the command again.']);
end

project_dir = fileparts(mfilename('fullpath'));
old_dir = pwd;
restore_dir = onCleanup(@() cd(old_dir)); %#ok<NASGU>
cd(project_dir);

lib_file = fullfile(project_dir, 'battery_lib', 'bms_1s4p_lib.slx');
if ~isfile(lib_file)
    fprintf('Generic 1S4P library is missing; building it once.\n');
    run(fullfile(project_dir, 'build_generic_1s4p.m'));
end

if scenario == "ALL"
    scenario_list = ["COV" "CUV" "OCC" "OCD"];
else
    valid = ["COV" "CUV" "OCC" "OCD"];
    if ~any(scenario == valid)
        error('Unsupported scenario "%s". Use COV, CUV, OCC, OCD, or ALL.', ...
            scenario);
    end
    scenario_list = scenario;
end

results = repmat(struct( ...
    'scenario', "", ...
    'passed', false, ...
    'trip_time_s', NaN, ...
    'recovery_time_s', NaN, ...
    'model_file', "", ...
    'figure_file', "", ...
    'result_file', ""), 1, numel(scenario_list));

for k = 1:numel(scenario_list)
    fprintf('\n=== Unified BMS protection scenario: %s ===\n', ...
        scenario_list(k));
    cfg = bms_scenario_config(scenario_list(k));
    results(k) = build_bms_1s4p_closed_loop(cfg);
end

fprintf('\nPASS: %d unified scenario(s) completed.\n', numel(results));
end
