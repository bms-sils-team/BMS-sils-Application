% Self-validation of the identification pipeline on a synthetic cell with known parameters.
% Generates the same kinds of records the Imperial M50T data provides (C/10 discharge and
% charge, 25-pulse GITT with relaxation, a drive-cycle-like hold-out), runs the S0..S4
% study and checks that the error falls with every stage and that S3 recovers the truth.
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_synthetic.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
rng(42, "twister");

% ---- "true" cell (M50T-like numbers): OCV table, R0(SOC), one RC pair
truth = struct("capacity_ah", 4.85, "soc_bp", linspace(0, 1, 21), "has_rc", true);
truth.ocv_v = 2.50 + 1.70 * truth.soc_bp.^0.35 .* (0.75 + 0.25 * truth.soc_bp);   % concave OCV, 2.50..4.20 V
truth.ocv_v = 2.50 + (4.20 - 2.50) * (truth.ocv_v - truth.ocv_v(1)) / (truth.ocv_v(end) - truth.ocv_v(1));
truth.r0_ohm = 0.026 + 0.010 * (1 - truth.soc_bp).^2;                                % 26..36 mOhm
truth.r1_ohm = 0.012 + 0.006 * (1 - truth.soc_bp);
truth.tau1_s = 60 + 40 * truth.soc_bp;
noise_mv = 0.3;

% ---- identification records
c10 = truth.capacity_ah / 10;
t = (0:10:10 * 3600)';
i = -c10 * ones(size(t));
[v, soc] = bms_engine.ident.ecm_simulate(truth, t, i, 1.0);
keep = soc > 0;
c10_dis = struct("t", t(keep), "i", i(keep), "v", v(keep) + noise_mv * 1e-3 * randn(nnz(keep), 1));
i = c10 * ones(size(t));
[v, soc] = bms_engine.ident.ecm_simulate(truth, t, i, 0.0);
keep = soc < 1;
c10_chg = struct("t", t(keep), "i", i(keep), "v", v(keep) + noise_mv * 1e-3 * randn(nnz(keep), 1));

% GITT: 25 discharge pulses of 0.5C for 4 % SOC each, then 1 h rest; sampled at 0.1 s during
% the pulse and the first 10 min of rest, 10 s afterwards
pulses = struct([]);
soc_now = 1.0;
i_p = -0.5 * truth.capacity_ah;
dt_pulse = 0.04 * truth.capacity_ah * 3600 / abs(i_p);
for k = 1:25
    tp = (0:0.1:dt_pulse)';
    tr = [(0:0.1:600)'; (610:10:3600)'];
    tt = [tp; tp(end) + tr(2:end)];
    ii = [i_p * ones(size(tp)); zeros(numel(tr) - 1, 1)];
    [vv, ss] = bms_engine.ident.ecm_simulate(truth, tt, ii, soc_now);
    vv = vv + noise_mv * 1e-3 * randn(size(vv));
    v_before = interp1(truth.soc_bp, truth.ocv_v, soc_now) + noise_mv * 1e-3 * randn;   % rested before the pulse
    % same contract as imperial_gitt_pulses: the relaxation starts at the first rest sample
    % e = numel(tp) + 1 (current held from sample k to k + 1, as ecm_simulate integrates), and
    % the pulse duration is t(e) - t(onset)
    e = numel(tp) + 1;
    p = struct("soc", soc_now, "i_pulse", i_p, "v_before", v_before, "v_step", vv(2), ...
        "t_relax", tt(e:end) - tt(e), "v_relax", vv(e:end), "duration_s", tt(e) - tt(1));
    pulses = [pulses, p]; %#ok<AGROW>
    soc_now = ss(end);
end

% ---- hold-out: WLTP-like random-walk discharge current, 0.1 s, from 90 % SOC, never used for fitting
th = (0:0.1:1800)';
ih = -2.0 + 1.5 * cumsum(randn(size(th))) * 0.02;
ih = max(min(ih, 2.5), -10);                               % charge regen to -2C discharge
ih = movmean(ih, 20);
[vh, ~] = bms_engine.ident.ecm_simulate(truth, th, ih, 0.90);
holdout = struct("label", "wltp_like", "t", th, "i", ih, "v", vh + noise_mv * 1e-3 * randn(size(vh)), "soc0", 0.90, "capacity_ah", truth.capacity_ah);

% ---- second hold-out (exercises the struct-array form): 0.5C constant-current discharge, 1 s, from 95 % SOC for 1 h
t2 = (0:1:3600)';
i2 = -0.5 * truth.capacity_ah * ones(size(t2));
[v2, ~] = bms_engine.ident.ecm_simulate(truth, t2, i2, 0.95);
holdout2 = struct("label", "cc_0p5c", "t", t2, "i", i2, "v", v2 + noise_mv * 1e-3 * randn(size(v2)), "soc0", 0.95, "capacity_ah", truth.capacity_ah);
holdouts = [holdout, holdout2];

data = struct("datasheet", struct("capacity_ah", 5.0, "v_min", 2.50, "v_max", 4.20, "r_ac_ohm", 0.025), ...
    "c10_dis", c10_dis, "gitt", pulses, "c10_chg", c10_chg);
out_dir = fullfile(repo, "runs", "ident_synthetic");
study = bms_engine.ident.identification_study(data, holdouts, out_dir, Label = "synthetic M50T-like cell");

disp(struct2table(rmfield(study.stages, "holdouts")));
disp(struct2table(study.stages(4).holdouts));
% ---- multi-hold-out contract: primary metrics = holdouts(1), every stage scored on every hold-out
assert(numel(study.holdouts) == 2 && study.holdouts(1).label == "wltp_like" && study.holdouts(2).label == "cc_0p5c", "study.holdouts must list both hold-outs");
assert(study.holdout.label == "wltp_like" && study.holdout.n_samples == numel(th), "study.holdout must be the primary hold-out");
for k = 1:numel(study.stages)
    hk = study.stages(k).holdouts;
    assert(numel(hk) == 2, "stage %s: expected 2 hold-out entries, got %d", study.stages(k).stage, numel(hk));
    assert(hk(1).rmse_mv == study.stages(k).rmse_mv && hk(1).pass == study.stages(k).pass, "stage %s: primary metrics must equal holdouts(1)", study.stages(k).stage);
    assert(hk(2).n_samples == numel(t2), "stage %s: second hold-out sample count", study.stages(k).stage);
end
assert(study.stages(4).holdouts(2).pass, "S3 must also pass on the 0.5C constant-current hold-out (RMSE %.2f mV)", study.stages(4).holdouts(2).rmse_mv);
assert(isfile(fullfile(out_dir, "study_overlay.png")) && isfile(fullfile(out_dir, "study_overlay_2.png")), "one overlay plot per hold-out expected");
hl = readtable(fullfile(out_dir, "study_holdouts.csv"), "TextType", "string");
assert(height(hl) == 2 * numel(study.stages) && all(ismember(["stage", "holdout", "rmse_mv", "pass"], hl.Properties.VariableNames)), "study_holdouts.csv long format");
sj = jsondecode(fileread(fullfile(out_dir, "study.json")));
assert(numel(sj.holdouts) == 2 && numel(sj.stages(4).holdouts) == 2, "study.json must carry holdouts and stages[].holdouts arrays");
rmse = [study.stages.rmse_mv];
assert(numel(rmse) == 5, "expected 5 stages S0..S4, got %d", numel(rmse));
assert(rmse(2) < rmse(1), "S1 (C/10 OCV) must improve on the datasheet baseline");
assert(rmse(3) <= rmse(2) + 2, "S2 (R0 table) must not regress on S1 by more than 2 mV");
assert(rmse(4) < rmse(3), "S3 (RC pair) must improve on S2");
assert(rmse(4) < 5, "S3 RMSE %.2f mV too large for a noise-free synthetic cell", rmse(4));
assert(study.stages(4).pass, "S3 must pass the acceptance criteria");
assert(~study.stages(1).pass, "S0 (datasheet only) must not pass");
p3 = jsondecode(fileread(fullfile(out_dir, "m50t_s3.json")));
% Simscape Battery contract: strictly increasing breakpoints, tables numel(soc_bp) x numel(temp_bp_k)
assert(numel(p3.temp_bp_k) >= 2 && all(diff(p3.temp_bp_k) > 0) && all(diff(p3.soc_bp) > 0), "m50t_s3.json breakpoints must be strictly increasing");
assert(isequal(size(p3.ocv_v), [numel(p3.soc_bp), numel(p3.temp_bp_k)]) && isequal(size(p3.r0_ohm), size(p3.ocv_v)), "m50t_s3.json tables must be N x M");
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
env_syn = bms_engine.ident.derive_envelope(study, "S3");
assert(~env_syn.empty && env_syn.core_included && env_syn.current_c_rate(1) <= 0 && env_syn.current_c_rate(2) >= 0, "synthetic S3 envelope must include the core and 0 C");
fprintf("identification self-test PASS -> %s\n", out_dir);
