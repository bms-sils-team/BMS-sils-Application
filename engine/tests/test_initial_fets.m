% TEST_INITIAL_FETS  The state of the FETs when a closed-loop run starts (job.pack.initial_fets).
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_initial_fets.m')"
%
% The harness holds each enable of the DUT for one tick before it acts (REQ-ACT-DELAY-01), so the state of the
% FETs in the first tick is given by the run, not commanded by the DUT. Without pack.initial_fets, or with "on",
% the pack is connected: the requested current flows in the first tick, as it always did. With "off" both FETs
% are open in the first tick and no current flows before the DUT has turned a FET on.
%
% Jobs, all in this one MATLAB session (the 3S4P charge job of the smoke test, 8 A, 2 s, the shipped v2 example):
%   1  no key: the reference. The current command is 8 A from the first sample; result.json has no
%      pack_initial_fets.
%   2  pack.initial_fets "off" (with pack.startup_s, which the engine does not read): the current command is 0
%      in the first tick and 8 A from the second tick on (the example enables both FETs in its first step, and
%      an enable acts one tick later); the DUT measures no current in its first tick; its own outputs are the
%      ones of run 1; result.json says pack_initial_fets "off"; the harness is the one of run 1.
%   3  pack.initial_fets "on": signals.csv and plant.csv are byte for byte those of run 1.
%   4  job 1 again, after the run that started with the FETs off: byte for byte run 1. The start state of
%      one run does not stay in the cached harness.
%   5  job 2 again: byte for byte run 2.
%   6  job 2 in pieces of 0.5 s (the third argument of run_job): byte for byte run 2.
%   7  pack.initial_fets "open": refused as an engine error (bms_engine:runJob:initialFets), no simulation.
% Writes runs/initial_fets/summary.json.

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
fprintf("MATLAB %s\n", version);
t_all = tic;
tmp = string(tempname);
mkdir(tmp);
base = jsondecode(fileread(fullfile(repo, "engine", "tests", "jobs", "smoke_cov_3s4p.json")));
base.sim.coverage = false;
base.stimulus.stop_time_s = 2.0;
ts = base.stimulus.ts_s;
i_req = base.stimulus.request.i_a;
off = base;
off.pack.initial_fets = "off";
off.pack.startup_s = 5.0;
on = base;
on.pack.initial_fets = "on";
bad = base;
bad.pack.initial_fets = "open";
models = strings(1, 0);

try
    r1 = run_one(base, "plain", tmp);
    models = string(r1.r.model);                 % closed at the end, also after an error
    r2 = run_one(off, "off", tmp);
    models = unique([models, string(r2.r.model)]);
    r3 = run_one(on, "on", tmp);
    r4 = run_one(base, "plain_again", tmp);
    r5 = run_one(off, "off_again", tmp);
    r6 = run_one(off, "off_pieces", tmp, struct("chunk_s", 0.5));
    models = unique([models, string(r3.r.model), string(r4.r.model), string(r5.r.model), string(r6.r.model)]);
    assert(isscalar(models), "the start state must not change the harness: models %s", strjoin(models, ", "));

    % ---- 1: a pack that is connected from the first tick
    n = r1.r.ticks;
    assert(n == 21, "1: expected 21 ticks, got %d", n);
    assert(~isfield(r1.r, "pack_initial_fets"), "1: result.json of a job without the key must not have pack_initial_fets");
    assert(all(abs(r1.P.i_cmd_a - i_req) < 1e-9), "1: the current command must be %g A from the first sample", i_req);
    assert(all(r1.S.charge_enable == 1) && all(r1.S.discharge_enable == 1), "1: the example keeps both FETs on in this job");
    assert(abs(r1.S.pack_current_a(1) - i_req) < 0.05, "1: the DUT measures the requested current in its first tick (%g A)", ...
        r1.S.pack_current_a(1));

    % ---- 2: a pack that starts with its FETs off
    assert(isfield(r2.r, "pack_initial_fets") && string(r2.r.pack_initial_fets) == "off", "2: result.json must say pack_initial_fets off");
    first = r2.P.t < ts - 1e-9;                  % the first tick: before the enables of the first step act
    later = r2.P.t >= ts + 1e-9;
    assert(any(first) && all(r2.P.i_cmd_a(first) == 0), "2: no current may be commanded in the first tick");
    assert(all(abs(r2.P.i_pack_a(first)) < 1e-3), "2: no current may flow in the first tick (largest %g A)", ...
        max(abs(r2.P.i_pack_a(first))));
    assert(all(abs(r2.P.i_cmd_a(later) - i_req) < 1e-9), "2: the current command must be %g A from the second tick on", i_req);
    assert(abs(r2.S.pack_current_a(1)) < 1e-3, "2: the DUT must measure no current in its first tick (%g A)", r2.S.pack_current_a(1));
    assert(abs(r2.S.pack_current_a(3) - i_req) < 0.05, "2: the DUT measures the requested current once the FETs are on (%g A)", ...
        r2.S.pack_current_a(3));
    for name = ["charge_enable", "discharge_enable", "status", "fault_mask", "trip_cov", "trip_cuv", "trip_occ", "trip_ocd"]
        assert(isequal(r2.S.(name), r1.S.(name)), "2: the output %s of the DUT differs from run 1", name);
    end
    assert(~strcmp(r2.plant, r1.plant), "2: the start state must show in plant.csv");
    assert(string(r2.r.model_sha256) == string(r1.r.model_sha256), "2: the harness file of run 2 is not the one of run 1");

    % ---- 3..6: the same logs for the same job
    same(r3, r1, "3 (initial_fets on) against 1");
    assert(~isfield(r3.r, "pack_initial_fets"), "3: result.json of a job with initial_fets on must not have pack_initial_fets");
    same(r4, r1, "4 (job 1 after a run that started off) against 1");
    same(r5, r2, "5 (job 2 again) against 2");
    same(r6, r2, "6 (job 2 in pieces) against 2");

    % ---- 7: a state that is neither on nor off
    job_file = fullfile(tmp, "job_bad.json");
    write_text(job_file, jsonencode(bad, "PrettyPrint", true));
    rb = bms_engine.run_job(job_file, fullfile(tmp, "run_bad"));
    assert(rb.engine_status == "error" && string(rb.error_identifier) == "bms_engine:runJob:initialFets", ...
        "7: an unknown start state must be an engine error (%s, %s)", rb.engine_status, string(rb.error));
    assert(string(rb.error_class) == "engine_error", "7: the error class must be engine_error, not %s", string(rb.error_class));
    assert(~isfile(fullfile(tmp, "run_bad", "signals.csv")), "7: no simulation may run");
catch err
    cleanup(models, tmp);
    rethrow(err);
end
cleanup(models, tmp);

summary = struct("created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")), ...
    "matlab", string(version), "ticks", n, "harness", models(1), "requested_current_a", i_req, ...
    "first_tick_current_command_on_a", r1.P.i_cmd_a(1), "first_tick_current_command_off_a", r2.P.i_cmd_a(1), ...
    "elapsed_s", round(toc(t_all), 1));
out_dir = fullfile(repo, "runs", "initial_fets");
if ~isfolder(out_dir)
    mkdir(out_dir);
end
write_text(fullfile(out_dir, "summary.json"), jsonencode(summary, "PrettyPrint", true));
fprintf("PASS: the start state of the FETs in the closed loop (%.1f s) -> %s\n", toc(t_all), fullfile(out_dir, "summary.json"));


function run = run_one(job, name, tmp, live)
% One job in a folder of its own; with live, in pieces.
job.id = "INITIAL-FETS-" + name;
job_file = fullfile(tmp, "job_" + name + ".json");
write_text(job_file, jsonencode(job, "PrettyPrint", true));
out = fullfile(tmp, "run_" + name);
if nargin < 4
    r = bms_engine.run_job(job_file, out);
else
    r = bms_engine.run_job(job_file, out, live);
end
assert(r.engine_status == "ok", "%s: run_job failed: %s", name, r.error);
run = struct("r", r, "out", out, "signals", fileread(fullfile(out, "signals.csv")), "plant", fileread(fullfile(out, "plant.csv")), ...
    "S", readtable(fullfile(out, "signals.csv")), "P", readtable(fullfile(out, "plant.csv")));
fprintf("%s: %s, harness %s (%s), %d ticks\n", name, r.engine_status, r.model, r.harness.status, r.ticks);
end


function same(a, b, what)
assert(strcmp(a.signals, b.signals), "%s: signals.csv differs", what);
assert(strcmp(a.plant, b.plant), "%s: plant.csv differs", what);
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
