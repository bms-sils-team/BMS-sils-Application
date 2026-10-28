% Smoke test of the Tier B path: build the 3S4P harness around the native v2 DUT, run a
% charge job that drives the top group above the COV threshold, export signals.csv and
% report the observed trip tick. No judging here (the Python oracle does that).
%
%   matlab -batch "cd('C:\Work\BMS_SILS\bms_sils'); addpath('engine'); run('engine/tests/smoke_tier_b.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
job = fullfile(repo, "engine", "tests", "jobs", "smoke_cov_3s4p.json");
out_dir = fullfile(repo, "runs", "tier_b_smoke");
fprintf("MATLAB %s\n", version);
res = bms_engine.run_job(job, out_dir);
assert(res.engine_status == "ok", "run_job failed: %s", res.error);

T = readtable(fullfile(out_dir, "signals.csv"));
fprintf("ticks=%d  vmax[1]=%.4f  vmax[end]=%.4f  vmin[1]=%.4f  i[1]=%.3f  temp[1]=%.1f\n", ...
    height(T), T.max_group_voltage_v(1), T.max_group_voltage_v(end), T.min_group_voltage_v(1), ...
    T.pack_current_a(1), T.temperature_c(1));
k = find(T.trip_cov == 1, 1, "first");
if isempty(k)
    fprintf("COV never tripped (vmax max %.4f)\n", max(T.max_group_voltage_v));
else
    fprintf("COV trip at tick %d (t=%.1f s), charge_enable then %d, i_pack after cutoff %.4f A\n", ...
        k - 1, T.t(k), T.charge_enable(k), T.pack_current_a(min(k + 2, height(T))));
end
assert(all(T.status == 0), "DUT reported invalid input on some tick");
fprintf("status ok on all %d ticks; files: %s\n", height(T), out_dir);
