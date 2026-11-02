% Real-data identification of the LG M50T on the Imperial datasets (Zenodo 7235858 for the
% fitting data and hold-outs H1-H4, Zenodo 10637534 Expt 4 for H5-H12): runs the S0..S4 study
% on Expt 5 cell D (RPT0) with all hold-outs, the leakage guard, the derived validity envelope
% and the plant copies, then the 25-cell BoL spread study, and checks the contract:
%   - 5 stages S0..S4 ran, every stage scored on 12 hold-outs (H1 primary, H3 aged, H8/H9 at
%     another temperature), region metrics bottom/core/top in study.json and study_regions.csv
%   - S1 RMSE on H1 (primary, GITT 5-pulse) < S0 RMSE on H1
%   - S3 RMSE on H1 < S2 RMSE on H1 (the RC pair must help on the pulse hold-out)
%   - capacity error not applicable on H1/H2/H4 (reference = fitting capacity), applicable on
%     H3 and the Expt 4 hold-outs
%   - provenance.json: no (file, time range) overlap between fitting and hold-out data; the
%     GITT25 file (S2/S3 fit and H4) and the GITT5 file (S4 fit and H1) are both checked
%   - engine/plant/m50t_s3.json and m50t_s4.json load through bms_engine.m50t_cell_params and
%     carry the envelope derived by derive_envelope (recomputed here from study.json)
%   - spread study covers 25 cells (8 Expt 5, 9 Expt 1, 8 Expt 4); engine/plant/m50t_spread.json
% Needs the datasets under bms_engine.data.data_root() (zenodo_7235858, zenodo_10637534 with
% the Expt 4 set 1 .mpr converted by tools/convert_mpr.py). Takes a few minutes.
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_m50t_real.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
assert(isfolder(fullfile(bms_engine.data.data_root(), "zenodo_7235858")), "dataset folder not found under %s", bms_engine.data.data_root());
assert(isfolder(fullfile(bms_engine.data.data_root(), "zenodo_10637534")), "Expt 4 dataset folder not found under %s", bms_engine.data.data_root());

% ---- identification study on cell D
out = bms_engine.ident.run_m50t_study();
study = out.study;
disp(struct2table(rmfield(study.stages, "holdouts")));
for k = 1:numel(study.stages)
    fprintf("%s: %s\n", study.stages(k).stage, study.stages(k).data_used);
    disp(struct2table(rmfield(study.stages(k).holdouts, ["regions", "capacity_na_reason"])));
end
fprintf("C/10 capacity RPT0 %.4f Ah, RPT1 %.4f Ah (%.2f %%); S3 at 50 %% SOC: R0 %.2f mOhm, R1 %.2f mOhm, tau1 %.1f s; first passing stage (H1): '%s'\n", ...
    out.capacity_c10_ah, out.capacity_rpt1_ah, out.checks.capacity_fade_rpt1_pct, out.rc50.r0_mohm, out.rc50.r1_mohm, out.rc50.tau1_s, study.first_stage_passing);

stages = string({study.stages.stage});
ids = string({study.holdouts.id});
n_h = numel(study.holdouts);
assert(numel(study.stages) == 5 && all(stages == ["S0", "S1", "S2", "S3", "S4"]), "expected stages S0..S4, got %s", strjoin(stages, ","));
assert(n_h == 12 && isequal(ids, "H" + (1:12)), "expected hold-outs H1..H12, got %s", strjoin(ids, ","));
assert(startsWith(study.holdouts(1).label, "GITT 5-pulse") && study.holdouts(1).primary && nnz([study.holdouts.primary]) == 1, "H1 (GITT 5-pulse) must be the only primary hold-out");
assert(isequal(find([study.holdouts.aged]), 3), "only H3 is aged");
assert(isequal(find([study.holdouts.other_temperature]), [8 9]), "H8 (10 degC) and H9 (40 degC) are other_temperature");
assert(study.holdouts(4).direction == "charge" && study.holdouts(5).direction == "charge" && study.holdouts(10).direction == "charge", "H4/H5/H10 are charges");
assert(all([study.holdouts([6 7 11 12]).direction] == "mixed"), "the WLTP hold-outs mix discharge and regen");
assert(isequal(find([study.holdouts.capacity_ref_is_fit]), [1 2 4]), "capacity reference = fitting capacity exactly for H1, H2, H4");
for k = 1:5
    hk = study.stages(k).holdouts;
    assert(numel(hk) == n_h, "stage %s scored on %d hold-outs, expected %d", stages(k), numel(hk), n_h);
    assert(hk(1).rmse_mv == study.stages(k).rmse_mv, "stage %s: primary metrics must be H1", stages(k));
    assert(all(isnan([hk([1 2 4]).capacity_error_pct])) && ~any([hk([1 2 4]).capacity_applicable]), "stage %s: capacity error must be n/a on H1/H2/H4", stages(k));
    assert(all(~isnan([hk([3 5:12]).capacity_error_pct])) && all([hk([3 5:12]).capacity_applicable]), "stage %s: capacity error must apply on H3, H5-H12", stages(k));
    for j = 1:n_h
        r = hk(j).regions;
        assert(numel(r) == 3 && isequal(string({r.region}), ["bottom", "core", "top"]), "stage %s %s: regions", stages(k), ids(j));
        assert(sum([r.n_samples]) == study.holdouts(j).n_samples, "stage %s %s: region samples must add up", stages(k), ids(j));
        assert(isequaln(r(2).rmse_mv, hk(j).rmse_mv), "stage %s %s: core metrics must equal the window metrics", stages(k), ids(j));
    end
end
rmse_h1 = [study.stages.rmse_mv];
assert(rmse_h1(2) < rmse_h1(1), "S1 RMSE on H1 (%.2f mV) must be below S0 (%.2f mV)", rmse_h1(2), rmse_h1(1));
assert(rmse_h1(4) < rmse_h1(3), "S3 RMSE on H1 (%.2f mV) must be below S2 (%.2f mV)", rmse_h1(4), rmse_h1(3));
assert(study.stages(5).data_used == "+ 0.3C CC-CV charge (IR-corrected), hysteresis averaged", "S4 data_used text: %s", study.stages(5).data_used);
assert(out.checks.v_before_first_ok, "first GITT25 pulse must start rested at 4.15-4.20 V (got %.4f V)", out.checks.v_before_first_v);
assert(out.checks.n_pulses_gitt25 == 25 && out.checks.n_pulses_gitt5 == 5, "pulse counts %d / %d", out.checks.n_pulses_gitt25, out.checks.n_pulses_gitt5);
assert(all(out.fit_pulses.r1_ohm > 0) && ~out.checks.tau1_at_bound, "RC fit implausible: R1 range %.2f..%.2f mOhm, tau1 %.1f..%.1f s", ...
    out.checks.r1_range_mohm, out.checks.tau1_range_s);
assert(all(out.fit_pulses.sat_factor >= 1) && all(out.fit_pulses.soc_rc_bp < out.fit_pulses.soc_bp), "saturation factor >= 1 and relaxation SOC below the onset SOC for discharge pulses");
assert(~out.checks.charge_partial && out.checks.charge_fraction >= 0.98, "the GITT5 charge (%.2f %% of C/10) must count as full", 100 * out.checks.charge_fraction);
for x = ["B", "D", "E", "F"]
    rel = out.capacity_expt4.(x) / out.checks.capacity_expt4_summary_ah.(x) - 1;
    assert(abs(rel) < 1e-4, "Expt 4 cell %s RPT0 C/10 capacity %.5f Ah differs from the Performance Summary %.5f Ah", x, out.capacity_expt4.(x), out.checks.capacity_expt4_summary_ah.(x));
end

% ---- region file
rg = readtable(fullfile(out.out_dir, "study_regions.csv"), "TextType", "string");
assert(height(rg) == 3 * n_h * 5 && all(ismember(["stage", "holdout_id", "region", "rmse_mv", "max_abs_mv", "n_samples", "duration_s", "c_rate_min", "c_rate_max"], rg.Properties.VariableNames)), ...
    "study_regions.csv: one row per stage x hold-out x region with the region metrics");

% ---- leakage guard
prov = jsondecode(fileread(fullfile(out.out_dir, "provenance.json")));
assert(prov.overlap_check.passed && isempty(prov.overlap_check.overlaps), "provenance reports overlapping fitting / hold-out data");
assert(prov.overlap_check.pairs_checked >= 2, "the shared GITT5 (S4 / H1) and GITT25 (S2-S3 / H4) files must both have been checked");
fits = prov.fitting;
hos = prov.holdouts;
assert(numel(hos) == n_h, "provenance must list every hold-out");
n_same = 0;
for a = 1:numel(fits)
    for b = 1:numel(hos)
        if string(fits(a).sha256) == string(hos(b).sha256)
            n_same = n_same + 1;
            fa = fits(a).t_file_range_s;
            hb = hos(b).t_file_range_s;
            assert(max(fa(1), hb(1)) > min(fa(2), hb(2)), "overlap in %s: %s vs %s", fits(a).file, fits(a).role, hos(b).role);
        end
    end
end
assert(n_same == prov.overlap_check.pairs_checked, "pairs_checked must equal the same-file pairs found here");
h4 = hos(contains(string({hos.role}), "holdout:H4"));
g25fit = fits(contains(string({fits.role}), "fit:gitt"));
assert(string(h4.sha256) == string(g25fit.sha256) && h4.t_file_range_s(2) < g25fit.t_file_range_s(1), "H4 must end before the GITT25 fitting range starts");
for f = ["study.json", "study.csv", "study_holdouts.csv", "study_regions.csv", "study_overlay.png", "study_overlay_12.png", ...
        "provenance.json", "README.md", "checks.json", "envelope_s3.json", "envelope_s4.json", "m50t_s3.json", "m50t_s4.json"]
    assert(isfile(fullfile(out.out_dir, f)), "missing output %s", f);
end
readme = fileread(fullfile(out.out_dir, "README.md"));
assert(contains(readme, "Data from: ""Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes""") && ...
    contains(readme, "10.5281/zenodo.10637534"), "README must cite the 7235858 record title and Zenodo 10637534");

% ---- plant copies with the derived envelope
sj = jsondecode(fileread(fullfile(out.out_dir, "study.json")));
for st = ["S3", "S4"]
    cp = bms_engine.m50t_cell_params(st);
    assert(startsWith(cp.source, "file:") && cp.has_rc && isfield(cp, "validity"), "plant %s not loadable with validity", st);
    v = cp.validity;
    for f = ["soc", "current_c_rate", "temperature_c", "basis", "evidence"]
        assert(isfield(v, f), "plant %s validity lacks %s", st, f);
    end
    env = bms_engine.ident.derive_envelope(study, st);
    env_j = bms_engine.ident.derive_envelope(sj, st);
    assert(isequal(v.soc(:)', env.soc) && max(abs(v.current_c_rate(:)' - env.current_c_rate)) < 1e-12 && isequal(v.temperature_c(:)', [25 25]), ...
        "plant %s envelope must equal the derived envelope", st);
    assert(isequal(env_j.soc, env.soc) && max(abs(env_j.current_c_rate - env.current_c_rate)) < 1e-9, "plant %s: envelope from study.json must reproduce", st);
    assert(v.current_c_rate(1) <= 0 && v.current_c_rate(2) >= 0, "plant %s envelope must include 0 C", st);
    if env.empty
        assert(isequal(v.current_c_rate(:)', [0 0]) && contains(v.basis, "no hold-out meets the criteria"), "plant %s empty envelope", st);
    else
        assert(v.soc(1) <= 0.1 && v.soc(2) >= 0.9, "plant %s envelope must include the core (core_included = %d)", st, env.core_included);
        assert(numel(v.evidence) >= 1 && all(ismember(string({v.evidence.holdout}), ids(~[study.holdouts.aged] & ~[study.holdouts.other_temperature]))), ...
            "plant %s evidence must come from non-aged 25 degC hold-outs", st);
        assert(all([v.evidence.rmse_mv] <= 20) && all([v.evidence.max_abs_mv] <= 50) && all([v.evidence.duration_s] >= 60), "plant %s evidence pairs must meet the criteria", st);
    end
    k = find(stages == st);
    assert(abs(cp.capacity_ah - study.stages(k).capacity_ah) < 1e-9, "plant %s capacity %.4f differs from the study %.4f", st, cp.capacity_ah, study.stages(k).capacity_ah);
    % Simscape Battery contract: strictly increasing SOC / temperature breakpoints, N x M tables
    n_s = numel(cp.soc_bp);
    n_t = numel(cp.temp_bp_k);
    assert(n_t >= 2 && all(diff(cp.temp_bp_k) > 0) && all(diff(cp.soc_bp) > 0), "plant %s breakpoints must be strictly increasing", st);
    assert(isequal(size(cp.ocv_v), [n_s, n_t]) && isequal(size(cp.r0_ohm), [n_s, n_t]), "plant %s tables must be numel(soc_bp) x numel(temp_bp_k)", st);
    assert(numel(cp.r1_ohm) == n_s && numel(cp.tau1_s) == n_s && all(cp.r1_ohm > 0) && all(cp.tau1_s > 0) && all(cp.r0_ohm(:) > 0), "plant %s RC tables", st);
    assert(all(diff(cp.ocv_v, 1, 1) > 0, "all"), "plant %s OCV must increase strictly with SOC", st);
    assert(isequal(cp.v_range_v, [0 inf]), "plant %s v_range_v must load as [0 Inf]", st);
end
cp3 = bms_engine.m50t_cell_params("S3");
assert(abs(cp3.capacity_ah - out.capacity_c10_ah) < 1e-6, "plant S3 capacity %.4f differs from the C/10 capacity %.4f", cp3.capacity_ah, out.capacity_c10_ah);

% ---- spread study (S5) over the 25 BoL cells
spread = bms_engine.ident.run_m50t_spread();
T = struct2table(spread.cells);
disp(T(:, ["soc_range", "cell_id", "ageing_temp_c", "capacity_ah", "imperial_capacity_ah", "capacity_dev_pct", "r0_mohm", "r1_mohm", "tau1_s", "r0_near_imperial_mohm", "imperial_r0_mohm", "r0_dev_pct", "n_pulses"]));
for g = 1:numel(spread.summary)
    s = spread.summary(g);
    fprintf("[%s] n=%d capacity %.4f Ah std %.4f (%.2f %%) range %.4f..%.4f; R0 %.2f mOhm std %.2f (%.2f %%) range %.2f..%.2f; R1 %.2f mOhm (%.1f %%); tau1 %.1f s (%.1f %%)\n", ...
        s.group, s.n, s.capacity_ah.mean, s.capacity_ah.std, s.capacity_ah.pct_dev, s.capacity_ah.min, s.capacity_ah.max, ...
        s.r0_mohm.mean, s.r0_mohm.std, s.r0_mohm.pct_dev, s.r0_mohm.min, s.r0_mohm.max, s.r1_mohm.mean, s.r1_mohm.pct_dev, s.tau1_s.mean, s.tau1_s.pct_dev);
end
assert(spread.n_cells == 25, "expected 25 BoL cells in the spread study, got %d", spread.n_cells);
sr_all = string({spread.cells.soc_range});
assert(nnz(sr_all == "0-100") == 8 && nnz(sr_all == "0-30") == 9 && nnz(sr_all == "expt4") == 8, "expected 8 + 9 + 8 cells");
assert(isequal(string({spread.summary.group}), ["Expt 5 (0-100)", "Expt 1 (0-30)", "Expt 4", "all"]), "spread groups Expt 5 / Expt 1 / Expt 4 / all");
assert(all(~isnan([spread.cells.capacity_ah])) && all(~isnan([spread.cells.r0_mohm])), "every cell needs a capacity and an R0");
assert(all(abs([spread.cells.capacity_dev_pct]) < 0.5), "capacity deviates from Imperial's C/10 capacity by more than 0.5 %% on some cell");
assert(all(abs([spread.cells.r0_dev_pct]) < 10), "R0 near 52 %% SOC deviates from Imperial's 0.1 s resistance by more than 10 %% on some cell");
for f = ["spread.json", "spread.csv", "spread_hist.png"]
    assert(isfile(fullfile(repo, "runs", "ident_m50t_spread", f)), "missing spread output %s", f);
end
ps = jsondecode(fileread(fullfile(repo, "engine", "plant", "m50t_spread.json")));
sa = spread.summary(end);
assert(ps.n_cells == 25 && abs(ps.capacity_pct_std - sa.capacity_ah.pct_dev) < 1e-12 && abs(ps.r0_pct_std - sa.r0_mohm.pct_dev) < 1e-12 && ...
    abs(ps.r1_pct_std - sa.r1_mohm.pct_dev) < 1e-12 && abs(ps.tau1_pct_std - sa.tau1_s.pct_dev) < 1e-12 && isfield(ps, "source") && isfield(ps, "created_utc"), ...
    "engine/plant/m50t_spread.json must hold the 25-cell 'all' percent deviations");
fprintf("M50T real-data identification test PASS (%d stages x %d hold-outs, %d cells)\n", numel(study.stages), n_h, spread.n_cells);
