% TEST_DUT_OPTIONAL_ENTRIES  The closed loop calls the optional entries of the DUT interface.
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_dut_optional_entries.m')"
%
% A DUT can define two optional entries next to bms_dut_step_v2: the reset entry
% (dut/interface/bms_dut_v2_reset.h) and the telemetry entry (dut/interface/bms_dut_v2_telemetry.h).
% A job names them (job.dut.reset_entry, job.dut.telemetry_entry) when the sources define them. The
% harness then calls the reset entry when a simulation starts and asks the telemetry entry after
% every step; run_job writes the answers to telemetry.csv.
%
% The DUT here is the gauge IC + host MCU example with SMBus (dut/examples/gauge_host_smbus). Its
% host firmware keeps internal state, and its telemetry carries the poll counter of the host in the
% spare value, so a reset of the board shows: the counter of a run then starts at 1.
%
% Part A, keys only (3S4P, no model is built):
%   the same sources give three different DUT keys (no optional entry, the telemetry entry, both), a
%   key does not depend on an empty optional field, and a name that is no C identifier is refused.
% Part B, six short jobs in this one MATLAB session (3S4P, shared cache engine/harness):
%   1, 2  both entries, twice: the harness has the telemetry C Caller fed by the status of the step
%         and the reset call as its initialize code; telemetry.csv has one row per tick; the poll
%         counter runs 1..N in both runs, and the three CSV files of both runs are byte-identical.
%   3, 4  the telemetry entry only, twice: no initialize code. The platform resets nothing here, so the
%         start state of the second run is left to Simulink. The test asserts only that the counter
%         counts every tick, and records in its summary where the second run started (observed on
%         R2026a, 2026-11-13: at 1 again, Simulink had put the static variables back).
%   5, 6  no optional entry, twice: the harness has no telemetry block, no initialize code and the
%         header code it had before; no telemetry.csv; result.json has no optional key.
%   signals.csv and plant.csv are byte-identical in all six runs: calling the optional entries
%   changes nothing the platform judges.
% Writes runs/dut_optional_entries/summary.json.

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
fprintf("MATLAB %s\n", version);
t_all = tic;
tmp = string(tempname);
mkdir(tmp);
example = fullfile(repo, "dut", "examples", "gauge_host_smbus");
sources = ["firmware/gauge_drv.c", "firmware/host_app.c", "sim/sim_board.c", "sim/sim_entry.c", ...
    "sim/sim_telemetry.c", "sim/virtual_gauge.c"];
include_dirs = ["dut/examples/gauge_host_smbus/firmware", "dut/examples/gauge_host_smbus/sim", "dut/interface"];
RESET = "bms_dut_reset_v2";
TELEMETRY = "bms_dut_telemetry_v2";
columns = ["t", "fw_max_group_voltage_v", "fw_min_group_voltage_v", "fw_pack_current_a", "fw_temperature_c", ...
    "fw_soc_pct", "fw_status", "fw_supply_hold", "fw_spare"];

% ---- Part A: the DUT key
dut = struct("entry", "bms_dut_step_v2", "sources", fullfile(example, sources), ...
    "include_dirs", fullfile(repo, include_dirs));
k_plain = bms_engine.build_harness(3, 4, dut, KeyOnly = true);
dut_empty = dut;
dut_empty.reset_entry = "";
dut_empty.telemetry_entry = [];
k_empty = bms_engine.build_harness(3, 4, dut_empty, KeyOnly = true);
dut_tele = dut;
dut_tele.telemetry_entry = TELEMETRY;
k_tele = bms_engine.build_harness(3, 4, dut_tele, KeyOnly = true);
dut_both = dut_tele;
dut_both.reset_entry = RESET;
k_both = bms_engine.build_harness(3, 4, dut_both, KeyOnly = true);
assert(k_plain.dut_key_sha256 == k_empty.dut_key_sha256, "A: an empty optional field changes the DUT key");
keys = [k_plain.dut_key_sha256, k_tele.dut_key_sha256, k_both.dut_key_sha256];
assert(numel(unique(keys)) == 3, "A: the optional entries must be part of the DUT key");
assert(k_plain.source_sha256 == k_both.source_sha256, "A: the sources are the same");
bad = dut;
bad.reset_entry = "bms_dut_reset_v2(); system";
refused = false;
try
    bms_engine.build_harness(3, 4, bad, KeyOnly = true);
catch err
    refused = string(err.identifier) == "bms_engine:buildHarness:badEntry";
end
assert(refused, "A: a reset entry that is no C identifier must be refused");
fprintf("A: DUT keys %s (no optional entry), %s (telemetry), %s (reset and telemetry)\n", ...
    k_plain.dut_key, k_tele.dut_key, k_both.dut_key);

% ---- Part B: six jobs in this session
job = jsondecode(fileread(fullfile(repo, "engine", "tests", "jobs", "smoke_cov_3s4p.json")));
job.sim.coverage = false;
job.stimulus.stop_time_s = 3.0;
job.dut.sources = cellstr("dut/examples/gauge_host_smbus/" + sources);
job.dut.include_dirs = cellstr(include_dirs);
kinds = ["both", "both", "telemetry", "telemetry", "plain", "plain"];
runs = cell(1, numel(kinds));
models = strings(1, numel(kinds));
try
    for k = 1:numel(kinds)
        j = job;
        j.id = "OPTIONAL-ENTRIES-" + k;
        if kinds(k) ~= "plain"
            j.dut.telemetry_entry = TELEMETRY;
        end
        if kinds(k) == "both"
            j.dut.reset_entry = RESET;
        end
        job_file = fullfile(tmp, "job" + k + ".json");
        write_text(job_file, jsonencode(j, "PrettyPrint", true));
        out = fullfile(tmp, "run" + k);
        r = bms_engine.run_job(job_file, out);
        assert(r.engine_status == "ok", "B%d: run_job failed: %s", k, r.error);
        models(k) = string(r.model);
        runs{k} = struct("r", r, "out", out, "signals", fileread(fullfile(out, "signals.csv")), ...
            "plant", fileread(fullfile(out, "plant.csv")));
        mdl = char(r.model);
        tele_block = [mdl '/DUT telemetry'];
        has_block = getSimulinkBlockHandle(tele_block) ~= -1;
        init_code = string(get_param(mdl, "SimCustomInitializer"));
        header_code = string(get_param(mdl, "SimCustomHeaderCode"));
        if kinds(k) == "plain"
            assert(~has_block, "B%d: a DUT without the telemetry entry has no telemetry block", k);
            assert(strlength(init_code) == 0, "B%d: a DUT without the reset entry has no initialize code", k);
            assert(header_code == "#include ""bms_dut_v2.h""", "B%d: the header code changed: %s", k, header_code);
            assert(strlength(string(get_param(mdl, "SimCustomSourceCode"))) == 0, "B%d: unexpected source code", k);
            assert(~isfile(fullfile(out, "telemetry.csv")), "B%d: telemetry.csv without a telemetry entry", k);
            assert(~isfield(r.dut, "reset_entry") && ~isfield(r.dut, "telemetry_entry"), "B%d: optional keys in result.dut", k);
            assert(~isfield(r.artifacts, "telemetry_csv"), "B%d: telemetry_csv in the artifacts", k);
        else
            assert(has_block, "B%d: no telemetry block", k);
            ph = get_param(tele_block, "PortHandles");
            src = get_param(get_param(ph.Inport(1), "Line"), "SrcPortHandle");
            assert(string(get_param(src, "Parent")) == string(mdl) + "/DUT" && get_param(src, "PortNumber") == 1, ...
                "B%d: the telemetry block must be fed by the status output of the DUT block", k);
            assert(string(r.dut.telemetry_entry) == TELEMETRY && string(r.artifacts.telemetry_csv) == "telemetry.csv", ...
                "B%d: result.json does not name the telemetry", k);
            if kinds(k) == "both"
                assert(init_code == RESET + "();", "B%d: the initialize code is '%s'", k, init_code);
                assert(string(r.dut.reset_entry) == RESET, "B%d: result.dut names no reset entry", k);
            else
                assert(strlength(init_code) == 0, "B%d: initialize code without a reset entry", k);
                assert(~isfield(r.dut, "reset_entry"), "B%d: result.dut names a reset entry", k);
            end
            runs{k}.telemetry_text = fileread(fullfile(out, "telemetry.csv"));
            runs{k}.telemetry = readtable(fullfile(out, "telemetry.csv"), "VariableNamingRule", "preserve");
            T = runs{k}.telemetry;
            assert(isequal(string(T.Properties.VariableNames), columns), "B%d: telemetry.csv columns", k);
            assert(height(T) == r.ticks, "B%d: telemetry.csv has %d rows, signals.csv %d", k, height(T), r.ticks);
            S = readtable(fullfile(out, "signals.csv"));
            assert(max(abs(T.t - S.t)) < 1e-12, "B%d: the tick times of telemetry.csv differ", k);
            assert(all(T.fw_supply_hold == 1), "B%d: the host holds its supply", k);
            assert(max(abs(T.fw_max_group_voltage_v - S.max_group_voltage_v)) <= 0.5e-3 + 1e-6, ...
                "B%d: the voltage the host read is off by more than half a millivolt", k);
            assert(max(abs(T.fw_temperature_c - S.temperature_c)) <= 0.05 + 1e-4, "B%d: temperature off by more than 0.05 K", k);
        end
        fprintf("B%d (%s): %s, harness %s (%s), %d ticks\n", k, kinds(k), r.engine_status, r.model, r.harness.status, r.ticks);
        if mod(k, 2) == 0 && bdIsLoaded(mdl)
            close_system(mdl, 0);   % both runs of this harness are done: one harness in memory at a time
        end
    end

    n = runs{1}.r.ticks;
    assert(n == 31, "B: expected 31 ticks, got %d", n);
    % with the reset entry every run starts at power-on
    assert(isequal(runs{1}.telemetry.fw_spare, (1:n)'), "B1: the poll counter must run 1..N");
    assert(isequal(runs{2}.telemetry.fw_spare, (1:n)'), "B2: the reset entry was not called: the poll counter must run 1..N again");
    assert(strcmp(runs{1}.telemetry_text, runs{2}.telemetry_text), "B2: telemetry.csv differs from the first run");
    % without it the platform resets nothing: where a run starts is left to Simulink, and only recorded here
    for k = 3:4
        c = runs{k}.telemetry.fw_spare;
        assert(isequal(c, c(1) - 1 + (1:n)'), "B%d: the poll counter must count every tick", k);
    end
    without_reset = runs{4}.telemetry.fw_spare(1);
    if without_reset == 1
        fprintf("B4: without the reset call the second run of the session started at power-on too (Simulink put the static variables back)\n");
    else
        fprintf("B4: without the reset call the second run of the session went on from the first (poll counter starts at %d)\n", without_reset);
    end
    % nothing the platform judges depends on the optional entries
    for k = 2:numel(kinds)
        assert(strcmp(runs{k}.signals, runs{1}.signals), "B%d: signals.csv differs from run 1", k);
        assert(strcmp(runs{k}.plant, runs{1}.plant), "B%d: plant.csv differs from run 1", k);
    end
    assert(numel(unique(models)) == 3 && models(1) == models(2) && models(3) == models(4) && models(5) == models(6), ...
        "B: one harness model per set of optional entries");
catch err
    cleanup(models, tmp);
    rethrow(err);
end
cleanup(models, tmp);

summary = struct("created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")), ...
    "matlab", string(version), "part_a", "passed", "part_b", "passed", "ticks", n, ...
    "harness_both", models(1), "harness_telemetry", models(3), "harness_plain", models(5), ...
    "poll_counter_second_run_with_reset", runs{2}.telemetry.fw_spare(1), ...
    "poll_counter_second_run_without_reset", runs{4}.telemetry.fw_spare(1), "elapsed_s", round(toc(t_all), 1));
out_dir = fullfile(repo, "runs", "dut_optional_entries");
if ~isfolder(out_dir)
    mkdir(out_dir);
end
write_text(fullfile(out_dir, "summary.json"), jsonencode(summary, "PrettyPrint", true));
fprintf("PASS: optional DUT entries in the closed loop (%.1f s) -> %s\n", toc(t_all), fullfile(out_dir, "summary.json"));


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
