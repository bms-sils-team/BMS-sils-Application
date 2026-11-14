% TEST_DUT_COMMANDS  The closed loop gives a DUT its commands and asks for its report.
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_dut_commands.m')"
%
% A DUT can define two more optional entries next to bms_dut_step_v2: the command entry
% (dut/interface/bms_dut_v2_command.h, what reaches the pack from outside) and the report entry
% (dut/interface/bms_dut_v2_report.h, what the firmware sends out). A job names them
% (job.dut.command_entry, job.dut.report_entry) when the sources define them and may carry a
% command schedule (job.stimulus.commands). The harness then hands the DUT the command values of
% every tick before its step and asks for the report after it; run_job writes commands.csv and
% report.csv.
%
% The DUT is the gauge IC + host MCU example with SMBus (dut/examples/gauge_host_smbus), all eight
% sources. Its host shuts the pack down on request: in the third poll with the request it opens
% both FETs through the gauge, and one poll later it lets the supply of its board go.
%
% Part A, keys only (3S4P, no model is built):
%   an empty command or report field does not change the DUT key; the entries are part of the key;
%   a name that is no C identifier is refused.
% Part B, four short jobs in this one MATLAB session (3S4P, shared cache engine/harness):
%   1  all four optional entries, no command schedule: the harness has the command block in front
%      of the step block and the report block behind it; commands.csv holds the defaults, report.csv
%      what the host sends; one row per tick in both.
%   2  the same harness with a shutdown request from t = 1.0 s (tick 10): both FETs are off in tick
%      12, the supply-hold pin is low from tick 13, the report says "shut down" from tick 12 and is
%      silent from tick 14, and the current command of the pack is zero from tick 13 on. The command
%      of a tick reaches the DUT before the step of that tick: one tick later would show here.
%   3  the same job again: every CSV file is byte-identical (the reset entry, determinism).
%   4  the reset and telemetry entries only, with the same command schedule in the job: the DUT is
%      not given the commands; no commands.csv and no report.csv; signals.csv and plant.csv are
%      byte-identical to run 1, so the command block changes nothing the platform judges.
% Writes runs/dut_commands/summary.json.

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
fprintf("MATLAB %s\n", version);
t_all = tic;
tmp = string(tempname);
mkdir(tmp);
example = fullfile(repo, "dut", "examples", "gauge_host_smbus");
sources = ["firmware/gauge_drv.c", "firmware/host_app.c", "sim/sim_board.c", "sim/sim_command.c", "sim/sim_entry.c", ...
    "sim/sim_report.c", "sim/sim_telemetry.c", "sim/virtual_gauge.c"];
include_dirs = ["dut/examples/gauge_host_smbus/firmware", "dut/examples/gauge_host_smbus/sim", "dut/interface"];
RESET = "bms_dut_reset_v2";
TELEMETRY = "bms_dut_telemetry_v2";
COMMAND = "bms_dut_command_v2";
REPORT = "bms_dut_report_v2";
slots = bms_engine.dut_command_slots();
assert(numel(slots.names) == 16 && numel(slots.defaults) == 16 && numel(slots.report_names) == 16, "sixteen slots each");

% ---- Part A: the DUT key
dut = struct("entry", "bms_dut_step_v2", "sources", fullfile(example, sources), ...
    "include_dirs", fullfile(repo, include_dirs), "reset_entry", RESET, "telemetry_entry", TELEMETRY);
k_two = bms_engine.build_harness(3, 4, dut, KeyOnly = true);
dut_empty = dut;
dut_empty.command_entry = "";
dut_empty.report_entry = [];
k_empty = bms_engine.build_harness(3, 4, dut_empty, KeyOnly = true);
dut_cmd = dut;
dut_cmd.command_entry = COMMAND;
k_cmd = bms_engine.build_harness(3, 4, dut_cmd, KeyOnly = true);
dut_all = dut_cmd;
dut_all.report_entry = REPORT;
k_all = bms_engine.build_harness(3, 4, dut_all, KeyOnly = true);
assert(k_two.dut_key_sha256 == k_empty.dut_key_sha256, "A: an empty command or report field changes the DUT key");
assert(numel(unique([k_two.dut_key_sha256, k_cmd.dut_key_sha256, k_all.dut_key_sha256])) == 3, ...
    "A: the command and report entries must be part of the DUT key");
bad = dut;
bad.command_entry = "bms_dut_command_v2(0); system";
refused = false;
try
    bms_engine.build_harness(3, 4, bad, KeyOnly = true);
catch err
    refused = string(err.identifier) == "bms_engine:buildHarness:badEntry";
end
assert(refused, "A: a command entry that is no C identifier must be refused");
fprintf("A: DUT keys %s (reset, telemetry), %s (and command), %s (and report)\n", k_two.dut_key, k_cmd.dut_key, k_all.dut_key);

% ---- Part B: four jobs in this session
job = jsondecode(fileread(fullfile(repo, "engine", "tests", "jobs", "smoke_cov_3s4p.json")));
job.sim.coverage = false;
job.stimulus.stop_time_s = 3.0;
job.dut.sources = cellstr("dut/examples/gauge_host_smbus/" + sources);
job.dut.include_dirs = cellstr(include_dirs);
job.dut.reset_entry = RESET;
job.dut.telemetry_entry = TELEMETRY;
shutdown = struct("t", [0; 1.0], "values", struct("shutdown_request", [0; 1]));
kinds = ["defaults", "shutdown", "shutdown", "no_entries"];
runs = cell(1, numel(kinds));
models = strings(1, numel(kinds));
try
    for k = 1:numel(kinds)
        j = job;
        j.id = "DUT-COMMANDS-" + k;
        if kinds(k) ~= "no_entries"
            j.dut.command_entry = COMMAND;
            j.dut.report_entry = REPORT;
        end
        if kinds(k) ~= "defaults"
            j.stimulus.commands = shutdown;
        end
        job_file = fullfile(tmp, "job" + k + ".json");
        write_text(job_file, jsonencode(j, "PrettyPrint", true));
        out = fullfile(tmp, "run" + k);
        r = bms_engine.run_job(job_file, out);
        assert(r.engine_status == "ok", "B%d: run_job failed: %s", k, r.error);
        models(k) = string(r.model);
        mdl = char(r.model);
        runs{k} = struct("r", r, "out", out, "signals", fileread(fullfile(out, "signals.csv")), ...
            "plant", fileread(fullfile(out, "plant.csv")), "telemetry", fileread(fullfile(out, "telemetry.csv")));
        has_cmd = getSimulinkBlockHandle([mdl '/DUT command']) ~= -1;
        has_rpt = getSimulinkBlockHandle([mdl '/DUT report']) ~= -1;
        source_code = string(get_param(mdl, "SimCustomSourceCode"));
        if kinds(k) == "no_entries"
            assert(~has_cmd && ~has_rpt, "B%d: a DUT without the entries has no command and no report block", k);
            assert(~contains(source_code, "bms_sils_command_before_step") && ~contains(source_code, "bms_sils_report_after_step"), ...
                "B%d: callers of entries the job does not name", k);
            assert(~isfile(fullfile(out, "commands.csv")) && ~isfile(fullfile(out, "report.csv")), ...
                "B%d: commands.csv or report.csv without the entries", k);
            assert(~isfield(r.dut, "command_entry") && ~isfield(r.dut, "report_entry"), "B%d: optional keys in result.dut", k);
            assert(~isfield(r.artifacts, "commands_csv") && ~isfield(r.artifacts, "report_csv"), "B%d: artifacts", k);
            src = feeding([mdl '/DUT'], 1);
            assert(string(get_param(src, "Parent")) == string(mdl) + "/single_vmax", ...
                "B%d: without the command entry the first DUT input comes from the input conditioning", k);
        else
            assert(has_cmd && has_rpt, "B%d: the harness needs the command and the report block", k);
            src = feeding([mdl '/DUT'], 1);
            assert(string(get_param(src, "Parent")) == string(mdl) + "/DUT command" && get_param(src, "PortNumber") == 1, ...
                "B%d: the first DUT input must come from the command block, so that it runs before the step", k);
            src = feeding([mdl '/DUT command'], 2);
            assert(string(get_param(src, "Parent")) == string(mdl) + "/single_vmax", ...
                "B%d: the command block must pass the first DUT input through", k);
            src = feeding([mdl '/DUT report'], 1);
            assert(string(get_param(src, "Parent")) == string(mdl) + "/DUT" && get_param(src, "PortNumber") == 1, ...
                "B%d: the report block must be fed by the status output of the DUT block", k);
            assert(contains(source_code, "bms_sils_command_before_step") && contains(source_code, "bms_sils_report_after_step") ...
                && contains(source_code, "bms_sils_telemetry_after_step"), "B%d: the custom source code lacks a caller", k);
            assert(string(r.dut.command_entry) == COMMAND && string(r.dut.report_entry) == REPORT, "B%d: result.dut", k);
            assert(string(r.artifacts.commands_csv) == "commands.csv" && string(r.artifacts.report_csv) == "report.csv", ...
                "B%d: result.json does not name the two files", k);
            runs{k}.commands_text = fileread(fullfile(out, "commands.csv"));
            runs{k}.report_text = fileread(fullfile(out, "report.csv"));
            runs{k}.C = readtable(fullfile(out, "commands.csv"), "VariableNamingRule", "preserve");
            runs{k}.R = readtable(fullfile(out, "report.csv"), "VariableNamingRule", "preserve");
            assert(isequal(string(runs{k}.C.Properties.VariableNames), ["t", "cmd_" + slots.names]), "B%d: commands.csv columns", k);
            assert(isequal(string(runs{k}.R.Properties.VariableNames), ["t", "rpt_" + slots.report_names]), "B%d: report.csv columns", k);
            assert(height(runs{k}.C) == r.ticks && height(runs{k}.R) == r.ticks, "B%d: one row per tick", k);
        end
        runs{k}.S = readtable(fullfile(out, "signals.csv"));
        runs{k}.T = readtable(fullfile(out, "telemetry.csv"), "VariableNamingRule", "preserve");
        runs{k}.P = readtable(fullfile(out, "plant.csv"));
        fprintf("B%d (%s): %s, harness %s (%s), %d ticks\n", k, kinds(k), r.engine_status, r.model, r.harness.status, r.ticks);
        if (k == 3 || k == 4) && bdIsLoaded(mdl)
            close_system(mdl, 0);   % the runs of this harness are done: one harness in memory at a time
        end
    end

    n = runs{1}.r.ticks;
    assert(n == 31, "B: expected 31 ticks, got %d", n);
    tick = (0:n - 1)';

    % ---- run 1: the defaults of a pack that runs on its own
    C = runs{1}.C;
    R = runs{1}.R;
    assert(max(abs(C.t - runs{1}.S.t)) < 1e-12 && max(abs(R.t - runs{1}.S.t)) < 1e-12, "B1: the tick times differ");
    for s = 1:10
        assert(all(C.("cmd_" + slots.names(s)) == slots.defaults(s)), "B1: %s is not at its default", slots.names(s));
    end
    for s = 11:16
        assert(all(isnan(C.("cmd_" + slots.names(s)))), "B1: a spare slot without a value must be NaN");
    end
    assert(all(abs(R.rpt_charge_voltage_v - 12.6) < 1e-5) && all(abs(R.rpt_charge_current_a - 3.888) < 1e-5), ...
        "B1: the host asks a charger for 12.6 V and 3.888 A");
    assert(all(abs(R.rpt_charge_limit_a - 9.72) < 1e-5) && all(abs(R.rpt_discharge_limit_a - 19.44) < 1e-5), "B1: limits");
    assert(isequal(R.rpt_alive_counter, tick + 1) && all(R.rpt_fault_pin == 0) && all(R.rpt_power_mode == 0), "B1: alive, fault, mode");
    assert(all(isnan(R.rpt_heater_drive)) && all(isnan(R.rpt_spare_15)), "B1: values the host does not send must be NaN");
    assert(all(runs{1}.S.charge_enable == 1) && all(runs{1}.S.discharge_enable == 1), "B1: both FETs stay on");
    assert(all(runs{1}.T.fw_supply_hold == 1) && isequal(runs{1}.T.fw_spare, tick + 1), "B1: the host runs in every tick");

    % ---- run 2: a shutdown request from tick 10
    C = runs{2}.C;
    R = runs{2}.R;
    S = runs{2}.S;
    T = runs{2}.T;
    P = runs{2}.P;
    assert(isequal(C.cmd_shutdown_request, double(tick >= 10)), "B2: the request must hold from tick 10");
    assert(all(C.cmd_charge_request == 1) && all(C.cmd_heartbeat == 1), "B2: the other commands stay at their defaults");
    assert(isequal(double(S.charge_enable), double(tick < 12)) && isequal(double(S.discharge_enable), double(tick < 12)), ...
        "B2: both FETs must be off from tick 12, the third poll with the request (first off at tick %d)", find(S.charge_enable == 0, 1) - 1);
    assert(isequal(T.fw_supply_hold, double(tick < 13)), "B2: the supply-hold pin must be low from tick 13");
    assert(isequal(T.fw_spare, min(tick + 1, 14)), "B2: the host must stop polling after tick 13");
    assert(isequal(R.rpt_power_mode, 2 * double(tick >= 12)), "B2: the power mode must be 2 from tick 12");
    assert(isequal(isnan(R.rpt_alive_counter), tick >= 14) && isequal(R.rpt_alive_counter(1:14), (1:14)'), ...
        "B2: the host must send its last report in tick 13");
    assert(all(R.rpt_discharge_limit_a(13:14) == 0) && all(abs(R.rpt_discharge_limit_a(1:12) - 19.44) < 1e-5), "B2: limits");
    assert(all(S.status == 0) && all(S.fault_mask == 0), "B2: a shutdown on request is no fault");
    assert(all(P.i_cmd_a(P.t >= 1.35) == 0) && all(abs(P.i_cmd_a(P.t <= 1.25) - 8) < 1e-9), ...
        "B2: the current command must be zero one tick after the FETs open");
    assert(~strcmp(runs{2}.signals, runs{1}.signals), "B2: the request must show in signals.csv");

    % ---- run 3: the same job again
    for f = ["signals", "plant", "telemetry", "commands_text", "report_text"]
        assert(strcmp(runs{3}.(f), runs{2}.(f)), "B3: %s differs from run 2", f);
    end

    % ---- run 4: a DUT that is not given the commands
    assert(strcmp(runs{4}.signals, runs{1}.signals), "B4: signals.csv differs from run 1");
    assert(strcmp(runs{4}.plant, runs{1}.plant), "B4: plant.csv differs from run 1");
    assert(strcmp(runs{4}.telemetry, runs{1}.telemetry), "B4: telemetry.csv differs from run 1");
    assert(models(1) == models(2) && models(2) == models(3) && models(4) ~= models(1), "B: one harness model per set of optional entries");
catch err
    cleanup(models, tmp);
    rethrow(err);
end
cleanup(models, tmp);

summary = struct("created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")), ...
    "matlab", string(version), "part_a", "passed", "part_b", "passed", "ticks", n, ...
    "harness_with_entries", models(1), "harness_without", models(4), ...
    "fets_off_at_tick", 12, "supply_low_from_tick", 13, "elapsed_s", round(toc(t_all), 1));
out_dir = fullfile(repo, "runs", "dut_commands");
if ~isfolder(out_dir)
    mkdir(out_dir);
end
write_text(fullfile(out_dir, "summary.json"), jsonencode(summary, "PrettyPrint", true));
fprintf("PASS: commands and reports of a DUT in the closed loop (%.1f s) -> %s\n", toc(t_all), fullfile(out_dir, "summary.json"));


function src = feeding(block, port)
% The output port that feeds input `port` of `block`.
ph = get_param(block, "PortHandles");
src = get_param(get_param(ph.Inport(port), "Line"), "SrcPortHandle");
end


function write_text(f, txt)
fid = fopen(f, "w", "n", "UTF-8");
assert(fid > 0, "cannot write %s", f);
fwrite(fid, char(txt), "char");
fclose(fid);
end


function cleanup(models, tmp)
for m = unique(models(strlength(models) > 0))
    if bdIsLoaded(char(m))
        close_system(char(m), 0);
    end
end
if isfolder(tmp)
    try
        rmdir(tmp, "s");
    catch
    end
end
end
