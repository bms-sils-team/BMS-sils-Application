% TEST_HARNESS_CACHE_LOCK  A job's harness is never evicted while the job runs (review of 2026-11-08).
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_harness_cache_lock.m')"
%
% The cache bound of bms_engine.build_harness used to protect a harness only while it was the one
% in use by the calling session, loaded in that session, or used in the last 15 minutes, so a
% job of another MATLAB session that ran longer than 15 minutes could lose its harness file (and
% the .slxc behind its coverage HTML) while it ran. Now a job holds a lock file
% <model>.inuse-<pid>-<ms> next to the harness (build_harness Lock = true, deleted by run_job
% when it ends), and the bound never removes a model with a lock file younger than 6 hours.
%
% Part A, a temporary cache folder (1S1P, build_harness directly): stand-in entries with a fresh
%   lock (kept although old and over the bound), with a lock older than 6 hours (removed, and
%   the stale lock deleted) and without a lock (removed); the harness built with Lock = true
%   returns its lock file, and once that and the fresh lock are gone the bound removes the
%   formerly locked entry.
% Part B, the shared cache engine/harness (3S4P, the shipped example's demo harness, cached):
%   a short run_job records the lock file it held in result.json harness.lock_file; after the
%   job the lock file is gone and the sidecar time is the end of the job (its last use).
% Writes runs/harness_cache_lock/summary.json.

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
fprintf("MATLAB %s\n", version);
t_all = tic;
tmp = string(tempname);
mkdir(tmp);
built_model = "";
try
    ex_abs = struct("entry", "bms_dut_step_v2", ...
        "sources", fullfile(repo, "dut", "examples", "protection_v2", "bms_protection_v2.c"), ...
        "include_dirs", fullfile(repo, "dut", "interface"));

    % ---- Part A: the bound honours lock files (temporary cache, 1S1P)
    cdir = fullfile(tmp, "cache");
    mkdir(cdir);
    fake = @(n) "bms_harness_1s1p_" + n;
    fake_entry(cdir, fake("0000a001"), 3);              % old, but a job of another session holds it
    write_text(fullfile(cdir, fake("0000a001") + ".inuse-999999-1"), "{}");
    fake_entry(cdir, fake("0000a002"), 2);              % old, its lock was left by a job that ended long ago
    stale_lock = fullfile(cdir, fake("0000a002") + ".inuse-999998-1");
    write_text(stale_lock, "{}");
    set_age(stale_lock, 7 / 24);
    fake_entry(cdir, fake("0000a003"), 1);              % old, no lock
    h1 = bms_engine.build_harness(1, 1, ex_abs, Directory = cdir, CacheLimit = 1, Lock = true);
    built_model = h1.model;
    assert(h1.built, "A1: the example harness was not built");
    assert(strlength(h1.lock_file) > 0 && isfile(h1.lock_file), "A1: no lock file returned");
    [~, lock_name, lock_ext] = fileparts(h1.lock_file);
    assert(startsWith(string(lock_name) + string(lock_ext), h1.model + ".inuse-" + string(feature("getpid")) + "-"), ...
        "A1: the lock file is named %s", lock_name + lock_ext);
    assert(isequal(sort(string(h1.cache.evicted)), sort(fake(["0000a002", "0000a003"]))), ...
        "A1: evicted %s", strjoin(string(h1.cache.evicted), ", "));
    assert(isfile(fullfile(cdir, fake("0000a001") + ".slx")) && isfile(fullfile(cdir, fake("0000a001") + ".json")), ...
        "A1: the locked entry was removed");
    assert(~isfile(stale_lock), "A1: the lock older than 6 hours was not deleted");
    fprintf("A1: locked entry kept, unlocked and stale-locked entries removed: %s\n", strjoin(string(h1.cache.evicted), ", "));
    % the job ends: its lock goes; the other session's lock goes too, so the bound may now remove that entry
    delete(h1.lock_file);
    delete(fullfile(cdir, fake("0000a001") + ".inuse-999999-1"));
    h2 = bms_engine.build_harness(1, 1, ex_abs, Directory = cdir, CacheLimit = 1);
    assert(h2.status == "cached" && strlength(h2.lock_file) == 0, "A2: expected the cached harness without a lock");
    assert(isequal(string(h2.cache.evicted), fake("0000a001")), "A2: evicted %s", strjoin(string(h2.cache.evicted), ", "));
    close_system(char(h2.model), 0);
    fprintf("A2: without its lock the old entry is removed by the bound\n");

    % ---- Part B: run_job holds the lock while it runs and releases it at the end (shared cache, cached demo harness)
    job = jsondecode(fileread(fullfile(repo, "engine", "tests", "jobs", "smoke_cov_3s4p.json")));
    job.sim.coverage = false;
    job.stimulus.stop_time_s = 2.0;
    job.id = "LOCK-CHECK";
    job_file = fullfile(tmp, "job.json");
    write_text(job_file, jsonencode(job, "PrettyPrint", true));
    t_start = datetime("now");
    r = bms_engine.run_job(job_file, fullfile(tmp, "run"));
    assert(r.engine_status == "ok", "B: run_job failed: %s", r.error);
    lock = string(r.harness.lock_file);
    assert(strlength(lock) > 0, "B: result.json names no lock file");
    assert(~isfile(lock), "B: the lock file %s is still there after the job", lock);
    left = dir(fullfile(r.harness.cache_dir, r.harness.model + ".inuse-*"));
    assert(isempty(left), "B: lock files left next to %s", r.harness.model);
    S = dir(r.harness.sidecar);
    assert(isscalar(S) && datetime(S.datenum, "ConvertFrom", "datenum") >= t_start - seconds(2), ...
        "B: the sidecar time is not the end of the job");
    fprintf("B: run_job held %s and released it (harness %s, %s)\n", lock, r.harness.model, r.harness.status);
catch err
    cleanup(built_model, tmp);
    rethrow(err);
end
cleanup(built_model, tmp);

summary = struct("created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")), ...
    "matlab", string(version), "part_a", "passed", "part_b", "passed", "part_b_harness", r.harness.model, ...
    "part_b_lock_file", lock, "elapsed_s", round(toc(t_all), 1));
out_dir = fullfile(repo, "runs", "harness_cache_lock");
if ~isfolder(out_dir)
    mkdir(out_dir);
end
write_text(fullfile(out_dir, "summary.json"), jsonencode(summary, "PrettyPrint", true));
fprintf("PASS: harness cache lock files (%.1f s) -> %s\n", toc(t_all), fullfile(out_dir, "summary.json"));


function fake_entry(dirc, name, days_ago)
% A stand-in cache entry with its sidecar: never loaded, only listed, aged and removed by the bound.
write_text(fullfile(dirc, name + ".slx"), "not a model: test stand-in");
set_age(fullfile(dirc, name + ".slx"), days_ago);
write_text(fullfile(dirc, name + ".json"), "{""model"": """ + name + """}");
set_age(fullfile(dirc, name + ".json"), days_ago);
end


function set_age(f, days_ago)
ok = java.io.File(char(f)).setLastModified(java.lang.System.currentTimeMillis() - round(days_ago * 86400e3));
assert(ok, "cannot set the time of %s", f);
end


function write_text(f, txt)
fid = fopen(f, "w", "n", "UTF-8");
assert(fid > 0, "cannot write %s", f);
fwrite(fid, char(txt), "char");
fclose(fid);
end


function cleanup(model, tmp)
if strlength(model) > 0 && bdIsLoaded(char(model))
    close_system(char(model), 0);
end
if isfolder(tmp)
    try
        rmdir(tmp, "s");
    catch
    end
end
end
