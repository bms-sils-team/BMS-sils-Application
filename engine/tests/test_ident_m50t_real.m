% Real-data identification of the LG M50T, model v2 (2026-11-02): Imperial Zenodo 7235858 for
% the fitting data and hold-outs H1-H4, Zenodo 10637534 Expt 4 for H5-H12, the Oxford Brookes
% laboratory records (Zenodo 23627601) as H13..H27. Runs the S0..S7 study on Expt 5 cell D
% (RPT0) with all hold-outs, the leakage guard, the strict per-bin validity maps (rule 2), the
% shipped-stage decision (rule 3), the rule-4 sensitivity and the plant copies, then the
% 25-cell BoL spread study. EVERYTHING is written to a fresh temporary folder (OutDir,
% PlantDir, PlantFile); the test never writes engine/plant or runs/. It checks:
%   - (a) the SHA-256 of every file in engine/plant (committed) and of the recorded rule-4
%     decision runs/ident_m50t_cellD/oxford_cell_type.json is the same before and after
%   - (b) the plant files generated in the temporary folder (m50t_s1..s7.json,
%     shipped_stage.json, m50t_spread.json) are byte-identical to the committed engine/plant
%     files: the committed plant is reproducible from code + data; no plant file holds a
%     creation time or a machine-dependent path
%   - 8 stages S0..S7, every stage scored on 27 hold-outs (H1 primary, H3 aged, H8/H9 at
%     another temperature, the Oxford cells flagged by the recorded rule-4 decision), region
%     and SOC-bin metrics in study.json, study_regions.csv and study_bins.csv
%   - S1 RMSE on H1 < S0, S3 RMSE on H1 < S2
%   - S6: one-state hysteresis (oneStateModel, instantaneous term 0, rate > 0, Mmax >= 0)
%     fitted on identification records only; hold-out start states h0 (+1 / -1 for H5, H10)
%   - S7 (added 2026-11-30: the structure of S5 by the RC rule tau_pulse and the OCV rule
%     rest): two RC pairs, no hysteresis, the capacity / SOC grid / R0 of S5, an increasing
%     OCV table, tau2 within the pulse on every used pulse, one anchor per used rest and one
%     at SOC 1; its tables EQUAL those of the candidate ("tau_pulse", "rest") that
%     bms_engine.ident.run_rule_candidates builds from the same records here, and those of
%     runs/rule_candidates/m50t_tau_pulse_rest.json when that file of the evaluation of
%     2026-11-30 is present (tolerance 0: one function, rule_params, builds both); its
%     validity map is the map of that candidate; rule 3 ships it when its coverage is the
%     largest
%   - identified_from.shipped_stage: the files of S1..S6 name the rule-3 decision among
%     S1..S6 (so that they kept their bytes when S7 was added), the file of S7 the decision
%     among all stages, with a note that says so; identified_from.first_stage_passing in the
%     same way (S1..S6: the first stage passing H1 among S0..S6; S7: among all stages)
%   - capacity error not applicable on H1/H2/H4 (fitting capacity) and on the Oxford records
%     (no reference), applicable on H3 and H5-H12
%   - provenance.json: no (file, time range) overlap between fitting and hold-out data
%   - the plant files m50t_s1..s7.json load through bms_engine.m50t_cell_params, carry the v2
%     validity map that derive_validity_map reproduces from study.json, the legacy union box,
%     and the full data citations (exact Zenodo record titles, complete creator lists, DOI
%     links, CC BY 4.0) in source; README.md, provenance.json, spread.json and
%     m50t_spread.json carry the same citations
%   - shipped_stage.json {stage, coverage_by_stage, rule, rule4_sensitivity, ...} equals
%     select_shipped_stage recomputed from the maps, and its basis prints the shipped and the
%     next stage's coverage as different numbers
%   - identified_from names the fitting data set, the hold-out data sets and the reference-only
%     data set (Chen 2020, the rule-4 LG M50 reference) in separate fields
%   - rule4_sensitivity (shipped_stage.json and validity_maps.json): the three cases
%     as_decided / no_oxford_counted / all_oxford_counted equal an independent recomputation
%     of rule 2 and rule 3 from study_bins.csv, study_holdouts.csv and study.csv; every list
%     is a JSON array
%   - spread study covers 25 cells; m50t_spread.json has rc_pct_std, tau_pct_std
% Needs the datasets under bms_engine.data.data_root(). Takes several minutes.
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_m50t_real.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
assert(isfolder(fullfile(bms_engine.data.data_root(), "zenodo_7235858")), "dataset folder not found under %s", bms_engine.data.data_root());
assert(isfolder(fullfile(bms_engine.data.data_root(), "zenodo_10637534")), "Expt 4 dataset folder not found under %s", bms_engine.data.data_root());
t_test = tic;

% ---- (a) committed files before the run: every file in engine/plant, the recorded rule-4 decision
plant_committed = fullfile(repo, "engine", "plant");
before = dir_sha256(plant_committed);
rule4_rec = fullfile(repo, "runs", "ident_m50t_cellD", "oxford_cell_type.json");
rule4_sha_before = "";
if isfile(rule4_rec)
    rule4_sha_before = bms_engine.sha256_files(rule4_rec);
end
fprintf("engine/plant before the test: %d files\n", numel(before.name));
for k = 1:numel(before.name)
    fprintf("  %-22s %s\n", before.name(k), before.sha256(k));
end

% ---- fresh temporary folder for every output of this test
tmp = string(tempname);
mkdir(tmp);
out_dir = fullfile(tmp, "ident_m50t_cellD");
plant_dir = fullfile(tmp, "plant");
spread_dir = fullfile(tmp, "ident_m50t_spread");
fprintf("temporary output folder: %s\n", tmp);

% ---- identification study on cell D
out = bms_engine.ident.run_m50t_study(OutDir = out_dir, PlantDir = plant_dir);
study = out.study;
assert(string(out.out_dir) == string(out_dir), "the study must write to the temporary OutDir");
disp(struct2table(rmfield(study.stages, "holdouts")));
fprintf("C/10 capacity RPT0 %.4f Ah, RPT1 %.4f Ah (%.2f %%); S3 at 50 %% SOC: R0 %.2f mOhm, R1 %.2f mOhm, tau1 %.1f s; first passing stage (H1): '%s'; shipped %s\n", ...
    out.capacity_c10_ah, out.capacity_rpt1_ah, out.checks.capacity_fade_rpt1_pct, out.rc50.r0_mohm, out.rc50.r1_mohm, out.rc50.tau1_s, ...
    study.first_stage_passing, out.shipped.stage);

stages = string({study.stages.stage});
ids = string({study.holdouts.id});
n_h = numel(study.holdouts);
n_s = numel(stages);
assert(n_s == 8 && all(stages == "S" + (0:7)), "expected stages S0..S7, got %s", strjoin(stages, ","));
assert(n_h == 27 && isequal(ids, "H" + (1:27)), "expected hold-outs H1..H27, got %s", strjoin(ids, ","));
assert(startsWith(study.holdouts(1).label, "GITT 5-pulse") && study.holdouts(1).primary && nnz([study.holdouts.primary]) == 1, "H1 (GITT 5-pulse) must be the only primary hold-out");
assert(isequal(find([study.holdouts.aged]), 3), "only H3 is aged");
assert(isequal(find([study.holdouts.other_temperature]), [8 9]), "H8 (10 degC) and H9 (40 degC) are other_temperature");
assert(study.holdouts(4).direction == "charge" && study.holdouts(5).direction == "charge" && study.holdouts(10).direction == "charge", "H4/H5/H10 are charges");
assert(all([study.holdouts([6 7 11 12]).direction] == "mixed"), "the WLTP hold-outs mix discharge and regen");
assert(isequal(find([study.holdouts.capacity_ref_is_fit]), [1 2 4]), "capacity reference = fitting capacity exactly for H1, H2, H4");
% hysteresis start states, fixed from the record histories
h0 = [study.holdouts.h0];
assert(isequal(find(h0 == -1), [5 10]) && all(h0([1:4, 6:9, 11:27]) == 1), "h0: -1 for H5 and H10 (charges after a discharge), +1 otherwise");
% rule 4: the Oxford cells flagged as in the recorded decision (written before any model
% evaluation); the temporary OutDir holds a byte copy of it
assert(isfile(rule4_rec), "the recorded rule-4 decision %s must exist after the study", rule4_rec);
assert(bms_engine.sha256_files(fullfile(out_dir, "oxford_cell_type.json")) == bms_engine.sha256_files(rule4_rec), ...
    "OutDir/oxford_cell_type.json must be a byte copy of the recorded rule-4 decision");
dec4 = jsondecode(fileread(rule4_rec));
dc = dec4.cells;
if iscell(dc)
    dc = [dc{:}];
end
ox_unc = string({dc(logical([dc.cell_type_uncertain])).cell_id});
ox_cell = strings(1, n_h);
for j = 13:27
    hj = study.holdouts(j);
    assert(contains(hj.label, "Oxford") && isnan(hj.capacity_ref_ah), "%s must be an Oxford record without a capacity reference", ids(j));
    ox_cell(j) = string(regexp(hj.label, "cell (\d{4})", "tokens", "once"));
    assert(logical(hj.cell_type_uncertain) == ismember(ox_cell(j), ox_unc), "%s (cell %s): cell_type_uncertain flag differs from the rule-4 decision", ids(j), ox_cell(j));
end
assert(isequal(ox_cell(13:27), repelem(["0036", "0047", "0048"], 5)), "H13-H17 must be cell 0036, H18-H22 cell 0047, H23-H27 cell 0048");
for k = 1:n_s
    hk = study.stages(k).holdouts;
    assert(numel(hk) == n_h, "stage %s scored on %d hold-outs, expected %d", stages(k), numel(hk), n_h);
    assert(isequaln(hk(1).rmse_mv, study.stages(k).rmse_mv), "stage %s: primary metrics must be H1", stages(k));
    assert(all(isnan([hk([1 2 4 13:27]).capacity_error_pct])) && ~any([hk([1 2 4 13:27]).capacity_applicable]), "stage %s: capacity error must be n/a on H1/H2/H4 and the Oxford records", stages(k));
    assert(all(~isnan([hk([3 5:12]).capacity_error_pct])) && all([hk([3 5:12]).capacity_applicable]), "stage %s: capacity error must apply on H3, H5-H12", stages(k));
    for j = 1:n_h
        r = hk(j).regions;
        assert(numel(r) == 3 && isequal(string({r.region}), ["bottom", "core", "top"]), "stage %s %s: regions", stages(k), ids(j));
        assert(sum([r.n_samples]) == study.holdouts(j).n_samples, "stage %s %s: region samples must add up", stages(k), ids(j));
        assert(isequaln(r(2).rmse_mv, hk(j).rmse_mv), "stage %s %s: core metrics must equal the window metrics", stages(k), ids(j));
        b = hk(j).bins;
        assert(numel(b) == 10 && sum([b.n_samples]) == study.holdouts(j).n_samples, "stage %s %s: 10 SOC bins covering every sample", stages(k), ids(j));
    end
end
rmse_h1 = [study.stages.rmse_mv];
assert(rmse_h1(2) < rmse_h1(1), "S1 RMSE on H1 (%.2f mV) must be below S0 (%.2f mV)", rmse_h1(2), rmse_h1(1));
assert(rmse_h1(4) < rmse_h1(3), "S3 RMSE on H1 (%.2f mV) must be below S2 (%.2f mV)", rmse_h1(4), rmse_h1(3));
assert(study.stages(5).data_used == "+ 0.3C CC-CV charge (IR-corrected), hysteresis averaged", "S4 data_used text: %s", study.stages(5).data_used);
assert(contains(study.stages(7).data_used, "hysteresis") && contains(study.stages(7).model, "oneStateModel"), "S6 text: %s / %s", study.stages(7).data_used, study.stages(7).model);
% S7 (added 2026-11-30): the stage text names its two rules and the records it uses
assert(contains(study.stages(8).data_used, "the records of S5") && contains(study.stages(8).data_used, "RC rule tau_pulse") && contains(study.stages(8).data_used, "OCV rule rest") && ...
    contains(study.stages(8).data_used, "before the first pulse") && contains(study.stages(8).model, "2 RC pairs") && contains(study.stages(8).model, "tau2 <= the pulse duration") && ...
    ~contains(study.stages(8).model, "hysteresis"), "S7 text: %s / %s", study.stages(8).data_used, study.stages(8).model);
% what S7 was built from (study.s7): tau2 within the pulse and above 3 tau1 on every used
% pulse, one anchor per used rest and one at SOC 1 (the last rest sample before the first pulse)
q7 = study.s7;
u7 = logical(q7.used);
assert(q7.rc_rule == "tau_pulse" && q7.ocv_rule == "rest" && q7.n_used == nnz(u7) && q7.n_used == out.checks.n_pulses_gitt25 - out.checks.n_pulses_rc_excluded, ...
    "S7 must use the pulses that S3 and S5 use (%d used)", q7.n_used);
assert(all(q7.tau_s(2, u7) <= q7.duration_s(u7) * (1 + 1e-12)) && all(q7.tau_s(2, u7) > 3 * q7.tau_s(1, u7) * (1 - 1e-9)) && all(q7.r_ohm(:, u7) >= 0, "all"), ...
    "S7: tau2 must be within the duration of the pulse before the rest and above 3 tau1 on every used pulse (tau2 %.1f..%.1f s, pulses %.1f..%.1f s)", ...
    min(q7.tau_s(2, u7)), max(q7.tau_s(2, u7)), min(q7.duration_s(u7)), max(q7.duration_s(u7)));
assert(q7.n_anchors == q7.n_used + 1 && abs(q7.anchors.soc(end) - 1) < 1e-12 && abs(q7.anchors.v_rest(end) - out.checks.v_before_first_v) < 1e-12 && ...
    max(abs(sort(q7.anchors.soc(1:end - 1)) - sort(q7.soc_relax(u7)))) < 1e-12 && all(q7.anchors.d_v > 0) && q7.ocv_monotone, ...
    "S7: one anchor per used rest at its relaxation SOC and one at SOC 1 (the rested voltage before the first pulse); D > 0 (a discharge curve lies below the rested voltage)");
assert(isempty(q7.tables.held_flat_above) && q7.tables.n_r_floored == 0, "S7: the two table rules for cases that S5 never met must not have acted on this data");
% the third table rule (tau2 above the highest relaxation SOC at most the longest used pulse,
% added after the review of 2026-11-30) must not act either: tau2 at SOC 1 is below that pulse
assert(~isfield(q7.tables, "tau2_clip"), "S7: the clip of tau2 above the highest relaxation SOC (%d grid point(s) there) acted on this data: the plant files would change", ...
    q7.tables.n_grid_above);
fprintf("S7: %d used pulses of %.1f..%.1f s, tau2 %.1f..%.1f s (%d at 99 %% of the pulse or above), R2 %.2f..%.2f mOhm; %d anchors, D %+.1f..%+.1f mV\n", ...
    q7.n_used, min(q7.duration_s(u7)), max(q7.duration_s(u7)), q7.tau2_range_s, q7.n_tau2_at_pulse, 1e3 * q7.r2_range_ohm, q7.n_anchors, 1e3 * q7.d_range_v);
hs = study.hysteresis;
assert(hs.rate > 0 && all(hs.max_v >= 0) && hs.instantaneous_v == 0 && hs.ocv_increasing && numel(hs.records) == 2, "S6 hysteresis fit");
assert(all(contains([hs.records.label], ["C/10 discharge", "charge record"])), "S6 must be fitted on the C/10 discharge and the charge record only");
assert(out.checks.v_before_first_ok, "first GITT25 pulse must start rested at 4.15-4.20 V (got %.4f V)", out.checks.v_before_first_v);
assert(out.checks.n_pulses_gitt25 == 25 && out.checks.n_pulses_gitt5 == 5, "pulse counts %d / %d", out.checks.n_pulses_gitt25, out.checks.n_pulses_gitt5);
u = out.fit_pulses.rc_used;
assert(all(out.fit_pulses.r1_ohm(u) > 0) && ~out.checks.tau1_at_bound, "RC fit implausible: R1 range %.2f..%.2f mOhm, tau1 %.1f..%.1f s", ...
    out.checks.r1_range_mohm, out.checks.tau1_range_s);
assert(all(out.fit_pulses.sat_factor(u) >= 1) && all(out.fit_pulses.soc_rc_bp < out.fit_pulses.soc_bp), "saturation factor >= 1 and relaxation SOC below the onset SOC for discharge pulses");
assert(~out.checks.charge_partial && out.checks.charge_fraction >= 0.98, "the GITT5 charge (%.2f %% of C/10) must count as full", 100 * out.checks.charge_fraction);
for x = ["B", "D", "E", "F"]
    rel = out.capacity_expt4.(x) / out.checks.capacity_expt4_summary_ah.(x) - 1;
    assert(abs(rel) < 1e-4, "Expt 4 cell %s RPT0 C/10 capacity %.5f Ah differs from the Performance Summary %.5f Ah", x, out.capacity_expt4.(x), out.checks.capacity_expt4_summary_ah.(x));
end

% ---- region and bin files
rg = readtable(fullfile(out_dir, "study_regions.csv"), "TextType", "string");
assert(height(rg) == 3 * n_h * n_s && all(ismember(["stage", "holdout_id", "region", "rmse_mv", "max_abs_mv", "n_samples", "duration_s", "c_rate_min", "c_rate_max"], rg.Properties.VariableNames)), ...
    "study_regions.csv: one row per stage x hold-out x region");
bn = readtable(fullfile(out_dir, "study_bins.csv"), "TextType", "string");
assert(height(bn) == 10 * n_h * n_s && all(ismember(["stage", "holdout_id", "bin", "soc_lo", "soc_hi", "duration_s", "rmse_mv", "max_abs_mv", "c_rate_min", "c_rate_max", "pass", "cell_type_uncertain"], bn.Properties.VariableNames)), ...
    "study_bins.csv: one row per stage x hold-out x SOC bin");

% ---- leakage guard
prov = jsondecode(fileread(fullfile(out_dir, "provenance.json")));
assert(prov.overlap_check.passed && isempty(prov.overlap_check.overlaps), "provenance reports overlapping fitting / hold-out data");
assert(prov.overlap_check.pairs_checked >= 2, "the shared GITT5 (S4/S6 / H1) and GITT25 (S2-S5 / H4) files must both have been checked");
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
h4 = hos(contains(string({hos.role}), "holdout:H4 "));
g25fit = fits(contains(string({fits.role}), "fit:gitt"));
assert(string(h4.sha256) == string(g25fit.sha256) && h4.t_file_range_s(2) < g25fit.t_file_range_s(1), "H4 must end before the GITT25 fitting range starts");
dois = string({prov.datasets.doi});
assert(isequal(dois, ["10.5281/zenodo.7235858", "10.5281/zenodo.10637534", "10.5281/zenodo.23627601", "10.5281/zenodo.4032561"]), "provenance datasets");
for f = ["study.json", "study.csv", "study_holdouts.csv", "study_regions.csv", "study_bins.csv", "study_overlay.png", "study_overlay_27.png", ...
        "provenance.json", "README.md", "checks.json", "validity_maps.json", "shipped_stage.json", "oxford_cell_type.json", ...
        "envelope_s3.json", "envelope_s7.json", "m50t_s5.json", "m50t_s6.json", "m50t_s7.json"]
    assert(isfile(fullfile(out_dir, f)), "missing output %s", f);
end

% ---- full data citations: exact Zenodo record titles, complete creator lists (initials),
% DOI links, CC BY 4.0 (written here independently of bms_engine.data.citation)
cite = struct();
cite.r7235858 = "Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022). Data from: ""Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes"" [data set]. Zenodo. https://doi.org/10.5281/zenodo.7235858. Licence CC BY 4.0";
cite.r10637534 = "Kirkaldy N., Samieian M.A., Offer G., Marinescu M., Patel Y. (2024). Data from: ""Lithium-ion battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells"" [data set]. Zenodo. https://doi.org/10.5281/zenodo.10637534. Licence CC BY 4.0";
cite.r23627601 = "Mori F.S.M., Costa A.G., Morrey D., Collier G. (2026). Motorsport battery digital twin: physics-informed neural networks solving the Single Particle Model with Electrolyte [data set]. Zenodo. https://doi.org/10.5281/zenodo.23627601. Licence CC BY 4.0";
cite.r4032561 = "Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E. (2020). Experimental data for ""Development of Experimental Techniques for Parameterization of Multi-scale Lithium-ion Battery Models"" [data set]. Zenodo. https://doi.org/10.5281/zenodo.4032561. Licence CC BY 4.0";
recs = ["7235858", "10637534", "23627601", "4032561"];
for q = 1:numel(recs)
    c_exp = cite.("r" + recs(q));
    assert(bms_engine.data.citation(recs(q)) == c_exp + ".", "bms_engine.data.citation(%s) differs from the expected full citation", recs(q));
    assert(startsWith(string(prov.datasets(q).citation), c_exp + " ("), "provenance datasets(%d).citation must be the full citation of %s with its role", q, recs(q));
    assert(contains(string(prov.citation), c_exp), "provenance citation lacks the full citation of %s", recs(q));
end
readme = fileread(fullfile(out_dir, "README.md"));
for q = 1:numel(recs)
    assert(contains(readme, cite.("r" + recs(q))), "README must carry the full citation of %s", recs(q));
end
assert(~contains(readme, "Data of """), "README must not use the wrong record title prefix 'Data of'");
assert(contains(readme, "### Rule-4 sensitivity") && contains(readme, "no_oxford_counted") && contains(readme, "all_oxford_counted"), ...
    "README must hold the rule-4 sensitivity paragraph");

% ---- plant files v2 (temporary PlantDir): strict map reproduced from study.json, citations,
% Simscape contract, deterministic identity
sj = jsondecode(fileread(fullfile(out_dir, "study.json")));
counted = ids(~[study.holdouts.aged] & ~[study.holdouts.other_temperature] & ~logical([study.holdouts.cell_type_uncertain]));
% identified_from.first_stage_passing: the files of S1..S6 name the first stage that meets the
% criteria on H1 among S0..S6 (so that S7 cannot change their bytes), the file of S7 the first
% among all stages (study.first_stage_passing); on this data the two are the same stage
h1_pass_s0_s6 = stages([study.stages.pass]);
h1_pass_s0_s6 = h1_pass_s0_s6(ismember(h1_pass_s0_s6, "S" + (0:6)));
first_s0_s6 = "";
if ~isempty(h1_pass_s0_s6)
    first_s0_s6 = h1_pass_s0_s6(1);
end
maps = struct([]);
idf_shipped = struct();
idf_note = struct();
for st = "S" + (1:7)
    pfile = fullfile(plant_dir, "m50t_" + lower(st) + ".json");
    txt = fileread(pfile);
    c = jsondecode(txt);
    for q = 1:numel(recs)
        assert(contains(c.source, cite.("r" + recs(q))), "plant %s source lacks the full citation of %s", st, recs(q));
    end
    assert(~contains(txt, "Data of \"""), "plant %s must not use the wrong record title prefix 'Data of'", st);
    assert_no_wall_clock(txt, pfile);
    assert_no_machine_path(txt, pfile, [string(repo), tmp]);
    idf = c.identified_from;
    assert(idf.generator == "bms_engine.ident.run_m50t_study" && idf.study_folder == "runs/ident_m50t_cellD" && ...
        idf.study_file == "m50t_" + lower(st) + ".json" && ~isfield(idf, "study") && ~isfield(idf, "created_utc"), "plant %s identified_from", st);
    assert(idf.rule4_decision.record == "runs/ident_m50t_cellD/oxford_cell_type.json" && ...
        isequal(sort(string(idf.rule4_decision.counted_cells)), sort(string(dec4.counted_cells))), "plant %s identified_from.rule4_decision", st);
    assert(numel(idf.inputs) == numel(prov.fitting) + numel(prov.holdouts) + numel(prov.references), "plant %s identified_from.inputs", st);
    first_expected = first_s0_s6;
    if st == "S7"
        first_expected = string(study.first_stage_passing);
    end
    assert(string(idf.first_stage_passing) == first_expected && first_s0_s6 == string(study.first_stage_passing), ...
        "plant %s identified_from.first_stage_passing is '%s', expected '%s' (first among S0..S6 '%s', among all stages '%s')", ...
        st, string(idf.first_stage_passing), first_expected, first_s0_s6, string(study.first_stage_passing));
    idf_shipped.(st) = string(idf.shipped_stage);
    idf_note.(st) = string(idf.note);
    % data sets besides the fitting one: hold-out sources and reference-only sets (Chen: rule-4 reference, not a hold-out)
    assert(string(idf.dataset_doi) == "10.5281/zenodo.7235858" && ...
        isequal(sort(string(idf.holdout_dataset_dois(:)')), ["10.5281/zenodo.10637534", "10.5281/zenodo.23627601"]) && ...
        isequal(string(idf.reference_dataset_dois(:)'), "10.5281/zenodo.4032561"), "plant %s identified_from data set DOIs", st);
    cp = bms_engine.m50t_cell_params(st, File = pfile);
    assert(startsWith(cp.source, "file:") && isfield(cp, "validity"), "plant %s not loadable with validity", st);
    v = cp.validity;
    for f = ["rule", "map", "empty", "basis", "temperature_c", "legacy_union_box"]
        assert(isfield(v, f), "plant %s validity lacks %s", st, f);
    end
    assert(string(v.rule) == "strict-per-bin v2" && isequal(v.temperature_c(:)', [25 25]), "plant %s validity rule / temperature", st);
    vm = bms_engine.ident.derive_validity_map(study, st);
    vj = bms_engine.ident.derive_validity_map(sj, st);
    maps = [maps, vm]; %#ok<AGROW>
    mp = v.map;
    if iscell(mp)
        mp = [mp{:}];
    end
    assert(logical(v.empty) == vm.empty && numel(mp) == numel(vm.map) && vj.empty == vm.empty && numel(vj.map) == numel(vm.map), "plant %s map size differs from the derived map", st);
    for q = 1:numel(vm.map)
        assert(abs(mp(q).soc_lo - vm.map(q).soc_lo) < 1e-12 && abs(mp(q).c_rate_lo - vm.map(q).c_rate_lo) < 1e-12 && abs(mp(q).c_rate_hi - vm.map(q).c_rate_hi) < 1e-12, ...
            "plant %s map bin %d differs from the derived map", st, q);
        assert(abs(vj.map(q).c_rate_lo - vm.map(q).c_rate_lo) < 1e-9 && abs(vj.map(q).c_rate_hi - vm.map(q).c_rate_hi) < 1e-9, "plant %s: map from study.json must reproduce", st);
        assert(mp(q).c_rate_lo <= 0 && mp(q).c_rate_hi >= 0, "plant %s map bin %d must include 0 C", st, q);
        assert(all(ismember(string(mp(q).holdouts), counted)), "plant %s map bin %d evidence must come from counted hold-outs", st, q);
    end
    k = find(stages == st);
    assert(abs(cp.capacity_ah - study.stages(k).capacity_ah) < 1e-9, "plant %s capacity %.4f differs from the study %.4f", st, cp.capacity_ah, study.stages(k).capacity_ah);
    n_b = numel(cp.soc_bp);
    n_t = numel(cp.temp_bp_k);
    assert(n_t >= 2 && all(diff(cp.temp_bp_k) > 0) && all(diff(cp.soc_bp) > 0), "plant %s breakpoints must be strictly increasing", st);
    assert(isequal(size(cp.ocv_v), [n_b, n_t]) && isequal(size(cp.r0_ohm), [n_b, n_t]), "plant %s tables must be numel(soc_bp) x numel(temp_bp_k)", st);
    assert(all(cp.r0_ohm(:) > 0) && all(diff(cp.ocv_v, 1, 1) > 0, "all"), "plant %s R0 > 0 and OCV increasing", st);
    assert(isequal(cp.v_range_v, [0 inf]), "plant %s v_range_v must load as [0 Inf]", st);
    assert(cp.n_rc == study_n_rc(st), "plant %s n_rc %d", st, cp.n_rc);
    if cp.n_rc >= 1
        assert(all(cp.r_rc_ohm(:) >= 0) && all(cp.r_rc_ohm(1, :) > 0) && all(cp.tau_rc_s(:) > 0) && numel(cp.r1_ohm) == n_b, "plant %s RC tables", st);
    end
    if st == "S6"
        hy = cp.hysteresis;
        assert(string(hy.model) == "oneStateModel" && all(hy.max_v >= 0) && all(hy.instantaneous_v == 0) && all(hy.rate > 0) && hy.initial_state == 1, "plant S6 hysteresis");
    else
        assert(string(cp.hysteresis.model) == "none", "plant %s must not have a hysteresis model", st);
    end
end
cp3 = bms_engine.m50t_cell_params("S3", File = fullfile(plant_dir, "m50t_s3.json"));
assert(abs(cp3.capacity_ah - out.capacity_c10_ah) < 1e-6, "plant S3 capacity %.4f differs from the C/10 capacity %.4f", cp3.capacity_ah, out.capacity_c10_ah);

% ---- S7 (added 2026-11-30): the structure of S5, and the tables of the candidate it came from
c5 = jsondecode(fileread(fullfile(plant_dir, "m50t_s5.json")));
c7 = jsondecode(fileread(fullfile(plant_dir, "m50t_s7.json")));
assert(string(c7.stage) == "S7" && c7.n_rc == 2 && c7.has_rc && ~isfield(c7, "hysteresis") && isequal(size(c7.r_rc_ohm), [2, numel(c7.soc_bp)]) && ...
    isequal(size(c7.tau_rc_s), [2, numel(c7.soc_bp)]), "plant S7: two RC pairs, no hysteresis");
assert(c7.capacity_ah == c5.capacity_ah && isequal(c7.soc_bp, c5.soc_bp) && isequal(c7.temp_bp_k, c5.temp_bp_k) && isequal(c7.r0_ohm, c5.r0_ohm), ...
    "plant S7 must have the capacity, the SOC grid and the R0 table of S5");
assert(~isequal(c7.ocv_v, c5.ocv_v) && ~isequal(c7.r_rc_ohm, c5.r_rc_ohm) && all(diff(c7.ocv_v, 1, 1) > 0, "all") && all(c7.r_rc_ohm(:) > 0) && all(c7.tau_rc_s(:) > 0), ...
    "plant S7: OCV and RC tables of its own rules, OCV strictly increasing, RC tables positive");
assert(all(c7.tau_rc_s(2, :) <= max(q7.duration_s(u7)) * (1 + 1e-9)) && all(c7.tau_rc_s(2, :) > c7.tau_rc_s(1, :)), ...
    "plant S7: the tau2 table must not exceed the longest used pulse (%.1f s; table %.1f..%.1f s)", max(q7.duration_s(u7)), min(c7.tau_rc_s(2, :)), max(c7.tau_rc_s(2, :)));
assert(contains(c7.notes, "tau2 <= the pulse duration") && contains(c7.notes, "No hysteresis model") && contains(c7.source, "RC rule tau_pulse") && contains(c7.source, "OCV rule rest"), ...
    "plant S7: notes and source must name its rules");
% the candidate ("tau_pulse", "rest") of bms_engine.ident.run_rule_candidates, built here from
% the same records into the temporary folder (its own reference check compares its candidates
% with the fresh plant files: S5, S3 and S7, and their maps with the fresh shipped_stage.json).
% TOLERANCE 0: S7 and the candidate are built by one function (bms_engine.ident.rule_params)
% from the same records, and jsonencode writes equal doubles as equal text.
rc_dir = fullfile(tmp, "rule_candidates");
out_rc = bms_engine.ident.run_rule_candidates(OutDir = rc_dir, PlantDir = plant_dir);
assert(out_rc.reference_check.passed && out_rc.reference_check.s5_max_rel_dev == 0 && out_rc.reference_check.s3_max_rel_dev == 0 && ...
    isfield(out_rc.reference_check, "s7_max_rel_dev") && out_rc.reference_check.s7_max_rel_dev == 0, ...
    "run_rule_candidates: (s5, pseudo), (one_pair, pseudo) and (tau_pulse, rest) must be the stages S5, S3 and S7 of the study, number for number");
cand_fresh = jsondecode(fileread(fullfile(rc_dir, "m50t_tau_pulse_rest.json")));
tbl = ["capacity_ah", "soc_bp", "temp_bp_k", "ocv_v", "r0_ohm", "n_rc", "r_rc_ohm", "tau_rc_s", "r1_ohm", "tau1_s", "has_rc"];
for f = tbl
    assert(isequal(c7.(f), cand_fresh.(f)), "plant S7 %s differs from the candidate (tau_pulse, rest) built from the same records", f);
end
kc = find([out_rc.candidates.name] == "tau_pulse_rest", 1);
vm7 = maps(7);
vmc = out_rc.candidates(kc).map;
assert(abs(vm7.coverage - vmc.coverage) < 1e-12 && numel(vm7.map) == numel(vmc.map) && vm7.empty == vmc.empty, "the validity map of S7 must be the map of the candidate (tau_pulse, rest)");
for q = 1:numel(vm7.map)
    assert(abs(vm7.map(q).soc_lo - vmc.map(q).soc_lo) < 1e-12 && abs(vm7.map(q).c_rate_lo - vmc.map(q).c_rate_lo) < 1e-12 && abs(vm7.map(q).c_rate_hi - vmc.map(q).c_rate_hi) < 1e-12, ...
        "validity map of S7: bin %d differs from the candidate's", q);
end
for j = 1:n_h
    assert(out_rc.table.rmse_mv(kc, j) == study.stages(8).holdouts(j).rmse_mv && out_rc.table.max_abs_mv(kc, j) == study.stages(8).holdouts(j).max_abs_mv, ...
        "%s: S7 and the candidate (tau_pulse, rest) must score the same", ids(j));
end
assert(out_rc.selection.selected == "tau_pulse_rest", "the selection rule of 2026-11-30 must still pick (tau_pulse, rest), the pair S7 is built from (it picks %s)", out_rc.selection.selected);
% the candidate file of the evaluation of 2026-11-30, when it is on this machine (runs/ is not in git)
cand_file = fullfile(repo, "runs", "rule_candidates", "m50t_tau_pulse_rest.json");
if isfile(cand_file)
    cand_rec = jsondecode(fileread(cand_file));
    for f = tbl
        assert(isequal(c7.(f), cand_rec.(f)), "plant S7 %s differs from runs/rule_candidates/m50t_tau_pulse_rest.json (re-run bms_engine.ident.run_rule_candidates if the rules were changed on purpose)", f);
    end
    fprintf("S7 tables equal those of runs/rule_candidates/m50t_tau_pulse_rest.json (SHA-256 %s; the candidate file built here: %s)\n", ...
        bms_engine.sha256_files(cand_file), bms_engine.sha256_files(fullfile(rc_dir, "m50t_tau_pulse_rest.json")));
else
    fprintf("runs/rule_candidates/m50t_tau_pulse_rest.json is not on this machine: S7 was compared with the candidate built here only\n");
end
fprintf("S7 = candidate (tau_pulse, rest): tables, hold-out scores and validity map identical (coverage %.6f in %d bins)\n", vm7.coverage, numel(vm7.map));

% ---- identified_from.shipped_stage: the files of S1..S6 name the rule-3 decision among S1..S6
% (computed here from the maps of those six stages), so that they kept their bytes when S7 was
% added; the file of S7 names the decision among all stages and its note says so
h1_pass_all = stages([study.stages.pass]);
dec_base = bms_engine.ident.select_shipped_stage(maps(1:6), h1_pass_all(ismember(h1_pass_all, "S" + (1:6))));
for st = "S" + (1:6)
    assert(idf_shipped.(st) == dec_base.stage && ~contains(idf_note.(st), "rule-3 decision among"), ...
        "plant %s: identified_from.shipped_stage must be the rule-3 decision among S1..S6 (%s), got %s", st, dec_base.stage, idf_shipped.(st));
end
assert(idf_shipped.S7 == out.shipped.stage && contains(idf_note.S7, "rule-3 decision among all stages (S1..S7)") && ...
    contains(idf_note.S7, "the files of S1..S6 name the rule-3 decision among those stages only (" + dec_base.stage + ")"), ...
    "plant S7: identified_from.shipped_stage must be the rule-3 decision among all stages, and its note must say what the older files name");
assert(startsWith(idf_note.S7, idf_note.S5), "plant S7: the note must start with the note of the other stage files");
fprintf("identified_from.shipped_stage: S1..S6 name %s (rule 3 among S1..S6), S7 names %s (rule 3 among all stages)\n", dec_base.stage, idf_shipped.S7);

% ---- shipped stage (rule 3)
sh_file = fullfile(plant_dir, "shipped_stage.json");
sh_txt = fileread(sh_file);
sh = jsondecode(sh_txt);
for f = ["stage", "coverage_by_stage", "rule", "rule4_sensitivity"]
    assert(isfield(sh, f), "shipped_stage.json lacks %s", f);
end
assert(~isfield(sh, "created_utc"), "shipped_stage.json must hold no creation time");
assert_no_wall_clock(sh_txt, sh_file);
assert_no_machine_path(sh_txt, sh_file, [string(repo), tmp]);
assert(sha_file(sh_file) == sha_file(fullfile(out_dir, "shipped_stage.json")), "PlantDir/shipped_stage.json must be a byte copy of OutDir/shipped_stage.json");
h1_pass = stages([study.stages.pass]);
dec = bms_engine.ident.select_shipped_stage(maps, h1_pass(h1_pass ~= "S0"));
assert(string(sh.stage) == dec.stage && strlength(dec.stage) > 0, "shipped stage %s differs from rule 3 recomputed (%s)", sh.stage, dec.stage);
% the basis states the shipped stage's coverage and, when there is one, the runner-up's with
% enough decimals to tell them apart (S5 0.200670 against S6 0.200669 on 2026-11-02 data,
% when the stages ended at S6)
assert(string(sh.basis) == dec.basis && contains(dec.basis, " validated bin"), "shipped_stage.json basis differs from rule 3 recomputed: %s", sh.basis);
if contains(dec.basis, "; next ")
    tok = string(regexp(char(dec.basis), 'coverage, ([0-9.]+) \(\d+ validated bins?\).*; next S\d+ ([0-9.]+) \(', "tokens", "once"));
    assert(numel(tok) == 2 && tok(1) ~= tok(2), "the basis must print the shipped and the next stage's coverage as different numbers: %s", dec.basis);
end
fprintf("shipped stage basis: %s\n", dec.basis);
for st = "S" + (1:7)
    assert(abs(sh.coverage_by_stage.(st) - dec.coverage_by_stage.(st)) < 1e-12, "coverage of %s differs", st);
end
assert(isequal(string(fieldnames(sh.coverage_by_stage))', "S" + (1:7)) && isequal(string(fieldnames(sh.n_validated_bins_by_stage))', "S" + (1:7)), ...
    "shipped_stage.json must list the stages S1..S7");
assert(isfile(fullfile(plant_dir, "m50t_" + lower(string(sh.stage)) + ".json")), "the shipped stage has no plant file");
% what rule 3 decides with S7 among the stages: the largest coverage wins, a tie goes to the
% lower stage number. Stated here for S7 from the coverages alone.
cov_all = arrayfun(@(s) sh.coverage_by_stage.(s), "S" + (1:7));
assert(abs(cov_all(7) - c7.validity.coverage) < 1e-12 && sh.n_validated_bins_by_stage.S7 == numel(vm7.map), "shipped_stage.json: coverage and validated bins of S7 must be those of its plant file");
if cov_all(7) > max(cov_all(1:6)) + 1e-12
    assert(string(sh.stage) == "S7" && idf_shipped.S7 == "S7", "S7 has the largest coverage (%.6f against at most %.6f): rule 3 must ship it", cov_all(7), max(cov_all(1:6)));
else
    assert(string(sh.stage) ~= "S7", "S7 does not have the largest coverage (%.6f against %.6f): rule 3 must not ship it", cov_all(7), max(cov_all(1:6)));
end
fprintf("rule 3: coverage %s; shipped %s\n", strjoin(compose("%s %.6f", ("S" + (1:7))', cov_all')', ", "), string(sh.stage));

% ---- rule-4 sensitivity: JSON shape, and an independent recomputation of rules 2 and 3 from the CSVs
vmj_txt = fileread(fullfile(out_dir, "validity_maps.json"));
vmj = jsondecode(vmj_txt);
assert(isstruct(vmj) && isfield(vmj, "maps") && isfield(vmj, "rule4_sensitivity") && numel(vmj.maps) == n_s, ...
    "validity_maps.json must be {maps: [one map per stage, 8], rule4_sensitivity}");
assert(isequaln(vmj.rule4_sensitivity, sh.rule4_sensitivity), "rule4_sensitivity must be the same in validity_maps.json and shipped_stage.json");
for jt = {sh_txt, vmj_txt}
    t_ = jt{1};
    assert(numel(regexp(t_, """cases"":\s*\[", "match")) == 1, "rule4_sensitivity.cases must be a JSON array");
    assert(numel(regexp(t_, """oxford_counted"":\s*\[", "match")) == 3, "every oxford_counted must be a JSON array (also with 0 or 1 element)");
    assert(numel(regexp(t_, """S[0-7]"":\s*\[", "match")) == 3 * n_s, "every validated_bins.<stage> must be a JSON array (also with 0 or 1 element)");
end
sens = sh.rule4_sensitivity;
assert(strlength(string(sens.basis)) > 0, "rule4_sensitivity.basis");
cs = sens.cases;
if iscell(cs)
    cs = [cs{:}];
end
crit = study.criteria;
assert(crit.rmse_mv == 20 && crit.max_abs_mv == 50 && crit.capacity_pct == 3, "acceptance criteria must stay 20 mV / 50 mV / 3 %%");
ref = rule4_recompute(out_dir, ["as_decided", "no_oxford_counted", "all_oxford_counted"], ...
    {reshape(string(dec4.counted_cells), 1, []), strings(1, 0), ["0036", "0047", "0048"]}, crit);
assert(numel(cs) == 3, "rule4_sensitivity must hold three cases");
for q = 1:3
    cq = cs(q);
    rq = ref(q);
    assert(string(cq.("case")) == rq.name, "case %d is %s, expected %s", q, string(cq.("case")), rq.name);
    assert(isequal(sort(string(cq.oxford_counted(:)')), sort(rq.counted)), "case %s: oxford_counted", rq.name);
    assert(string(cq.shipped_stage) == rq.shipped && logical(cq.empty) == rq.empty, "case %s: shipped %s (empty %d), recomputed %s (empty %d)", ...
        rq.name, string(cq.shipped_stage), logical(cq.empty), rq.shipped, rq.empty);
    for st = stages
        assert(abs(cq.coverage.(st) - rq.coverage.(st)) < 1e-9, "case %s %s: coverage %.10f, recomputed %.10f", rq.name, st, cq.coverage.(st), rq.coverage.(st));
        vb = cq.validated_bins.(st);
        if iscell(vb)
            vb = [vb{:}];
        end
        rb = rq.bins.(st);
        assert(numel(vb) == size(rb, 1), "case %s %s: %d validated bins, recomputed %d", rq.name, st, numel(vb), size(rb, 1));
        for b = 1:numel(vb)
            got = [vb(b).soc_lo, vb(b).soc_hi, vb(b).c_rate_lo, vb(b).c_rate_hi];
            assert(max(abs(got - rb(b, :))) < 1e-9, "case %s %s bin %d: %s, recomputed %s", rq.name, st, b, mat2str(got, 8), mat2str(rb(b, :), 8));
        end
    end
    nb_txt = strings(0, 1);
    for st = stages
        for b = 1:size(rq.bins.(st), 1)
            nb_txt(end + 1) = sprintf("%s [%.1f, %.1f) %+.4f..%+.4f C", st, rq.bins.(st)(b, :)); %#ok<SAGROW>
        end
    end
    fprintf("rule-4 sensitivity %-18s counted [%s]: shipped %s, empty %d, coverage S5 %.8f S6 %.8f S7 %.8f; bins: %s\n", rq.name, ...
        strjoin(rq.counted, " "), rq.shipped, rq.empty, rq.coverage.S5, rq.coverage.S6, rq.coverage.S7, strjoin(nb_txt, "; "));
end
assert(string(cs(1).shipped_stage) == string(sh.stage), "case as_decided must reproduce the shipped stage");

% ---- spread study over the 25 BoL cells (temporary OutDir and PlantFile)
spread = bms_engine.ident.run_m50t_spread(OutDir = spread_dir, PlantFile = fullfile(plant_dir, "m50t_spread.json"));
assert(spread.n_cells == 25, "expected 25 BoL cells in the spread study, got %d", spread.n_cells);
sr_all = string({spread.cells.soc_range});
assert(nnz(sr_all == "0-100") == 8 && nnz(sr_all == "0-30") == 9 && nnz(sr_all == "expt4") == 8, "expected 8 + 9 + 8 cells");
assert(isequal(string({spread.summary.group}), ["Expt 5 (0-100)", "Expt 1 (0-30)", "Expt 4", "all"]), "spread groups Expt 5 / Expt 1 / Expt 4 / all");
assert(all(~isnan([spread.cells.capacity_ah])) && all(~isnan([spread.cells.r0_mohm])), "every cell needs a capacity and an R0");
assert(all(abs([spread.cells.capacity_dev_pct]) < 0.5), "capacity deviates from Imperial's C/10 capacity by more than 0.5 %% on some cell");
assert(all(abs([spread.cells.r0_dev_pct]) < 10), "R0 near 52 %% SOC deviates from Imperial's 0.1 s resistance by more than 10 %% on some cell");
for f = ["spread.json", "spread.csv", "spread_hist.png"]
    assert(isfile(fullfile(spread_dir, f)), "missing spread output %s", f);
end
sp_json = jsondecode(fileread(fullfile(spread_dir, "spread.json")));
assert(isfield(sp_json, "created_utc") && contains(sp_json.citation, cite.r7235858) && contains(sp_json.citation, cite.r10637534), ...
    "spread.json must keep its created_utc and carry the full citations of 7235858 and 10637534");
ps_file = fullfile(plant_dir, "m50t_spread.json");
ps_txt = fileread(ps_file);
ps = jsondecode(ps_txt);
sa = spread.summary(end);
assert(ps.n_cells == 25 && abs(ps.capacity_pct_std - sa.capacity_ah.pct_dev) < 1e-12 && abs(ps.r0_pct_std - sa.r0_mohm.pct_dev) < 1e-12 && ...
    abs(ps.r1_pct_std - sa.r1_mohm.pct_dev) < 1e-12 && abs(ps.tau1_pct_std - sa.tau1_s.pct_dev) < 1e-12 && isfield(ps, "source"), ...
    "m50t_spread.json must hold the 25-cell 'all' percent deviations");
assert(abs(ps.rc_pct_std - sa.rc_total_mohm.pct_dev) < 1e-12 && abs(ps.tau_pct_std - sa.tau_mean_s.pct_dev) < 1e-12 && ps.rc_pct_std > 0 && ps.tau_pct_std > 0, ...
    "m50t_spread.json rc_pct_std / tau_pct_std (two-pair spread)");
assert(~isfield(ps, "created_utc") && isfield(ps, "identified_from") && numel(ps.identified_from.inputs) == 25, ...
    "m50t_spread.json: no creation time, identified_from with the 25 cells' input SHA-256s");
assert(contains(ps.citation, cite.r7235858) && contains(ps.citation, cite.r10637534) && ~contains(ps_txt, "Data of \"""), "m50t_spread.json citations");
assert_no_wall_clock(ps_txt, ps_file);
assert_no_machine_path(ps_txt, ps_file, [string(repo), tmp]);

% ---- (b) the committed plant is reproducible: the fresh files are byte-identical to engine/plant
fresh = dir_sha256(plant_dir);
expect_names = ["m50t_s1.json", "m50t_s2.json", "m50t_s3.json", "m50t_s4.json", "m50t_s5.json", "m50t_s6.json", "m50t_s7.json", "m50t_spread.json", "shipped_stage.json"];
assert(isequal(sort(fresh.name), sort(expect_names)), "temporary PlantDir holds %s", strjoin(fresh.name, ", "));
n_diff = 0;
for k = 1:numel(fresh.name)
    j = find(before.name == fresh.name(k), 1);
    same = ~isempty(j) && before.sha256(j) == fresh.sha256(k);
    fprintf("  (b) %-20s fresh %s committed %s %s\n", fresh.name(k), fresh.sha256(k), ifelse(isempty(j), "(missing)", before.sha256(max(j, 1))), ...
        ifelse(same, "IDENTICAL", "DIFFERENT"));
    n_diff = n_diff + ~same;
end
assert(n_diff == 0, "%d fresh plant file(s) differ from the committed engine/plant files: the committed plant is not reproducible from code + data", n_diff);

% ---- (a) nothing committed was modified by this test
after = dir_sha256(plant_committed);
assert(isequal(after.name, before.name) && isequal(after.sha256, before.sha256), "engine/plant changed during the test");
if strlength(rule4_sha_before) > 0
    assert(bms_engine.sha256_files(rule4_rec) == rule4_sha_before, "the recorded rule-4 decision %s was rewritten", rule4_rec);
end
fprintf("(a) engine/plant unchanged: %d files, SHA-256 identical before and after; recorded rule-4 decision unchanged\n", numel(after.name));

rmdir(tmp, "s");
fprintf("M50T real-data identification test PASS (%d stages x %d hold-outs, shipped %s, %d spread cells; committed plant reproduced byte for byte; %.0f s)\n", ...
    n_s, n_h, sh.stage, spread.n_cells, toc(t_test));


function n = study_n_rc(st)
switch st
    case {"S1", "S2"}
        n = 0;
    case {"S3", "S4"}
        n = 1;
    otherwise
        n = 2;
end
end


function d = dir_sha256(folder)
% name and SHA-256 of every file in folder (sorted by name)
f = dir(fullfile(folder, "*"));
f = f(~[f.isdir]);
names = sort(string({f.name}));
d = struct("name", names, "sha256", strings(1, numel(names)));
for k = 1:numel(names)
    d.sha256(k) = bms_engine.sha256_files(fullfile(folder, names(k)));
end
end


function h = sha_file(file)
h = bms_engine.sha256_files(file);
end


function assert_no_wall_clock(txt, file)
% no wall-clock field: no created_utc key and no ISO-8601 date-time anywhere in a plant file
% (a note may name the created_utc field of the study files; a key may not exist)
assert(isempty(regexp(char(txt), """created_utc""\s*:", "once")), "%s holds a created_utc field", file);
assert(isempty(regexp(char(txt), "\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?", "once")), "%s holds a date-time", file);
end


function assert_no_machine_path(txt, file, roots)
% no absolute path of this machine (repository root, temporary folder) inside a plant file
t = lower(strrep(string(txt), "\\", "/"));
for r = roots
    p = lower(strrep(string(r), "\", "/"));
    assert(~contains(t, p), "%s holds the machine-dependent path %s", file, r);
end
assert(isempty(regexp(char(t), "(?<![a-z0-9])[a-z]:/(?!/)", "once")), "%s holds an absolute Windows path", file);
end


function y = ifelse(c, a, b)
if c
    y = a;
else
    y = b;
end
end


function ref = rule4_recompute(out_dir, names, counted_sets, crit)
% Rules 2 and 3 recomputed from the study CSVs, independently of derive_validity_map and
% select_shipped_stage, for counted sets that differ only in the Oxford Brookes cells.
bn = readtable(fullfile(out_dir, "study_bins.csv"), "TextType", "string");
ho = readtable(fullfile(out_dir, "study_holdouts.csv"), "TextType", "string");
% study.csv: the delimiter is named. With the row of S7 (long stage texts with many words)
% the automatic detection of readtable takes the file for space-delimited and finds no
% column "pass" (seen on 2026-11-30: 100 variables); the file itself is a regular CSV with
% quoted texts.
sc = readtable(fullfile(out_dir, "study.csv"), "TextType", "string", "Delimiter", ",");
assert(height(sc) == 8 && all(ismember(["stage", "data_used", "model", "rmse_mv", "pass"], sc.Properties.VariableNames)) && isequal(sc.stage', "S" + (0:7)), ...
    "study.csv: one row per stage S0..S7 with the columns stage, data_used, model, rmse_mv, pass");
stages = "S" + (0:7);
% Oxford cell of every hold-out from its label ("... (cell 0036, 25 degC)"); "" for the others
ocell = strings(height(bn), 1);
tok = regexp(bn.holdout, "cell (\d{4})", "tokens", "once");
for r = 1:height(bn)
    if ~isempty(tok{r})
        ocell(r) = string(tok{r}{1});
    end
end
% the capacity flag of a bin row must be the one of its (stage, hold-out) row
key_b = bn.stage + "|" + bn.holdout_id;
key_h = ho.stage + "|" + ho.holdout_id;
[ok, loc] = ismember(key_b, key_h);
assert(all(ok) && all(bn.pass_capacity == ho.pass_capacity(loc)), "rule4_recompute: study_bins.csv and study_holdouts.csv capacity flags differ");
h1_pass = sc.stage(sc.pass == 1)';
ref = struct("name", {}, "counted", {}, "shipped", {}, "empty", {}, "coverage", {}, "bins", {});
for q = 1:numel(names)
    cset = counted_sets{q};
    unc = logical(bn.cell_type_uncertain);
    isox = ocell ~= "";
    unc(isox) = ~ismember(ocell(isox), cset);
    counted = ~logical(bn.aged) & ~logical(bn.other_temperature) & ~unc & logical(bn.pass_capacity);
    assessed = counted & bn.duration_s >= 60;
    passes = bn.rmse_mv <= crit.rmse_mv & bn.max_abs_mv <= crit.max_abs_mv;
    cov = struct();
    bins = struct();
    for st = stages
        m = zeros(0, 4);
        c = 0;
        for b = 1:10
            a = assessed & bn.stage == st & bn.bin == b;
            if any(a) && all(passes(a))
                lo = min([bn.c_rate_min(a); 0]);
                hi = max([bn.c_rate_max(a); 0]);
                m(end + 1, :) = [(b - 1) / 10, b / 10, lo, hi]; %#ok<AGROW>
                c = c + 0.1 * (hi - lo);
            end
        end
        cov.(st) = c;
        bins.(st) = m;
    end
    plant = stages(2:end);
    cand = plant(arrayfun(@(s) ~isempty(bins.(s)), plant));
    if ~isempty(cand)
        cv = arrayfun(@(s) cov.(s), cand);
        tied = cand(cv >= max(cv) - 1e-12);
        shipped = tied(1);                    % stages are in increasing number: the lowest wins
        empty = false;
    else
        hp = h1_pass(h1_pass ~= "S0");
        num = str2double(extractAfter(hp, 1));
        [~, k] = min(num);
        shipped = hp(k);
        empty = true;
    end
    ref(end + 1) = struct("name", names(q), "counted", sort(cset), "shipped", shipped, "empty", empty, "coverage", cov, "bins", bins); %#ok<AGROW>
end
end
