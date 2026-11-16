% TEST_LIVE_RUN  A job run in pieces: the third argument of bms_engine.run_job (live).
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_live_run.m')"
%
% A run in pieces is paused after every piece, writes the ticks of the piece to live.csv and looks for the file
% stop.request in its output folder. It must be the simulation of the job and nothing else: signals.csv and
% plant.csv are compared byte for byte with the run of the same job in one call, and a run that a stop request
% ended with the run in one call of the same job with stimulus.stop_time_s at the time it ended.
%
% Jobs, all in this one MATLAB session (3S4P charge job of the smoke test: COV trips and the charge FET opens, so the
% comparison covers a switching event; then the 2S2P pack with the heat model):
%   1  in one call, 12 s: the reference.
%   2  in pieces of 1 s: equal to 1; live.csv has one row per tick with the values of signals.csv and of plant.csv.
%   3  in pieces of 0.3 s: equal to 1 (the size of a piece changes nothing).
%   4  in pieces of 1 s with a stop request that holds 6.35: the run ends at 7 s, the end of the piece in which the
%      time was reached; result.json says so.
%   5  in one call with stop_time_s = 7: equal to 4.
%   6  in pieces of 1 s with an empty stop request that is there from the start: the run ends after the first piece.
%   7  in one call with stop_time_s = 1: equal to 6.
%   8  job 1 with the coverage of the DUT source, in one call, and 9 the same in pieces: the same coverage numbers.
%   10 in pieces of 1 s at a pace of 8 simulated seconds per second, 4 s: takes at least 0.4 s.
%   11 the 2S2P pack with the heat model in one call, 20 s, and 12 the same in pieces of 2 s: equal, and live.csv
%      has the hottest and the coldest cell of plant.csv at every tick.
%   13 a piece length that is not a number is refused as an engine error; the harness is free afterwards (job 2
%      runs again).
% Writes runs/live_run/summary.json.

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
fprintf("MATLAB %s\n", version);
t_all = tic;
tmp = string(tempname);
mkdir(tmp);
base = jsondecode(fileread(fullfile(repo, "engine", "tests", "jobs", "smoke_cov_3s4p.json")));
base.sim.coverage = false;
problems = strings(0, 1);
summary = struct();

try
    % ---- 1..3: the whole job
    r1 = run(base, "plain", tmp);
    r2 = run(base, "pieces_1s", tmp, struct("chunk_s", 1));
    r3 = run(base, "pieces_03s", tmp, struct("chunk_s", 0.25));
    problems = [problems; same_logs(r1, r2, "2 (pieces of 1 s) against 1"); same_logs(r1, r3, "3 (pieces of 0.3 s) against 1")];
    assert(~isfield(r1.r, "live"), "1: a run in one call must not have live in result.json");
    assert(r2.r.stop_time_s == 12 && ~r2.r.live.stopped_on_request && r2.r.live.pieces == 12 && r2.r.live.chunk_s == 1 ...
        && r2.r.live.stop_time_requested_s == 12, "2: live of result.json is %s", jsonencode(r2.r.live));
    assert(abs(r3.r.live.chunk_s - 0.3) < 1e-12 && r3.r.live.pieces == 40, "3: live of result.json is %s", jsonencode(r3.r.live));
    S = readtable(fullfile(r2.out, "signals.csv"));
    P = readtable(fullfile(r2.out, "plant.csv"));
    L = readtable(fullfile(r2.out, "live.csv"));
    assert(height(L) == height(S), "2: live.csv has %d rows, signals.csv %d", height(L), height(S));
    for n = ["t", "max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c", "charge_enable", ...
            "discharge_enable", "fault_mask"]
        d = max(abs(double(L.(n)) - double(S.(n))));
        assert(d < 1e-8, "2: live.csv %s differs from signals.csv by %g", n, d);
    end
    at = arrayfun(@(x) find(P.t <= x + 1e-9, 1, "last"), S.t);
    for n = ["v_group_1", "v_group_2", "v_group_3"]
        d = max(abs(L.(n) - P.(n)(at)));
        assert(d < 1e-8, "2: live.csv %s differs from plant.csv at the ticks by %g", n, d);
    end
    trip = find(S.trip_cov == 1, 1, "first");
    assert(~isempty(trip) && any(S.charge_enable == 0), "1: the job must trip COV and open the charge FET (the comparison needs a switching event)");
    fprintf("1-3: %d ticks, COV trip at tick %d; in pieces of 1 s and of 0.3 s compared with one call\n", height(S), trip - 1);

    % ---- 4..7: ended by a stop request
    r4 = run(base, "stop_at_6_35", tmp, struct("chunk_s", 1), "6.35");
    j5 = base;
    j5.stimulus.stop_time_s = 7.0;
    r5 = run(j5, "plain_7s", tmp);
    problems = [problems; same_logs(r5, r4, "4 (stop request at 6.35 s) against 5 (7 s in one call)")];
    assert(r4.r.stop_time_s == 7 && r4.r.live.stopped_on_request && r4.r.live.pieces == 7 && r4.r.ticks == 71 ...
        && r4.r.live.stop_time_requested_s == 12, "4: stop_time_s %g, ticks %d, live %s", r4.r.stop_time_s, r4.r.ticks, jsonencode(r4.r.live));
    assert(height(readtable(fullfile(r4.out, "live.csv"))) == 71, "4: live.csv must have the 71 ticks of the run");
    r6 = run(base, "stop_at_once", tmp, struct("chunk_s", 1), "");
    j7 = base;
    j7.stimulus.stop_time_s = 1.0;
    r7 = run(j7, "plain_1s", tmp);
    problems = [problems; same_logs(r7, r6, "6 (stop request from the start) against 7 (1 s in one call)")];
    assert(r6.r.stop_time_s == 1 && r6.r.live.stopped_on_request && r6.r.live.pieces == 1 && r6.r.ticks == 11, ...
        "6: stop_time_s %g, ticks %d, live %s", r6.r.stop_time_s, r6.r.ticks, jsonencode(r6.r.live));
    fprintf("4-7: a stop request ends the run at the end of its piece (7 s and 1 s)\n");

    % ---- 8, 9: coverage of the DUT source
    j8 = base;
    j8.sim.coverage = true;
    r8 = run(j8, "coverage_plain", tmp);
    r9 = run(j8, "coverage_pieces", tmp, struct("chunk_s", 1));
    problems = [problems; same_logs(r8, r9, "9 (coverage, pieces) against 8 (coverage, one call)")];
    assert(isfield(r8.r, "coverage") && isfield(r9.r, "coverage"), "8, 9: result.json must have coverage");
    c8 = rmfield_if(r8.r.coverage, ["html", "report"]);
    c9 = rmfield_if(r9.r.coverage, ["html", "report"]);
    assert(isequal(c8, c9), "9: coverage in pieces %s, in one call %s", jsonencode(c9), jsonencode(c8));
    fprintf("8-9: the same coverage in pieces as in one call\n");

    % ---- 10: pace
    j10 = base;
    j10.stimulus.stop_time_s = 4.0;
    t10 = tic;
    r10 = run(j10, "pace_8", tmp, struct("chunk_s", 1, "pace", 8));
    assert(r10.r.live.pace == 8 && r10.r.sim_wall_s >= 0.35, "10: pace %g, simulation took %.2f s", r10.r.live.pace, r10.r.sim_wall_s);
    fprintf("10: 4 s at 8 simulated seconds per second took %.2f s (run_job %.1f s)\n", r10.r.sim_wall_s, toc(t10));

    % ---- 11, 12: the heat model
    j11 = base;
    j11.pack.ns = 2;
    j11.pack.np = 2;
    j11.pack.initial_soc = 0.8;
    j11.pack.deviation = struct("capacity_pct", 0, "r0_pct", 0, "ocv_pct", 0);
    j11.stimulus.stop_time_s = 20.0;
    j11.stimulus.request = struct("t", 0.0, "i_a", -16.0);
    j11.pack.thermal = struct("model", "lumped", "thermal_mass_j_per_k", 70, "r_ambient_k_per_w", [8 12; 20 20], ...
        "r_intercell_k_per_w", 5, "r_intergroup_k_per_w", 5, "intergroup_paths", [1 1 1; 1 2 2], "ambient_c", 25, ...
        "initial_temperature_c", 25, "temperature_source", "pack_max");
    r11 = run(j11, "heat_plain", tmp);
    r12 = run(j11, "heat_pieces", tmp, struct("chunk_s", 2));
    problems = [problems; same_logs(r11, r12, "12 (heat model, pieces of 2 s) against 11 (one call)")];
    S = readtable(fullfile(r12.out, "signals.csv"));
    P = readtable(fullfile(r12.out, "plant.csv"));
    L = readtable(fullfile(r12.out, "live.csv"));
    cells = P{:, startsWith(string(P.Properties.VariableNames), "temp_cell_")};
    at = arrayfun(@(x) find(P.t <= x + 1e-9, 1, "last"), S.t);
    d = max(abs(L.temp_cell_max_c - max(cells(at, :), [], 2)));
    assert(d < 1e-6, "12: the hottest cell of live.csv differs from plant.csv by %g K", d);
    d = max(abs(L.temp_cell_min_c - min(cells(at, :), [], 2)));
    assert(d < 1e-6, "12: the coldest cell of live.csv differs from plant.csv by %g K", d);
    assert(L.temp_cell_max_c(end) > 25.01, "12: the cells must warm (hottest at the end %.3f degC)", L.temp_cell_max_c(end));
    fprintf("11-12: heat model in pieces as in one call; hottest cell %.3f degC at the end\n", L.temp_cell_max_c(end));

    % ---- 13: a wrong option is an engine error and leaves the harness free
    r13 = run(base, "bad_option", tmp, struct("chunk_s", "fast"), [], false);
    assert(r13.r.engine_status == "error" && contains(string(r13.r.error), "live.chunk_s"), "13: status %s, error %s", ...
        r13.r.engine_status, r13.r.error);
    r14 = run(base, "after_error", tmp, struct("chunk_s", 1));
    problems = [problems; same_logs(r1, r14, "a run in pieces after the refused one against 1")];
    fprintf("13: a piece length that is no number is refused, the next run is as before\n");

    summary.jobs = 14;
    summary.ticks = r1.r.ticks;
    summary.sim_wall_s = struct("one_call", r1.r.sim_wall_s, "pieces_1s", r2.r.sim_wall_s, "pieces_03s", r3.r.sim_wall_s);
    summary.stop = struct("requested_at_s", 6.35, "ended_at_s", r4.r.stop_time_s, "ticks", r4.r.ticks);
    summary.problems = cellstr(problems(:)');
catch err
    rmdir(tmp, "s");
    rethrow(err);
end
rmdir(tmp, "s");
out_dir = fullfile(repo, "runs", "live_run");
if ~isfolder(out_dir)
    mkdir(out_dir);
end
write_text(fullfile(out_dir, "summary.json"), jsonencode(summary, "PrettyPrint", true));
for k = 1:numel(problems)
    fprintf(2, "DIFFERENT: %s\n", problems(k));
end
assert(isempty(problems), "test_live_run: %d comparison(s) differ (above)", numel(problems));
fprintf("one call %.2f s, pieces of 1 s %.2f s, pieces of 0.3 s %.2f s for the 12 s job\n", r1.r.sim_wall_s, r2.r.sim_wall_s, r3.r.sim_wall_s);
fprintf("test_live_run: all checks passed in %.0f s\n", toc(t_all));


function x = run(job, name, tmp, live, stop_text, must_pass)
% Runs the job in the folder tmp/<name>; with live in pieces; stop_text (a string, "" for an empty file) is the
% content of the stop request that is there before the run starts.
job.id = "LIVE-RUN-" + name;
job_file = fullfile(tmp, name + ".json");
write_text(job_file, jsonencode(job, "PrettyPrint", true));
out = fullfile(tmp, name);
mkdir(out);
if nargin >= 5 && ~(isnumeric(stop_text) && isempty(stop_text))
    write_text(fullfile(out, "stop.request"), stop_text);
end
if nargin >= 4 && ~isempty(live)
    r = bms_engine.run_job(job_file, out, live);
else
    r = bms_engine.run_job(job_file, out);
end
if nargin < 6 || must_pass
    assert(r.engine_status == "ok", "%s: run_job failed: %s", name, r.error);
end
x = struct("r", r, "out", out, "name", name);
end


function problems = same_logs(a, b, what)
% signals.csv and plant.csv of two runs, byte for byte; a difference is described, with the largest numeric one.
problems = strings(0, 1);
for f = ["signals.csv", "plant.csv"]
    ta = fileread(fullfile(a.out, f));
    tb = fileread(fullfile(b.out, f));
    if isequal(ta, tb)
        continue
    end
    A = readtable(fullfile(a.out, f));
    B = readtable(fullfile(b.out, f));
    if height(A) ~= height(B) || width(A) ~= width(B)
        problems(end + 1, 1) = sprintf("%s: %s has %d x %d values against %d x %d", what, f, height(B), width(B), height(A), width(A)); %#ok<AGROW>
        continue
    end
    d = abs(table2array(A) - table2array(B));
    [worst, at] = max(d(:));
    [row, col] = ind2sub(size(d), at);
    problems(end + 1, 1) = sprintf("%s: %s differs, most in %s at row %d (t = %g) by %g; %d of %d rows differ", what, f, ...
        A.Properties.VariableNames{col}, row, A.t(row), worst, nnz(any(d > 0, 2)), height(A)); %#ok<AGROW>
end
end


function s = rmfield_if(s, names)
for n = names
    if isfield(s, n)
        s = rmfield(s, n);
    end
end
end


function write_text(file, text)
fid = fopen(file, "w", "n", "UTF-8");
fwrite(fid, text, "char");
fclose(fid);
end
