% Self-validation of the identification pipeline on synthetic cells with known parameters.
%   Part A: unit tests of the strict per-bin validity map (derive_validity_map, rule 2) and of
%           the shipped-stage rule (select_shipped_stage, rule 3) on synthetic metric tables.
%   Part B: one-RC synthetic truth. Generates the same kinds of records the Imperial M50T data
%           provides (C/10 discharge and charge, 25-pulse GITT with relaxation, a
%           drive-cycle-like hold-out), runs the S0..S7 study and checks that the error falls
%           with every stage and that S3 recovers the truth.
%   Part C: two-RC synthetic truth (generated with ecm_simulate, n_rc = 2): S5 must recover
%           R1, R2, tau1, tau2 within 10 % over SOC 0.1..0.9 and pass on both hold-outs.
%   Part D: two-RC truth + one-state hysteresis (Simscape oneStateModel, instantaneous term
%           0): S6 (fit_hysteresis on the C/10 discharge, h0 = +1, and the C/10 charge,
%           h0 = -1) must recover the rate within 25 % and Mmax within 3 mV over SOC
%           0.1..0.9, and beat S5 on a charge hold-out that starts after a discharge.
%   S7 (added 2026-11-30: the structure of S5 by the RC rule tau_pulse and the OCV rule rest)
%   is in every one of these studies, with expectations that follow from its two rules:
%   Part B (one pair faster than the pulse, no hysteresis): S7 passes and its OCV table is
%   closer to the true OCV than the pseudo-OCV of S5. Part C (slow pair beyond the pulse):
%   S7 puts tau2 at the pulse duration and under-reads the slow pair; it still meets the
%   criteria there; whether it beats S5 is reported, not asserted. Part D: S7 has no
%   hysteresis, so S6 beats it on the charge hold-out. Without S5 there is no S7.
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_synthetic.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));

% ======================================================================================
% Part A: derive_validity_map and select_shipped_stage on synthetic metric tables
% ======================================================================================
crit = struct("rmse_mv", 20, "max_abs_mv", 50, "capacity_pct", 3);
mk_h = @(id, aged, other, unc) struct("id", id, "label", "synthetic " + id, "aged", aged, "other_temperature", other, "cell_type_uncertain", unc);
H = [mk_h("H1", false, false, false), mk_h("H2", false, false, false), mk_h("H3", true, false, false), ...
     mk_h("H4", false, false, true), mk_h("H5", false, false, false), mk_h("H6", false, true, false)];
% per (hold-out, bin): [duration_s rmse_mv max_abs_mv c_rate_min c_rate_max]; rows = bins 1..10, NaN = no samples
none = repmat([0 NaN NaN NaN NaN], 10, 1);
B = repmat({none}, 1, numel(H));
B{1}(1, :) = [30 80 120 -1.0 0.0];      % H1 bin [0, 0.1): fails but < 60 s -> ignored
B{2}(1, :) = [120 10 30 -0.8 -0.2];     % H2 bin [0, 0.1): passes -> bin validated by H2 alone
B{1}(2, :) = [300 12 30 -1.2 0.4];      % H1 bin [0.1, 0.2): passes
B{2}(2, :) = [300 15 60 -0.5 -0.1];     % H2 bin [0.1, 0.2): max 60 mV > 50 -> bin NOT validated
B{1}(3, :) = [600 8 20 -1.3 0.5];       % H1 bin [0.2, 0.3): passes
B{2}(3, :) = [600 9 25 -0.6 0.0];       % H2 bin [0.2, 0.3): passes
B{3}(3, :) = [600 40 90 -2.0 1.0];      % H3 (aged) fails -> ignored
B{4}(3, :) = [600 40 90 -3.0 1.0];      % H4 (cell type uncertain) fails -> ignored
B{6}(3, :) = [600 40 90 -3.0 2.0];      % H6 (other temperature) fails -> ignored
B{1}(4, :) = [59.9 5 10 -1 0];          % bin [0.3, 0.4): only < 60 s -> no evidence
B{1}(5, :) = [400 10 20 0.1 0.3];       % H1 bin [0.4, 0.5): charge only, passes -> lo extended to 0
B{5}(5, :) = [400 60 99 -1 0];          % H5 fails here but its capacity criterion fails -> not counted
mk_bins = @(M) struct("bin", num2cell(1:10), "soc_lo", num2cell((0:9) / 10), "soc_hi", num2cell((1:10) / 10), ...
    "duration_s", num2cell(M(:, 1)'), "n_samples", num2cell(M(:, 1)'), "rmse_mv", num2cell(M(:, 2)'), ...
    "max_abs_mv", num2cell(M(:, 3)'), "c_rate_min", num2cell(M(:, 4)'), "c_rate_max", num2cell(M(:, 5)'));
mk_stage = @(name, Bs, capok) struct("stage", name, "holdouts", struct("id", {H.id}, ...
    "pass_capacity", num2cell(capok), "capacity_applicable", num2cell(true(1, numel(H))), ...
    "capacity_error_pct", num2cell(1 + 4 * ~capok), "bins", cellfun(mk_bins, Bs, "UniformOutput", false)));
capok = [true true true true false true];
all_fail = repmat({repmat([600 30 70 -1 0], 10, 1)}, 1, numel(H));
syn = struct("criteria", crit, "holdouts", H, "stages", [mk_stage("S3", B, capok), mk_stage("S4", all_fail, capok)]);

vm = bms_engine.ident.derive_validity_map(syn, "S3");
lo = [vm.map.soc_lo];
assert(isequal(round(10 * lo), [0 2 4]), "validity map bins %s, expected [0 0.2 0.4]", mat2str(lo));
assert(~vm.bins(2).validated && vm.bins(2).n_failing == 1 && vm.bins(2).failing == "H2", "bin [0.1, 0.2) must fail on H2");
assert(contains(vm.basis, "H2 SOC [0.1, 0.2)"), "basis must name the failing counted pair H2 SOC [0.1, 0.2)");
assert(vm.map(1).n_counted == 1 && vm.map(1).holdouts == "H2" && abs(vm.map(1).c_rate_lo + 0.8) < 1e-12 && vm.map(1).c_rate_hi == 0, ...
    "bin [0, 0.1): < 60 s of H1 must be ignored, C-rate -0.8..0 (charge limit 0)");
assert(vm.map(2).n_counted == 2 && isequal(sort(vm.map(2).holdouts), ["H1", "H2"]) && abs(vm.map(2).c_rate_lo + 1.3) < 1e-12 && abs(vm.map(2).c_rate_hi - 0.5) < 1e-12, ...
    "bin [0.2, 0.3): aged / uncertain / other-temperature hold-outs must be ignored");
assert(vm.map(3).c_rate_lo == 0 && abs(vm.map(3).c_rate_hi - 0.3) < 1e-12, "bin [0.4, 0.5): charge-only bin must extend to 0");
assert(~vm.bins(4).validated && vm.bins(4).n_assessed == 0, "bin [0.3, 0.4): 59.9 s must not count as evidence");
assert(abs(vm.coverage - 0.1 * (0.8 + 1.8 + 0.3)) < 1e-12, "coverage %.6f", vm.coverage);
assert(~vm.empty && vm.rule == "strict-per-bin v2", "map must not be empty and carry the rule name");
assert(isequal(sort([vm.excluded.holdout]), ["H3", "H4", "H5", "H6"]), "excluded hold-outs %s", strjoin([vm.excluded.holdout], ","));
vm4 = bms_engine.ident.derive_validity_map(syn, "S4");
assert(vm4.empty && isempty(vm4.map) && vm4.coverage == 0 && contains(vm4.basis, "EMPTY"), "S4: every counted pair fails -> empty map");

mk_map = @(stage, cov) struct("stage", stage, "empty", cov == 0, "coverage", cov, ...
    "map", repmat(struct("soc_lo", 0.2, "soc_hi", 0.3, "c_rate_lo", -1, "c_rate_hi", 0, "n_counted", 1, "holdouts", "H1"), 1, double(cov > 0)));
d1 = bms_engine.ident.select_shipped_stage([mk_map("S3", 0.29), mk_map("S4", 0), mk_map("S5", 0.29)], ["S3", "S5"]);
assert(d1.stage == "S3" && ~d1.validity_empty && contains(d1.basis, "tied"), "tie must go to the lower stage number");
d2 = bms_engine.ident.select_shipped_stage({mk_map("S5", 0.31), mk_map("S3", 0.29)}, "S3");
assert(d2.stage == "S5" && d2.coverage_by_stage.S5 == 0.31, "largest coverage must win");
% basis wording: the shipped stage's coverage and bins, the runner-up outside the tie group,
% with enough decimals to tell them apart (S5 / S6 of 2026-11-02 differ by 9.5e-07)
assert(d2.basis == "S5 has the largest validated coverage, 0.3100 (1 validated bin); next S3 0.2900 (1 validated bin), 0.02 lower", ...
    "basis wording: %s", d2.basis);
assert(d1.basis == "S3 has the largest validated coverage, 0.2900 (1 validated bin); tied with S5, the lower stage number wins", ...
    "tie basis wording: %s", d1.basis);
d5 = bms_engine.ident.select_shipped_stage([mk_map("S5", 0.20066968048153058), mk_map("S6", 0.20066873398486207)], ["S3", "S5"]);
assert(d5.stage == "S5" && d5.basis == "S5 has the largest validated coverage, 0.200670 (1 validated bin); next S6 0.200669 (1 validated bin), 9.5e-07 lower", ...
    "close coverages must print with the decimals that tell them apart: %s", d5.basis);
d6 = bms_engine.ident.select_shipped_stage([mk_map("S3", 0.29), mk_map("S4", 0)], "S3");
assert(d6.basis == "S3 has the largest validated coverage, 0.2900 (1 validated bin); no other stage validates a SOC bin", ...
    "single-candidate basis wording: %s", d6.basis);
d3 = bms_engine.ident.select_shipped_stage([mk_map("S3", 0), mk_map("S4", 0), mk_map("S5", 0)], ["S5", "S3"]);
assert(d3.stage == "S3" && d3.validity_empty, "fallback: first stage passing H1, validity empty");
d4 = bms_engine.ident.select_shipped_stage([mk_map("S3", 0), mk_map("S4", 0)], string.empty(1, 0));
assert(d4.stage == "" && d4.validity_empty, "no map and no H1 pass: nothing shipped");
% shipped_stage.json contract: {stage, coverage_by_stage, rule, ...} and NO creation time, so
% the same maps give the same bytes (engine/plant files are reproducible); written twice to two
% temporary files, never to engine/plant
tmp = string(tempname) + ".json";
tmp2 = string(tempname) + ".json";
bms_engine.ident.select_shipped_stage([mk_map("S3", 0.29), mk_map("S5", 0.1)], "S3", OutFile = tmp);
bms_engine.ident.select_shipped_stage([mk_map("S3", 0.29), mk_map("S5", 0.1)], "S3", OutFile = tmp2);
js = jsondecode(fileread(tmp));
assert(js.stage == "S3" && isfield(js, "coverage_by_stage") && isfield(js, "rule") && ~isfield(js, "created_utc"), ...
    "shipped_stage.json contract: stage, coverage_by_stage, rule, and no created_utc");
assert(bms_engine.sha256_files(tmp) == bms_engine.sha256_files(tmp2), "select_shipped_stage must write the same bytes for the same maps");
delete(tmp);
delete(tmp2);
fprintf("Part A: derive_validity_map / select_shipped_stage unit tests PASS\n");

% ======================================================================================
% Part B: one-RC synthetic truth
% ======================================================================================
rng(42, "twister");
truth = struct("capacity_ah", 4.85, "soc_bp", linspace(0, 1, 21), "has_rc", true);
truth.ocv_v = 2.50 + 1.70 * truth.soc_bp.^0.35 .* (0.75 + 0.25 * truth.soc_bp);   % concave OCV, 2.50..4.20 V
truth.ocv_v = 2.50 + (4.20 - 2.50) * (truth.ocv_v - truth.ocv_v(1)) / (truth.ocv_v(end) - truth.ocv_v(1));
truth.r0_ohm = 0.026 + 0.010 * (1 - truth.soc_bp).^2;                                % 26..36 mOhm
truth.r1_ohm = 0.012 + 0.006 * (1 - truth.soc_bp);
truth.tau1_s = 60 + 40 * truth.soc_bp;
noise_mv = 0.3;
[data, holdouts, th, ih, vh, t2, i2, v2] = synthetic_records(truth, noise_mv);

out_dir = fullfile(repo, "runs", "ident_synthetic");
study = bms_engine.ident.identification_study(data, holdouts, out_dir, Label = "synthetic M50T-like cell");
names = string({study.stages.stage});
disp(struct2table(rmfield(study.stages, "holdouts")));
disp(struct2table(rmfield(study.stages(4).holdouts, ["regions", "bins"])));
% ---- multi-hold-out contract: primary metrics = holdouts(1), every stage scored on every hold-out
assert(numel(study.holdouts) == 2 && study.holdouts(1).label == "wltp_like" && study.holdouts(2).label == "cc_0p5c", "study.holdouts must list both hold-outs");
assert(study.holdout.label == "wltp_like" && study.holdout.n_samples == numel(th), "study.holdout must be the primary hold-out");
for k = 1:numel(study.stages)
    hk = study.stages(k).holdouts;
    assert(numel(hk) == 2, "stage %s: expected 2 hold-out entries, got %d", study.stages(k).stage, numel(hk));
    assert(hk(1).rmse_mv == study.stages(k).rmse_mv && hk(1).pass == study.stages(k).pass, "stage %s: primary metrics must equal holdouts(1)", study.stages(k).stage);
    assert(hk(2).n_samples == numel(t2), "stage %s: second hold-out sample count", study.stages(k).stage);
    assert(numel(hk(1).bins) == 10, "stage %s: 10 SOC bins expected", study.stages(k).stage);
end
assert(study.stages(4).holdouts(2).pass, "S3 must also pass on the 0.5C constant-current hold-out (RMSE %.2f mV)", study.stages(4).holdouts(2).rmse_mv);
assert(isfile(fullfile(out_dir, "study_overlay.png")) && isfile(fullfile(out_dir, "study_overlay_2.png")), "one overlay plot per hold-out expected");
hl = readtable(fullfile(out_dir, "study_holdouts.csv"), "TextType", "string");
assert(height(hl) == 2 * numel(study.stages) && all(ismember(["stage", "holdout", "rmse_mv", "pass"], hl.Properties.VariableNames)), "study_holdouts.csv long format");
bn = readtable(fullfile(out_dir, "study_bins.csv"), "TextType", "string");
assert(height(bn) == 10 * 2 * numel(study.stages) && all(ismember(["stage", "holdout_id", "soc_lo", "duration_s", "rmse_mv", "max_abs_mv", "c_rate_min", "pass", "cell_type_uncertain"], bn.Properties.VariableNames)), ...
    "study_bins.csv: 10 bins x 2 hold-outs x stages");
sj = jsondecode(fileread(fullfile(out_dir, "study.json")));
assert(numel(sj.holdouts) == 2 && numel(sj.stages(4).holdouts) == 2, "study.json must carry holdouts and stages[].holdouts arrays");
rmse = [study.stages.rmse_mv];
assert(isequal(names, ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7"]), "expected stages S0..S7, got %s", strjoin(names, ","));
mx6 = max(study.hysteresis.max_v);
fprintf("Part B: S6 on a truth without hysteresis: Mmax <= %.2f mV, rate %.3g, RMSE on H1 %.2f mV\n", 1e3 * mx6, study.hysteresis.rate, rmse(7));
assert(study.stages(7).pass, "S6 on a truth without hysteresis must still pass (RMSE %.2f mV)", rmse(7));
assert(rmse(2) < rmse(1), "S1 (C/10 OCV) must improve on the datasheet baseline");
assert(rmse(3) <= rmse(2) + 2, "S2 (R0 table) must not regress on S1 by more than 2 mV");
assert(rmse(4) < rmse(3), "S3 (RC pair) must improve on S2");
assert(rmse(4) < 5, "S3 RMSE %.2f mV too large for a noise-free synthetic cell", rmse(4));
assert(study.stages(4).pass, "S3 must pass the acceptance criteria");
assert(study.stages(6).pass && rmse(6) < 5, "S5 (two pairs on a one-pair truth) must still pass (RMSE %.2f mV)", rmse(6));
assert(~study.stages(1).pass, "S0 (datasheet only) must not pass");
p3 = jsondecode(fileread(fullfile(out_dir, "m50t_s3.json")));
% Simscape Battery contract: strictly increasing breakpoints, tables numel(soc_bp) x numel(temp_bp_k)
assert(numel(p3.temp_bp_k) >= 2 && all(diff(p3.temp_bp_k) > 0) && all(diff(p3.soc_bp) > 0), "m50t_s3.json breakpoints must be strictly increasing");
assert(isequal(size(p3.ocv_v), [numel(p3.soc_bp), numel(p3.temp_bp_k)]) && isequal(size(p3.r0_ohm), size(p3.ocv_v)), "m50t_s3.json tables must be N x M");
grid_expected = [0:0.025:0.2, 0.25:0.05:1];
assert(numel(p3.soc_bp) == numel(grid_expected) && max(abs(p3.soc_bp(:)' - grid_expected)) < 1e-12, "SOC breakpoints must be refined below 0.2");
assert(p3.n_rc == 1 && isequal(size(p3.r_rc_ohm), [1, numel(p3.soc_bp)]) && max(abs(p3.r_rc_ohm(:) - p3.r1_ohm(:))) == 0, "S3 plant file v2: n_rc 1, r_rc_ohm 1 x N equal to r1_ohm");
r0_err = max(abs(interp1(p3.soc_bp, p3.r0_ohm(:, 1), truth.soc_bp(3:end-2)) ./ truth.r0_ohm(3:end-2) - 1));
fprintf("S3 R0(SOC) recovered within %.1f %% (SOC 0.1..0.9); first passing stage %s\n", 100 * r0_err, study.first_stage_passing);
assert(r0_err < 0.05, "R0 recovery error %.1f %% > 5 %%", 100 * r0_err);
% RC pair (method corrections 2026-11-02: saturation factor 1 / (1 - exp(-Tp / tau1)) and
% R1 / tau1 at the relaxation SOC): the truth must be recovered within 5 % (R1) and 10 % (tau1)
in_core = truth.soc_bp >= 0.1 - 1e-9 & truth.soc_bp <= 0.9 + 1e-9;
r1_err = max(abs(interp1(p3.soc_bp, p3.r1_ohm, truth.soc_bp(in_core)) ./ truth.r1_ohm(in_core) - 1));
tau_err = max(abs(interp1(p3.soc_bp, p3.tau1_s, truth.soc_bp(in_core)) ./ truth.tau1_s(in_core) - 1));
fprintf("S3 R1(SOC) recovered within %.2f %%, tau1(SOC) within %.2f %% (SOC 0.1..0.9); saturation factor %.3f..%.3f, capacity of the SOC axis %.4f Ah (%s)\n", ...
    100 * r1_err, 100 * tau_err, study.pulse_fit.sat_factor_min, study.pulse_fit.sat_factor_max, study.pulse_fit.capacity_ah, study.pulse_fit.capacity_source);
assert(r1_err < 0.05, "R1 recovery error %.2f %% > 5 %%", 100 * r1_err);
assert(tau_err < 0.10, "tau1 recovery error %.2f %% > 10 %%", 100 * tau_err);
% ---- S7 (added 2026-11-30): the structure and the records of S5 by the RC rule tau_pulse and
% the OCV rule rest. This truth has ONE pair with tau1 60..100 s, shorter than the pulse of
% 288 s, and no hysteresis, so nothing in it is out of reach of the two rules: the bounded
% second pair is not needed (its resistance may come out 0 and is then written as 1e-7 Ohm),
% and a voltage rested for 3600 s IS the OCV. S7 must therefore pass, and its OCV table must
% be closer to the true OCV than the pseudo-OCV of S5 (one constant for a steady-state
% resistance R0 + R1 that changes with SOC, 38..54 mOhm here: up to about 4 mV at C/10).
% The limit of 1.5 mV for S7: the anchors are rested voltages (noise of a 60 s mean: 0.04 mV),
% between them the table carries the noise of the C/10 samples (0.3 mV, five sigma).
q7 = study.s7;
st7 = study.stages(8);
p5b = jsondecode(fileread(fullfile(out_dir, "m50t_s5.json")));
p7 = jsondecode(fileread(fullfile(out_dir, "m50t_s7.json")));
sc_b = truth.soc_bp(in_core);
ocv_err7 = 1e3 * (interp1(p7.soc_bp, p7.ocv_v(:, 1), sc_b) - truth.ocv_v(in_core));
ocv_err5 = 1e3 * (interp1(p5b.soc_bp, p5b.ocv_v(:, 1), sc_b) - truth.ocv_v(in_core));
fprintf("Part B: S7 on the one-pair truth: RMSE %.2f / %.2f mV, max %.2f / %.2f mV (S5 %.2f / %.2f mV, S3 %.2f / %.2f mV; wltp_like / cc_0p5c); tau2 %.0f..%.0f s against pulses of %.0f..%.0f s (%d of %d at the pulse), R2 %.2f..%.2f mOhm, %d table values written as 1e-7 Ohm; D %+.2f..%+.2f mV at %d anchors; OCV table against the truth over SOC 0.1..0.9: S7 %+.2f..%+.2f mV, S5 %+.2f..%+.2f mV\n", ...
    st7.holdouts(1).rmse_mv, st7.holdouts(2).rmse_mv, st7.holdouts(1).max_abs_mv, st7.holdouts(2).max_abs_mv, study.stages(6).holdouts(1).rmse_mv, study.stages(6).holdouts(2).rmse_mv, ...
    study.stages(4).holdouts(1).rmse_mv, study.stages(4).holdouts(2).rmse_mv, q7.tau2_range_s, min(q7.duration_s(q7.used)), max(q7.duration_s(q7.used)), ...
    q7.n_tau2_at_pulse, q7.n_used, 1e3 * q7.r2_range_ohm, q7.tables.n_r_floored, 1e3 * q7.d_range_v, q7.n_anchors, min(ocv_err7), max(ocv_err7), min(ocv_err5), max(ocv_err5));
assert(string(p7.stage) == "S7" && p7.n_rc == 2 && isequal(size(p7.r_rc_ohm), [2, numel(p7.soc_bp)]) && ~isfield(p7, "hysteresis") && ...
    p7.capacity_ah == p5b.capacity_ah && isequal(p7.soc_bp, p5b.soc_bp) && isequal(p7.r0_ohm, p5b.r0_ohm) && all(diff(p7.ocv_v(:, 1)) > 0) && ...
    all(p7.r_rc_ohm(:) > 0) && all(p7.tau_rc_s(:) > 0), "S7 plant file: n_rc 2, no hysteresis, the capacity / SOC grid / R0 of S5, positive RC tables, OCV increasing");
assert(q7.rc_rule == "tau_pulse" && q7.ocv_rule == "rest" && all(q7.tau_s(2, q7.used) <= q7.duration_s(q7.used) * (1 + 1e-12)) && ...
    all(q7.tau_s(2, q7.used) > 3 * q7.tau_s(1, q7.used) * (1 - 1e-9)) && q7.n_anchors == q7.n_used + 1 && abs(q7.anchors.soc(end) - 1) < 1e-12, ...
    "S7: tau2 within the pulse and above 3 tau1 on every used pulse; one anchor per used rest and one at SOC 1");
assert(st7.pass && all([st7.holdouts.pass]) && max([st7.holdouts.rmse_mv]) < 5, "S7 on a one-pair truth without hysteresis must pass both hold-outs (RMSE %.2f / %.2f mV)", ...
    st7.holdouts(1).rmse_mv, st7.holdouts(2).rmse_mv);
assert(max(abs(ocv_err7)) < 1.5 && max(abs(ocv_err7)) < max(abs(ocv_err5)), ...
    "S7 OCV table: %.2f mV from the true OCV over SOC 0.1..0.9 (limit 1.5 mV, and closer than the %.2f mV of S5)", max(abs(ocv_err7)), max(abs(ocv_err5)));
% short-pulse exclusion: a truncated last pulse gets no RC values but keeps its R0, and the
% RC tables are held flat below the lowest relaxation SOC of a used pulse
data_t = data;
data_t.gitt(end).duration_s = 0.5 * data_t.gitt(end).duration_s;
fpt = bms_engine.ident.fit_pulses(data_t.gitt, FitRC2 = false, CapacityAh = truth.capacity_ah);
[~, kmin] = min(fpt.soc_rc_bp);
assert(fpt.n_rc_excluded == 1 && ~fpt.rc_used(kmin) && isnan(fpt.r1_ohm(kmin)) && all(isfinite(fpt.r0_ohm)), ...
    "a pulse shorter than 90 %% of the nominal duration must not enter the RC fit (R0 kept)");
out_t = fullfile(repo, "runs", "ident_synthetic_truncated");
study_t = bms_engine.ident.identification_study(data_t, holdouts(2), out_t, Label = "synthetic, truncated last pulse", ...
    PulseFit = struct("FitRC2", false, "CapacityAh", truth.capacity_ah));
pt3 = jsondecode(fileread(fullfile(out_t, "m50t_s3.json")));
low = study_t.pulse_fit.soc_rc_lowest_used;
below = pt3.soc_bp(:)' < low;
assert(low > 0.03 && nnz(below) >= 2 && numel(unique(pt3.r1_ohm(below))) == 1 && numel(unique(pt3.tau1_s(below))) == 1, ...
    "RC values below the lowest used relaxation SOC %.4f must be held flat", low);
assert(~any(string({study_t.stages.stage}) == "S5"), "FitRC2 = false must skip S5");
assert(~any(string({study_t.stages.stage}) == "S7") && ~isfield(study_t.s7, "stage"), "without S5 (no two-pair fit) there is no S7 either");
fprintf("flat hold below SOC %.4f: R1 %.2f mOhm on %d breakpoints\n", low, 1e3 * pt3.r1_ohm(1), nnz(below));
% region metrics and the capacity / empty-window contract of validate_ecm
assert(isfile(fullfile(out_dir, "study_regions.csv")), "study_regions.csv missing");
rg = readtable(fullfile(out_dir, "study_regions.csv"), "TextType", "string");
assert(height(rg) == 3 * 2 * numel(study.stages) && all(ismember(["bottom", "core", "top"], unique(rg.region))), "study_regions.csv: 3 regions x 2 hold-outs x stages");
core3 = study.stages(4).holdouts(1).regions(2);
assert(core3.region == "core" && abs(core3.rmse_mv - study.stages(4).rmse_mv) < 1e-9, "core region metrics must equal the window metrics");
m_fit = bms_engine.ident.validate_ecm(truth, struct("t", th, "i", ih, "v", vh, "soc0", 0.90, "capacity_ah", truth.capacity_ah, ...
    "capacity_ref_is_fit", true, "capacity_ref_source", "test"));
assert(isnan(m_fit.capacity_error_pct) && ~m_fit.capacity_applicable && m_fit.pass_capacity, "capacity error must be n/a when the reference is the fitting capacity");
m_empty = bms_engine.ident.validate_ecm(truth, struct("t", t2, "i", 0 * i2, "v", v2, "soc0", 0.97));
assert(m_empty.window_empty && isnan(m_empty.rmse_mv) && isnan(m_empty.max_abs_mv) && ~m_empty.pass, "empty SOC window must give NaN metrics and no pass");
assert(sum([m_fit.bins.n_samples]) == numel(th), "every sample must fall in exactly one SOC bin");
env_syn = bms_engine.ident.derive_envelope(study, "S3");
assert(~env_syn.empty && env_syn.core_included && env_syn.current_c_rate(1) <= 0 && env_syn.current_c_rate(2) >= 0, "synthetic S3 envelope must include the core and 0 C");
vm_syn = bms_engine.ident.derive_validity_map(study, "S3");
assert(~vm_syn.empty && vm_syn.coverage > 0, "synthetic S3 validity map must validate bins");
fprintf("Part B: S3 map validates %d bins, coverage %.4f\n", numel(vm_syn.map), vm_syn.coverage);

% ======================================================================================
% Part C: two-RC synthetic truth (ecm_simulate n_rc = 2)
% ======================================================================================
probe = struct("capacity_ah", 1, "soc_bp", [0 1], "ocv_v", [3 4], "r0_ohm", [0 0], "n_rc", 2, ...
    "r_rc_ohm", [0 0; 0.01 0.01], "tau_rc_s", [1 1; 10 10]);
vp = bms_engine.ident.ecm_simulate(probe, (0:1:20)', -ones(21, 1), 0.5);
supports2 = abs(vp(end) - bms_engine.ident.ecm_simulate(rmfield(setfield(probe, "n_rc", 0), ["r_rc_ohm", "tau_rc_s"]), (0:1:20)', -ones(21, 1), 0.5)) > 1e-3; %#ok<SFLD>
supports2 = supports2(end);
if ~supports2
    fprintf("Part C SKIPPED: ecm_simulate does not support n_rc = 2 yet\n");
else
    rng(7, "twister");
    truth2 = rmfield(truth, ["r1_ohm", "tau1_s"]);
    truth2.n_rc = 2;
    truth2.r_rc_ohm = [0.010 + 0.004 * (1 - truth.soc_bp); 0.008 + 0.006 * (1 - truth.soc_bp)];   % R1 10..14, R2 8..14 mOhm
    truth2.tau_rc_s = [40 + 30 * truth.soc_bp; 700 + 300 * truth.soc_bp];                          % tau1 40..70 s, tau2 700..1000 s
    [data2, holdouts2] = synthetic_records(truth2, noise_mv);
    out2 = fullfile(repo, "runs", "ident_synthetic_2rc");
    study2 = bms_engine.ident.identification_study(data2, holdouts2, out2, Label = "synthetic two-RC cell");
    disp(struct2table(rmfield(study2.stages, "holdouts")));
    p5 = jsondecode(fileread(fullfile(out2, "m50t_s5.json")));
    assert(p5.n_rc == 2 && isequal(size(p5.r_rc_ohm), [2, numel(p5.soc_bp)]) && isequal(size(p5.tau_rc_s), [2, numel(p5.soc_bp)]), ...
        "S5 plant file v2: n_rc 2, r_rc_ohm / tau_rc_s 2 x N");
    sc = truth.soc_bp(in_core);
    errs = zeros(1, 4);
    lbl = ["R1", "R2", "tau1", "tau2"];
    tabs = {p5.r_rc_ohm(1, :), p5.r_rc_ohm(2, :), p5.tau_rc_s(1, :), p5.tau_rc_s(2, :)};
    tru = {truth2.r_rc_ohm(1, in_core), truth2.r_rc_ohm(2, in_core), truth2.tau_rc_s(1, in_core), truth2.tau_rc_s(2, in_core)};
    for q = 1:4
        errs(q) = max(abs(interp1(p5.soc_bp, tabs{q}, sc) ./ tru{q} - 1));
    end
    fprintf("S5 two-RC recovery (SOC 0.1..0.9): R1 %.2f %%, R2 %.2f %%, tau1 %.2f %%, tau2 %.2f %%; relaxation fit RMSE %.3f..%.3f mV\n", ...
        100 * errs, study2.pulse_fit.two_rc_rmse_range_mv);
    for q = 1:4
        assert(errs(q) < 0.10, "S5 %s recovery error %.2f %% > 10 %%", lbl(q), 100 * errs(q));
    end
    s5 = study2.stages(string({study2.stages.stage}) == "S5");
    s3 = study2.stages(string({study2.stages.stage}) == "S3");
    assert(s5.pass && all([s5.holdouts.pass]), "S5 must pass both hold-outs of the two-RC truth");
    assert(s5.holdouts(2).rmse_mv < s3.holdouts(2).rmse_mv, "S5 must beat S3 on the sustained 0.5C hold-out of a two-RC truth (%.2f vs %.2f mV)", ...
        s5.holdouts(2).rmse_mv, s3.holdouts(2).rmse_mv);
    fprintf("Part C: S5 RMSE %.2f / %.2f mV, S3 %.2f / %.2f mV (wltp_like / cc_0p5c)\n", s5.holdouts(1).rmse_mv, s5.holdouts(2).rmse_mv, ...
        s3.holdouts(1).rmse_mv, s3.holdouts(2).rmse_mv);
    % ---- S7 on the two-RC truth whose slow pair (700..1000 s) is slower than the pulse (288 s).
    % Honest expectations: by its RC rule S7 cannot return a time constant longer than the
    % pulse, so it puts tau2 at the pulse duration on every pulse and UNDER-READS the slow
    % pair (R2 below the truth). This truth is exactly the model of S5, which recovers it;
    % nothing here says that S7 beats S5, and on the sustained 0.5C hold-out it does not.
    % What is asserted: the under-reading itself, and that S7 still meets the criteria on
    % these two hold-outs (the whole slow pair is worth R2 |i| = 14 mOhm x 2.4 A = 34 mV at
    % most at 0.5C, and S7 keeps most of it; its largest errors are printed).
    s7c = study2.stages(string({study2.stages.stage}) == "S7");
    q7c = study2.s7;
    p7c = jsondecode(fileread(fullfile(out2, "m50t_s7.json")));
    r2_ratio = interp1(p7c.soc_bp, p7c.r_rc_ohm(2, :), sc) ./ truth2.r_rc_ohm(2, in_core);
    fprintf("Part C: S7 RMSE %.2f / %.2f mV, max %.2f / %.2f mV (wltp_like / cc_0p5c); tau2 %.0f..%.0f s against pulses of %.0f..%.0f s (%d of %d at the pulse; truth 700..1000 s), R2 %.2f..%.2f of the truth, relaxation fit RMSE %.2f..%.2f mV; D %+.2f..%+.2f mV at %d anchors\n", ...
        s7c.holdouts(1).rmse_mv, s7c.holdouts(2).rmse_mv, s7c.holdouts(1).max_abs_mv, s7c.holdouts(2).max_abs_mv, q7c.tau2_range_s, min(q7c.duration_s(q7c.used)), max(q7c.duration_s(q7c.used)), ...
        q7c.n_tau2_at_pulse, q7c.n_used, min(r2_ratio), max(r2_ratio), q7c.relax_rmse_range_mv, 1e3 * q7c.d_range_v, q7c.n_anchors);
    assert(p7c.n_rc == 2 && ~isfield(p7c, "hysteresis") && q7c.n_tau2_at_pulse == q7c.n_used && ...
        all(p7c.tau_rc_s(2, :) <= max(q7c.duration_s(q7c.used)) * (1 + 1e-12)) && all(p7c.tau_rc_s(2, :) < min(truth2.tau_rc_s(2, :))), ...
        "S7 on a slow pair beyond the pulse: tau2 must sit at the pulse duration on every used pulse, below the true 700..1000 s");
    assert(max(r2_ratio) < 1, "S7 on a slow pair beyond the pulse under-reads its resistance (R2 %.2f..%.2f of the truth over SOC 0.1..0.9)", min(r2_ratio), max(r2_ratio));
    assert(s7c.pass && all([s7c.holdouts.pass]), "S7 must still meet the criteria on both hold-outs of the two-RC truth (RMSE %.2f / %.2f mV)", ...
        s7c.holdouts(1).rmse_mv, s7c.holdouts(2).rmse_mv);
    fprintf("Part C: S7 against S5 on the sustained 0.5C hold-out: %.2f mV against %.2f mV (reported, not asserted either way)\n", ...
        s7c.holdouts(2).rmse_mv, s5.holdouts(2).rmse_mv);
end
% ======================================================================================
% Part D: two-RC truth + one-state hysteresis
% ======================================================================================
rng(11, "twister");
truth3 = truth2;
truth3.hysteresis = struct("model", "oneStateModel", "max_v", 0.012 + 0.010 * (1 - truth.soc_bp), "instantaneous_v", 0, "rate", 60, "initial_state", 1);
[data3, holdouts3, ~, ~, ~, ~, ~, ~, hchg] = synthetic_records(truth3, noise_mv);
out3 = fullfile(repo, "runs", "ident_synthetic_hyst");
study3 = bms_engine.ident.identification_study(data3, [holdouts3, hchg], out3, Label = "synthetic two-RC + hysteresis cell");
disp(struct2table(rmfield(study3.stages, "holdouts")));
hy3 = study3.hysteresis;
in_c = truth.soc_bp >= 0.1 & truth.soc_bp <= 0.9;
mx_err = max(abs(interp1(hy3.max_knots_soc, hy3.max_knots_v, truth.soc_bp(in_c)) - truth3.hysteresis.max_v(in_c)));
rate_err = hy3.rate / truth3.hysteresis.rate - 1;
p6 = jsondecode(fileread(fullfile(out3, "m50t_s6.json")));
assert(isfield(p6, "hysteresis") && string(p6.hysteresis.model) == "oneStateModel" && p6.hysteresis.instantaneous_v == 0 && numel(p6.hysteresis.max_v) == numel(p6.soc_bp), ...
    "S6 plant file: hysteresis {oneStateModel, max_v 1xN, instantaneous_v 0}");
s5h = study3.stages(string({study3.stages.stage}) == "S5");
s6h = study3.stages(string({study3.stages.stage}) == "S6");
fprintf("Part D: rate %.2f (truth %.0f, %+.1f %%), Mmax error <= %.2f mV (SOC 0.1..0.9); charge hold-out RMSE S5 %.2f mV, S6 %.2f mV\n", ...
    hy3.rate, truth3.hysteresis.rate, 100 * rate_err, 1e3 * mx_err, s5h.holdouts(3).rmse_mv, s6h.holdouts(3).rmse_mv);
assert(abs(rate_err) < 0.25, "S6 rate %.2f vs truth %.0f", hy3.rate, truth3.hysteresis.rate);
assert(mx_err < 3e-3, "S6 Mmax error %.2f mV > 3 mV", 1e3 * mx_err);
assert(s6h.pass && all([s6h.holdouts.pass]), "S6 must pass every hold-out of the hysteresis truth");
assert(s6h.holdouts(3).rmse_mv < s5h.holdouts(3).rmse_mv, "S6 must beat S5 on the charge hold-out");
% ---- S7 on the hysteresis truth: it has no hysteresis model and does not build on S6. Its
% anchors are voltages rested after DISCHARGE pulses, so its OCV table lies on the discharge
% side of the loop (Mmax 12..22 mV here); on a charge that follows a discharge it is off by
% about twice that, which only a hysteresis model (S6) can follow.
s7h = study3.stages(string({study3.stages.stage}) == "S7");
p7d = jsondecode(fileread(fullfile(out3, "m50t_s7.json")));
fprintf("Part D: S7 (no hysteresis) RMSE %.2f / %.2f / %.2f mV, S5 %.2f / %.2f / %.2f mV, S6 %.2f / %.2f / %.2f mV (wltp_like / cc_0p5c / charge)\n", ...
    s7h.holdouts(1).rmse_mv, s7h.holdouts(2).rmse_mv, s7h.holdouts(3).rmse_mv, s5h.holdouts(1).rmse_mv, s5h.holdouts(2).rmse_mv, s5h.holdouts(3).rmse_mv, ...
    s6h.holdouts(1).rmse_mv, s6h.holdouts(2).rmse_mv, s6h.holdouts(3).rmse_mv);
assert(isequal(string({study3.stages.stage}), "S" + (0:7)) && ~isfield(p7d, "hysteresis") && p7d.n_rc == 2, "the hysteresis study must hold S0..S7, and S7 has no hysteresis model");
assert(s6h.holdouts(3).rmse_mv < s7h.holdouts(3).rmse_mv, "S6 must beat S7 (no hysteresis) on the charge hold-out that starts after a discharge (%.2f against %.2f mV)", ...
    s6h.holdouts(3).rmse_mv, s7h.holdouts(3).rmse_mv);
fprintf("identification self-test PASS -> %s\n", out_dir);


function [data, holdouts, th, ih, vh, t2, i2, v2, hchg] = synthetic_records(truth, noise_mv)
% identification records (C/10 discharge and charge, 25-pulse GITT) and two hold-outs; hchg is
% a third hold-out (0.5C charge from SOC 0.3 after a discharge, h0 = -1). Hysteresis start
% states (used only when truth has a hysteresis model): +1 for the discharge records (after a
% full charge), -1 for the C/10 charge (after a discharge to the cut-off).
c10 = truth.capacity_ah / 10;
t = (0:10:10 * 3600)';
i = -c10 * ones(size(t));
[v, soc] = bms_engine.ident.ecm_simulate(truth, t, i, 1.0, 1);
keep = soc > 0;
c10_dis = struct("t", t(keep), "i", i(keep), "v", v(keep) + noise_mv * 1e-3 * randn(nnz(keep), 1));
i = c10 * ones(size(t));
[v, soc] = bms_engine.ident.ecm_simulate(truth, t, i, 0.0, -1);
keep = soc < 1;
c10_chg = struct("t", t(keep), "i", i(keep), "v", v(keep) + noise_mv * 1e-3 * randn(nnz(keep), 1));

% GITT: 25 discharge pulses of 0.5C for 4 % SOC each, then 1 h rest; sampled at 0.1 s during
% the pulse and the first 10 min of rest, 10 s afterwards. The RC states carry over from one
% pulse to the next (one continuous simulation), as in the real cell.
i_p = -0.5 * truth.capacity_ah;
dt_pulse = 0.04 * truth.capacity_ah * 3600 / abs(i_p);
tp = (0:0.1:dt_pulse)';
tr = [(0:0.1:600)'; (610:10:3600)'];
seg_t = [tp; tp(end) + tr(2:end)];
seg_i = [i_p * ones(size(tp)); zeros(numel(tr) - 1, 1)];
n_seg = numel(seg_t);
seg_len = seg_t(end) + 10;
tt = zeros(25 * n_seg, 1);
ii = zeros(25 * n_seg, 1);
for k = 1:25
    tt((k - 1) * n_seg + (1:n_seg)) = (k - 1) * seg_len + seg_t;
    ii((k - 1) * n_seg + (1:n_seg)) = seg_i;
end
tt = [-10; tt];                                    % one rested sample before the first onset
ii = [0; ii];
[vv, ss] = bms_engine.ident.ecm_simulate(truth, tt, ii, 1.0, 1);
vv = vv + noise_mv * 1e-3 * randn(size(vv));
pulses = struct([]);
for k = 1:25
    s = 1 + (k - 1) * n_seg + 1;                   % onset sample of pulse k
    e = s + numel(tp);                             % first rest sample (current held from sample k to k + 1)
    last = s + n_seg - 1;                          % last rest sample before the next onset
    p = struct("soc", ss(s), "i_pulse", i_p, "v_before", vv(s - 1), "v_step", vv(s + 1), ...
        "t_relax", tt(e:last) - tt(e), "v_relax", vv(e:last), "duration_s", tt(e) - tt(s));
    pulses = [pulses, p]; %#ok<AGROW>
end

% hold-out 1: WLTP-like random-walk discharge current, 0.1 s, from 90 % SOC, never used for fitting
th = (0:0.1:1800)';
ih = -2.0 + 1.5 * cumsum(randn(size(th))) * 0.02;
ih = max(min(ih, 2.5), -10);                               % charge regen to -2C discharge
ih = movmean(ih, 20);
[vh, ~] = bms_engine.ident.ecm_simulate(truth, th, ih, 0.90, 1);
holdout = struct("label", "wltp_like", "t", th, "i", ih, "v", vh + noise_mv * 1e-3 * randn(size(vh)), "soc0", 0.90, "capacity_ah", truth.capacity_ah, "h0", 1);
% hold-out 2 (exercises the struct-array form): 0.5C constant-current discharge, 1 s, from 95 % SOC for 1 h
t2 = (0:1:3600)';
i2 = -0.5 * truth.capacity_ah * ones(size(t2));
[v2, ~] = bms_engine.ident.ecm_simulate(truth, t2, i2, 0.95, 1);
holdout2 = struct("label", "cc_0p5c", "t", t2, "i", i2, "v", v2 + noise_mv * 1e-3 * randn(size(v2)), "soc0", 0.95, "capacity_ah", truth.capacity_ah, "h0", 1);
if nargout >= 9
    t3 = (0:1:3600)';
    i3 = 0.5 * truth.capacity_ah * ones(size(t3));
    [v3, ~] = bms_engine.ident.ecm_simulate(truth, t3, i3, 0.30, -1);
    hchg = struct("label", "cc_charge_0p5c", "t", t3, "i", i3, "v", v3 + noise_mv * 1e-3 * randn(size(v3)), "soc0", 0.30, "capacity_ah", truth.capacity_ah, "h0", -1);
end
holdouts = [holdout, holdout2];
data = struct("datasheet", struct("capacity_ah", 5.0, "v_min", 2.50, "v_max", 4.20, "r_ac_ohm", 0.025), ...
    "c10_dis", c10_dis, "gitt", pulses, "c10_chg", c10_chg);
end
