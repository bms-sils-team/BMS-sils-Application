% Real-data identification of the LG M50T on the Imperial dataset (Zenodo 7235858): runs the
% S0..S4 study on Expt 5 cell D (RPT0) with the three hold-outs H1..H3, the leakage guard and
% the plant copies, then the 17-cell BoL spread study, and checks the contract of the plan:
%   - 5 stages S0..S4 ran, every stage scored on 3 hold-outs
%   - S1 RMSE on H1 (primary, GITT 5-pulse) < S0 RMSE on H1
%   - S3 RMSE on H1 < S2 RMSE on H1 (the RC pair must help on the pulse hold-out)
%   - provenance.json: no (file, time range) overlap between fitting and hold-out data
%   - engine/plant/m50t_s3.json and m50t_s4.json load through bms_engine.m50t_cell_params
%   - spread study covers 17 cells (8 in 0-100, 9 in 0-30)
% Needs the dataset under bms_engine.data.data_root()/zenodo_7235858. Takes a few minutes.
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_m50t_real.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
assert(isfolder(fullfile(bms_engine.data.data_root(), "zenodo_7235858")), "dataset folder not found under %s", bms_engine.data.data_root());

% ---- identification study on cell D
out = bms_engine.ident.run_m50t_study();
study = out.study;
disp(struct2table(rmfield(study.stages, "holdouts")));
for k = 1:numel(study.stages)
    fprintf("%s: %s\n", study.stages(k).stage, study.stages(k).data_used);
    disp(struct2table(study.stages(k).holdouts));
end
fprintf("C/10 capacity RPT0 %.4f Ah, RPT1 %.4f Ah (%.2f %%); S3 at 50 %% SOC: R0 %.2f mOhm, R1 %.2f mOhm, tau1 %.1f s; first passing stage (H1): '%s'\n", ...
    out.capacity_c10_ah, out.capacity_rpt1_ah, out.checks.capacity_fade_rpt1_pct, out.rc50.r0_mohm, out.rc50.r1_mohm, out.rc50.tau1_s, study.first_stage_passing);

stages = string({study.stages.stage});
assert(numel(study.stages) == 5 && all(stages == ["S0", "S1", "S2", "S3", "S4"]), "expected stages S0..S4, got %s", strjoin(stages, ","));
assert(numel(study.holdouts) == 3 && startsWith(study.holdouts(1).label, "GITT 5-pulse"), "three hold-outs with the GITT 5-pulse record as primary expected");
for k = 1:5
    assert(numel(study.stages(k).holdouts) == 3, "stage %s scored on %d hold-outs, expected 3", stages(k), numel(study.stages(k).holdouts));
    assert(study.stages(k).holdouts(1).rmse_mv == study.stages(k).rmse_mv, "stage %s: primary metrics must be H1", stages(k));
end
rmse_h1 = [study.stages.rmse_mv];
assert(rmse_h1(2) < rmse_h1(1), "S1 RMSE on H1 (%.2f mV) must be below S0 (%.2f mV)", rmse_h1(2), rmse_h1(1));
assert(rmse_h1(4) < rmse_h1(3), "S3 RMSE on H1 (%.2f mV) must be below S2 (%.2f mV)", rmse_h1(4), rmse_h1(3));
assert(study.stages(5).data_used == "+ 0.3C CC-CV charge (IR-corrected), hysteresis averaged", "S4 data_used text: %s", study.stages(5).data_used);
assert(out.checks.v_before_first_ok, "first GITT25 pulse must start rested at 4.15-4.20 V (got %.4f V)", out.checks.v_before_first_v);
assert(out.checks.n_pulses_gitt25 == 25 && out.checks.n_pulses_gitt5 == 5, "pulse counts %d / %d", out.checks.n_pulses_gitt25, out.checks.n_pulses_gitt5);
assert(all(out.fit_pulses.r1_ohm > 0) && ~out.checks.tau1_at_bound, "RC fit implausible: R1 range %.2f..%.2f mOhm, tau1 %.1f..%.1f s", ...
    out.checks.r1_range_mohm, out.checks.tau1_range_s);

% ---- leakage guard
prov = jsondecode(fileread(fullfile(out.out_dir, "provenance.json")));
assert(prov.overlap_check.passed && isempty(prov.overlap_check.overlaps), "provenance reports overlapping fitting / hold-out data");
assert(prov.overlap_check.pairs_checked >= 1, "the shared GITT5 file must have been checked");
fits = prov.fitting;
hos = prov.holdouts;
for a = 1:numel(fits)
    for b = 1:numel(hos)
        if string(fits(a).sha256) == string(hos(b).sha256)
            fa = fits(a).t_file_range_s;
            hb = hos(b).t_file_range_s;
            assert(max(fa(1), hb(1)) > min(fa(2), hb(2)), "overlap in %s: %s vs %s", fits(a).file, fits(a).role, hos(b).role);
        end
    end
end
for f = ["study.json", "study.csv", "study_holdouts.csv", "study_overlay.png", "study_overlay_2.png", "study_overlay_3.png", "provenance.json", "README.md", "m50t_s3.json", "m50t_s4.json"]
    assert(isfile(fullfile(out.out_dir, f)), "missing output %s", f);
end

% ---- plant copies
for st = ["S3", "S4"]
    cp = bms_engine.m50t_cell_params(st);
    assert(startsWith(cp.source, "file:") && cp.has_rc && isfield(cp, "validity") && isequal(cp.validity.soc(:)', [0.05 1.0]), "plant %s not loadable with validity", st);
    assert(abs(cp.capacity_ah - out.capacity_c10_ah) < 1e-6, "plant %s capacity %.4f differs from the C/10 capacity %.4f", st, cp.capacity_ah, out.capacity_c10_ah);
    % Simscape Battery contract: strictly increasing SOC / temperature breakpoints, N x M tables
    n_s = numel(cp.soc_bp);
    n_t = numel(cp.temp_bp_k);
    assert(n_t >= 2 && all(diff(cp.temp_bp_k) > 0) && all(diff(cp.soc_bp) > 0), "plant %s breakpoints must be strictly increasing", st);
    assert(isequal(size(cp.ocv_v), [n_s, n_t]) && isequal(size(cp.r0_ohm), [n_s, n_t]), "plant %s tables must be numel(soc_bp) x numel(temp_bp_k)", st);
    assert(numel(cp.r1_ohm) == n_s && numel(cp.tau1_s) == n_s && all(cp.r1_ohm > 0) && all(cp.tau1_s > 0) && all(cp.r0_ohm(:) > 0), "plant %s RC tables", st);
    assert(all(diff(cp.ocv_v, 1, 1) > 0, "all"), "plant %s OCV must increase strictly with SOC", st);
    assert(isequal(cp.v_range_v, [0 inf]), "plant %s v_range_v must load as [0 Inf]", st);
end

% ---- spread study (S5) over the 17 BoL cells
spread = bms_engine.ident.run_m50t_spread();
T = struct2table(spread.cells);
disp(T(:, ["soc_range", "cell_id", "ageing_temp_c", "capacity_ah", "imperial_capacity_ah", "capacity_dev_pct", "r0_mohm", "r1_mohm", "tau1_s", "r0_near_imperial_mohm", "imperial_r0_mohm", "r0_dev_pct", "n_pulses"]));
for g = 1:numel(spread.summary)
    s = spread.summary(g);
    fprintf("[%s] n=%d capacity %.4f Ah std %.4f (%.2f %%) range %.4f..%.4f; R0 %.2f mOhm std %.2f (%.2f %%) range %.2f..%.2f; R1 %.2f mOhm (%.1f %%); tau1 %.1f s (%.1f %%)\n", ...
        s.group, s.n, s.capacity_ah.mean, s.capacity_ah.std, s.capacity_ah.pct_dev, s.capacity_ah.min, s.capacity_ah.max, ...
        s.r0_mohm.mean, s.r0_mohm.std, s.r0_mohm.pct_dev, s.r0_mohm.min, s.r0_mohm.max, s.r1_mohm.mean, s.r1_mohm.pct_dev, s.tau1_s.mean, s.tau1_s.pct_dev);
end
assert(spread.n_cells == 17, "expected 17 BoL cells in the spread study, got %d", spread.n_cells);
assert(nnz(string({spread.cells.soc_range}) == "0-100") == 8 && nnz(string({spread.cells.soc_range}) == "0-30") == 9, "expected 8 + 9 cells");
assert(all(~isnan([spread.cells.capacity_ah])) && all(~isnan([spread.cells.r0_mohm])), "every cell needs a capacity and an R0");
assert(all(abs([spread.cells.capacity_dev_pct]) < 0.5), "capacity deviates from Imperial's C/10 capacity by more than 0.5 %% on some cell");
assert(all(abs([spread.cells.r0_dev_pct]) < 10), "R0 near 52 %% SOC deviates from Imperial's 0.1 s resistance by more than 10 %% on some cell");
for f = ["spread.json", "spread.csv", "spread_hist.png"]
    assert(isfile(fullfile(repo, "runs", "ident_m50t_spread", f)), "missing spread output %s", f);
end
fprintf("M50T real-data identification test PASS (%d stages x %d hold-outs, %d cells)\n", numel(study.stages), numel(study.holdouts), spread.n_cells);
