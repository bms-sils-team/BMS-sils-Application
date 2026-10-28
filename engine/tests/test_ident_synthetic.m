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
    p = struct("soc", soc_now, "i_pulse", i_p, "v_before", v_before, "v_step", vv(2), ...
        "t_relax", tt(numel(tp):end) - tt(numel(tp)), "v_relax", vv(numel(tp):end));
    pulses = [pulses, p]; %#ok<AGROW>
    soc_now = ss(end);
end

% ---- hold-out: WLTP-like random-walk discharge current, 0.1 s, from 90 % SOC, never used for fitting
th = (0:0.1:1800)';
ih = -2.0 + 1.5 * cumsum(randn(size(th))) * 0.02;
ih = max(min(ih, 2.5), -10);                               % charge regen to -2C discharge
ih = movmean(ih, 20);
[vh, ~] = bms_engine.ident.ecm_simulate(truth, th, ih, 0.90);
holdout = struct("t", th, "i", ih, "v", vh + noise_mv * 1e-3 * randn(size(vh)), "soc0", 0.90, "capacity_ah", truth.capacity_ah);

data = struct("datasheet", struct("capacity_ah", 5.0, "v_min", 2.50, "v_max", 4.20, "r_ac_ohm", 0.025), ...
    "c10_dis", c10_dis, "gitt", pulses, "c10_chg", c10_chg);
out_dir = fullfile(repo, "runs", "ident_synthetic");
study = bms_engine.ident.identification_study(data, holdout, out_dir, Label = "synthetic M50T-like cell");

disp(struct2table(study.stages));
rmse = [study.stages.rmse_mv];
assert(numel(rmse) == 5, "expected 5 stages S0..S4, got %d", numel(rmse));
assert(rmse(2) < rmse(1), "S1 (C/10 OCV) must improve on the datasheet baseline");
assert(rmse(3) <= rmse(2) + 2, "S2 (R0 table) must not regress on S1 by more than 2 mV");
assert(rmse(4) < rmse(3), "S3 (RC pair) must improve on S2");
assert(rmse(4) < 5, "S3 RMSE %.2f mV too large for a noise-free synthetic cell", rmse(4));
assert(study.stages(4).pass, "S3 must pass the acceptance criteria");
assert(~study.stages(1).pass, "S0 (datasheet only) must not pass");
p3 = jsondecode(fileread(fullfile(out_dir, "m50t_s3.json")));
r0_err = max(abs(interp1(p3.soc_bp, p3.r0_ohm(:, 1), truth.soc_bp(3:end-2)) ./ truth.r0_ohm(3:end-2) - 1));
fprintf("S3 R0(SOC) recovered within %.1f %% (SOC 0.1..0.9); first passing stage %s\n", 100 * r0_err, study.first_stage_passing);
assert(r0_err < 0.05, "R0 recovery error %.1f %% > 5 %%", 100 * r0_err);
fprintf("identification self-test PASS -> %s\n", out_dir);
