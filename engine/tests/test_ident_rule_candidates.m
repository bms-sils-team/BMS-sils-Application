% Candidate identification rules of 2026-11-30 (fit_pulses options Tau2MaxPulseRatio and
% SaturationFactorMax, bms_engine.ident.fit_rc_rule, fit_ocv_rest, rest_voltage,
% select_rule_candidate, run_rule_candidates) on MADE-UP data only. No measured record and no
% module-level record is read; runs/ and engine/plant are not written.
%   Part A: fit_pulses. The two new options at their defaults change nothing (the output is
%           identical, field for field and bit for bit, and equal to frozen numbers of the
%           code of commit eeda7e5); the bound on tau2 and the cap on the saturation factor
%           are respected and leave everything else as it was.
%   Part B: a made-up truth whose slow time constant is SHORTER than the pulse: every RC rule
%           with two pairs recovers it within the stated tolerance; the one-pair rule is the
%           one-pair fit of fit_pulses.
%   Part C: a made-up cell whose resistance rises steeply at low SOC, so that its low-rate
%           curve is biased against its rested voltages: the OCV rule "rest" is closer to the
%           true OCV at the anchors than the rule "pseudo", with numbers.
%   Part D: rest_voltage, the corner cases of fit_ocv_rest, the branches of the selection rule,
%           and the table rules of rule_params on hand-made RC points: a row held flat above
%           the highest relaxation SOC, the 1e-7 Ohm floor (and r_dc with it), the clip of tau2
%           for the RC rule "tau_pulse" with and without tau1 held.
%   Part E: run_rule_candidates end to end on a made-up study: ("s5", "pseudo") is stage S5
%           and ("one_pair", "pseudo") stage S3 of identification_study on the same records,
%           number for number; maps, rule 3, selection and files. Added 2026-11-30 with stage
%           S7: ("tau_pulse", "rest") is stage S7 of that study, number for number.
%   Part F: S7 of that made-up study with PulseFit RelaxSocShift = false (anchors at the true
%           SOC of the rests) and FitRC = false (the study completes, every stage file as in
%           the default study), and S7 skipped with its reason when the pulses have no
%           duration and no capacity is given.
%   Parts D (the table rules) and F and the frozen numbers of Part A were added after a
%   review of 2026-11-30.
% Every output goes to a temporary folder that is removed at the end.
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_rule_candidates.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
t_test = tic;
tmp = string(tempname);
mkdir(tmp);
rng(20261130, "twister");
noise_mv = 0.3;
SAT_CAP = 1 / (1 - exp(-1));
grid = [0:0.025:0.2, 0.25:0.05:1];

% ======================================================================================
% Part A: fit_pulses options
% ======================================================================================
% slow time constant 700..1000 s against pulses of 360 s: the bound and the cap both act
slow = made_up_cell("slow");
[~, pa] = made_up_records(slow, 9, 360, 3600, noise_mv);
cap = slow.capacity_ah;
f_def = bms_engine.ident.fit_pulses(pa, CapacityAh = cap);
f_exp = bms_engine.ident.fit_pulses(pa, CapacityAh = cap, Tau2MaxPulseRatio = Inf, SaturationFactorMax = Inf);
assert(isequaln(f_def, f_exp), "fit_pulses: the new options at their defaults must not change the output");
assert(isinf(f_def.tau2_max_pulse_ratio) && isinf(f_def.saturation_factor_max), "fit_pulses must return the two options as used");
% Frozen reference (added after the review of 2026-11-30; the check above compares the new
% code with itself). The two-pair results of fit_pulses with its defaults on these made-up
% pulses as the code of commit eeda7e5 gives them, before the two options existed: computed
% once with that file (git show eeda7e5:engine/+bms_engine/+ident/fit_pulses.m, run outside
% the repository on the pulses of this test, rng 20261130) and written here with mat2str(x, 17),
% which gives the doubles back exactly. A change of the default path fails here, without any
% data set. Compared bit for bit, like the defaults above.
REF_R = [0.012578836205855544 0.012152423634866629 0.01176087471779139 0.011361108814903839 0.010947941175107787 0.010549320358745002 0.010126840129857663 0.0097404804490918116 0.0093299725847165831;0.01114582891166341 0.010672319050670887 0.010182769778643843 0.0097226776340912074 0.0092654195007060361 0.0087615388020286164 0.0082438265596872541 0.0078118973039901776 0.0071999156432906641];
REF_TAU = [37.414124253690339 40.180743484462681 42.391741573400516 45.086795685571914 47.75387187564538 50.005033182714868 52.353555024290152 54.752359638506995 57.55640313726002;729.45589061610588 762.22766286954675 786.06744609143664 821.79054898197955 856.80080283381585 880.95987793131599 904.62309506077418 939.55111643694931 973.64361675659734];
REF_RMSE = [0.30506590585295112 0.29468513441671645 0.2986256061346993 0.29808869515162156 0.30159578314759472 0.29169659896900318 0.29566282263565485 0.30073038089591775 0.29478410476291861];
tr_def = f_def.two_rc;
assert(isequal(tr_def.r_ohm, REF_R) && isequal(tr_def.tau_s, REF_TAU) && isequal(tr_def.rmse_relax_mv, REF_RMSE), ...
    "fit_pulses with its defaults no longer gives the two-pair results of the code of eeda7e5 on the made-up pulses (largest relative difference %.3g)", ...
    max(abs([tr_def.r_ohm(:) ./ REF_R(:); tr_def.tau_s(:) ./ REF_TAU(:); tr_def.rmse_relax_mv(:) ./ REF_RMSE(:)] - 1)));
u = f_def.rc_used;
tw = f_def.two_rc;
assert(all(u) && all(tw.tau_s(2, :) > 1.5 * f_def.duration_s) && all(tw.sat_factor(2, :) > SAT_CAP), ...
    "the made-up slow pair must lie above the pulse duration and above the cap, or Part A tests nothing");

% the bound: tau2 <= ratio x Tp, tau2 > 3 tau1, tau1 < ratio x Tp / 3; R0 and the one-pair fit untouched
for ratio = [1, 0.5]
    f_b = bms_engine.ident.fit_pulses(pa, CapacityAh = cap, Tau2MaxPulseRatio = ratio);
    tb = f_b.two_rc;
    lim = ratio * f_b.duration_s;
    assert(all(tb.tau_s(2, :) <= lim * (1 + 1e-12)) && all(tb.tau_s(2, :) > 3 * tb.tau_s(1, :)) && all(tb.tau_s(1, :) < lim / 3), ...
        "Tau2MaxPulseRatio %g: the bound is not respected (tau2 %.1f..%.1f s against %.1f s)", ratio, min(tb.tau_s(2, :)), max(tb.tau_s(2, :)), max(lim));
    % the truth is far above the bound, so the fit must end on it
    assert(all(tb.tau_s(2, :) >= 0.99 * lim), "Tau2MaxPulseRatio %g: tau2 %.1f..%.1f s does not reach the bound %.1f s", ratio, min(tb.tau_s(2, :)), max(tb.tau_s(2, :)), max(lim));
    assert(all(tb.r_ohm(:) >= 0) && all(isfinite(tb.r_ohm(:))) && all(tb.rmse_relax_mv >= tw.rmse_relax_mv - 1e-9), ...
        "Tau2MaxPulseRatio %g: the bounded fit cannot have a smaller residual than the free one", ratio);
    assert(isequal(f_b.r0_ohm, f_def.r0_ohm) && isequal(f_b.r1_ohm, f_def.r1_ohm) && isequal(f_b.tau1_s, f_def.tau1_s) && isequal(f_b.soc_rc_bp, f_def.soc_rc_bp) && ...
        f_b.tau2_max_pulse_ratio == ratio, "Tau2MaxPulseRatio %g must leave R0, the one-pair fit and the SOC axis as they were", ratio);
    % saturation correction as in the free fit: R = amplitude / current x 1 / (1 - exp(-Tp / tau))
    r_chk = tb.amp_v ./ repmat(pulse_currents(pa, f_b), 2, 1) ./ (1 - exp(-repmat(f_b.duration_s, 2, 1) ./ tb.tau_s));
    assert(max(abs(tb.r_ohm(:) - r_chk(:))) < 1e-12, "Tau2MaxPulseRatio %g: the saturation correction of the bounded fit", ratio);
    if ratio == 1
        fprintf("Part A: tau2 free %.0f..%.0f s (residual %.2f..%.2f mV); bounded by the pulse of %.0f s: tau2 %.1f..%.1f s, tau1 %.1f..%.1f s (residual %.2f..%.2f mV)\n", ...
            min(tw.tau_s(2, :)), max(tw.tau_s(2, :)), min(tw.rmse_relax_mv), max(tw.rmse_relax_mv), max(lim), min(tb.tau_s(2, :)), max(tb.tau_s(2, :)), ...
            min(tb.tau_s(1, :)), max(tb.tau_s(1, :)), min(tb.rmse_relax_mv), max(tb.rmse_relax_mv));
    end
end
% the cap: the same fit, only the factors (and with them the resistances) change
f_c = bms_engine.ident.fit_pulses(pa, CapacityAh = cap, SaturationFactorMax = SAT_CAP);
tc = f_c.two_rc;
assert(isequal(tc.tau_s, tw.tau_s) && isequal(tc.amp_v, tw.amp_v) && isequal(tc.rmse_relax_mv, tw.rmse_relax_mv) && isequal(f_c.r0_ohm, f_def.r0_ohm), ...
    "SaturationFactorMax must not change the fit, only the factors");
assert(all(tc.sat_factor(:) <= SAT_CAP) && all(f_c.sat_factor <= SAT_CAP) && isequal(tc.sat_factor, min(tw.sat_factor, SAT_CAP)) && isequal(f_c.sat_factor, min(f_def.sat_factor, SAT_CAP)), ...
    "SaturationFactorMax: every factor (two-pair and one-pair) must be the old one capped");
assert(all(tc.sat_factor(2, :) == SAT_CAP) && max(abs(tc.r_ohm(2, :) ./ tw.r_ohm(2, :) - SAT_CAP ./ tw.sat_factor(2, :))) < 1e-12 && ...
    max(abs(tc.r_ohm(:) - tc.amp_v(:) ./ reshape(repmat(pulse_currents(pa, f_c), 2, 1), [], 1) .* tc.sat_factor(:))) < 1e-15, ...
    "SaturationFactorMax: R = amplitude / current x capped factor");
low = tw.sat_factor <= SAT_CAP;
assert(any(low(:)) && isequal(tc.r_ohm(low), tw.r_ohm(low)), "SaturationFactorMax: a pair below the cap keeps its resistance");
fprintf("Part A: saturation factor of the slow pair %.2f..%.2f, capped at %.3f: R2 %.1f..%.1f mOhm -> %.1f..%.1f mOhm (truth %.1f..%.1f mOhm)\n", ...
    min(tw.sat_factor(2, :)), max(tw.sat_factor(2, :)), SAT_CAP, 1e3 * min(tw.r_ohm(2, :)), 1e3 * max(tw.r_ohm(2, :)), 1e3 * min(tc.r_ohm(2, :)), 1e3 * max(tc.r_ohm(2, :)), ...
    1e3 * min(slow.r_rc_ohm(2, :)), 1e3 * max(slow.r_rc_ohm(2, :)));
for bad = {{"Tau2MaxPulseRatio", 0}, {"Tau2MaxPulseRatio", NaN}, {"SaturationFactorMax", 0.5}}
    try
        bms_engine.ident.fit_pulses(pa, bad{1}{:});
        error("test:unreachable", "fit_pulses accepted %s = %g", bad{1}{1}, bad{1}{2});
    catch err
        assert(err.identifier == "bms_engine:ident:pulseOptions", "unexpected error for %s = %g: %s", bad{1}{1}, bad{1}{2}, err.message);
    end
end
fprintf("Part A: fit_pulses options PASS (defaults identical, bound and cap respected)\n");

% ======================================================================================
% Part B: the slow time constant shorter than the pulse: every two-pair rule recovers it
% ======================================================================================
fast = made_up_cell("fast");                         % tau1 15..25 s, tau2 120..200 s, pulses of 360 s
[~, pb, soc_b] = made_up_records(fast, 9, 360, 3600, noise_mv);
x = fast.soc_bp;
truth_at = @(tab, s) interp1(x, tab, s);
rules2 = ["s5", "tau_pulse", "sat_cap"];
rcs = cell(1, 3);
for q = 1:3
    rc = bms_engine.ident.fit_rc_rule(pb, rules2(q), CapacityAh = fast.capacity_ah);
    rcs{q} = rc;
    assert(rc.n_rc == 2 && rc.stage == "S5" && all(rc.used) && rc.n == 9 && max(abs(rc.soc_relax - soc_b)) < 1e-9, "fit_rc_rule %s: nine used pulses at the truth SOC of their rests", rules2(q));
    tr = [truth_at(fast.r_rc_ohm(1, :), rc.soc_relax); truth_at(fast.r_rc_ohm(2, :), rc.soc_relax); truth_at(fast.tau_rc_s(1, :), rc.soc_relax); truth_at(fast.tau_rc_s(2, :), rc.soc_relax)];
    dev = max(abs([rc.r_ohm; rc.tau_s] ./ tr - 1), [], 2)';
    fprintf("Part B: RC rule %-9s R1 %.2f %%, R2 %.2f %%, tau1 %.2f %%, tau2 %.2f %% from the truth (largest of nine); tau2 %.0f..%.0f s, factors up to %.3f\n", ...
        rules2(q), 100 * dev, min(rc.tau_s(2, :)), max(rc.tau_s(2, :)), max(rc.sat_factor(:)));
    % Tolerance. The truth is an exact two-pair model and the first rest sample is the instant
    % the current stops, so only two things are left: the 0.3 mV noise on amplitudes of
    % 15..40 mV, and the SOC sweep of 10 % during a pulse, over which the made-up R and tau
    % change by up to 8 %, while the fit assigns one value to the SOC of the rest. 10 % for
    % each of R1, R2, tau1, tau2 (the tolerance of the two-RC part of test_ident_synthetic).
    assert(all(dev < 0.10), "RC rule %s: R1 %.2f %%, R2 %.2f %%, tau1 %.2f %%, tau2 %.2f %% (limit 10 %%)", rules2(q), 100 * dev);
    assert(all(rc.tau_s(2, :) < 0.9 * rc.duration_s) && all(rc.sat_factor(:) < SAT_CAP), "Part B needs the slow pair below the pulse duration and the cap");
end
% the cap does not act here: "sat_cap" is "s5", number for number; the bound does not act
% either, but the bounded fit is another parameterisation, so it agrees to the optimiser's tolerance
assert(isequal(rcs{3}.r_ohm, rcs{1}.r_ohm) && isequal(rcs{3}.tau_s, rcs{1}.tau_s), "with every factor below the cap the rule sat_cap must be s5");
d_bound = max(max(abs(rcs{2}.tau_s ./ rcs{1}.tau_s - 1)));
assert(d_bound < 1e-3, "with tau2 below the pulse duration the bounded fit must find the free optimum (largest tau difference %.2e)", d_bound);
% the rules differ only in the fit_pulses options they stand for
assert(isempty(fieldnames(rcs{1}.fit_options)) && rcs{2}.fit_options.Tau2MaxPulseRatio == 1 && rcs{3}.fit_options.SaturationFactorMax == SAT_CAP, "fit_rc_rule options");
f_s5 = bms_engine.ident.fit_pulses(pb, CapacityAh = fast.capacity_ah);
assert(isequal(rcs{1}.r_ohm, f_s5.two_rc.r_ohm) && isequal(rcs{1}.tau_s, f_s5.two_rc.tau_s) && isequaln(rcs{1}.fit, f_s5), "the rule s5 must be fit_pulses with its defaults");
one = bms_engine.ident.fit_rc_rule(pb, "one_pair", CapacityAh = fast.capacity_ah);
assert(one.n_rc == 1 && one.stage == "S3" && isequal(size(one.r_ohm), [1 9]) && isequal(one.r_ohm, f_s5.r1_ohm) && isequal(one.tau_s, f_s5.tau1_s) && ...
    isequal(one.sat_factor, f_s5.sat_factor) && all(isnan(one.v_inf)) && ~one.fit.two_rc.fitted, "the rule one_pair must be the one-pair fit of fit_pulses (stage S3)");
% the rested voltage at the end of every rest: the true OCV at the SOC of the rest (the pairs
% have decayed: 3600 s against at most 200 s), within the noise of a 60 s mean
v_true = truth_at(fast.ocv_v, rcs{1}.soc_relax);
assert(max(abs(rcs{1}.v_rest_end - v_true)) < 0.3e-3 && all(abs(rcs{1}.rest_s - 3599) < 1e-9), "v_rest_end must be the rested voltage at the end of the rest (largest deviation %.3f mV)", ...
    1e3 * max(abs(rcs{1}.v_rest_end - v_true)));
fprintf("Part B: the two-pair rules recover a slow pair that the pulse can see PASS\n");

% ======================================================================================
% Part C: OCV rule "rest" against "pseudo" when the resistance rises steeply at low SOC
% ======================================================================================
steep = made_up_cell("steep");                       % R0 and R2 rise steeply below SOC 0.2
[c10, pc, soc_c] = made_up_records(steep, 19, 360, 3600, noise_mv);      % rests at SOC 0.95, 0.90, ..., 0.05
rc = bms_engine.ident.fit_rc_rule(pc, "s5", CapacityAh = steep.capacity_ah);
uc = rc.used;
assert(all(uc) && max(abs(rc.soc_relax - soc_c)) < 1e-9, "Part C: nineteen used pulses");
r0 = interp1(rc.fit.soc_bp, rc.fit.r0_ohm, grid, "linear", "extrap");
r_rc = [flat_table(rc.soc_relax, rc.r_ohm(1, :), grid); flat_table(rc.soc_relax, rc.r_ohm(2, :), grid)];
r_dc = mean(r0 + sum(r_rc, 1));
[~, ocv_pseudo, cap_p] = bms_engine.ident.fit_ocv(c10, R0Correction = r_dc, SocBreakpoints = grid);
a_soc = [rc.soc_relax, 1];
a_v = [rc.v_rest_end, pc(1).v_before];               % the rests after the pulses and the rest at full charge
[bp, ocv_rest, cap_r, oi] = bms_engine.ident.fit_ocv_rest(c10, a_soc, a_v, SocBreakpoints = grid);
assert(isequal(bp, grid) && cap_r == cap_p && abs(cap_r / steep.capacity_ah - 1) < 1e-9 && oi.monotone && oi.n_anchors == 20, "fit_ocv_rest: grid, capacity, monotone table, 20 anchors");
xs = steep.soc_bp;
ocv_true_a = interp1(xs, steep.ocv_v, oi.anchor_soc);
e_rest = 1e3 * (interp1(grid, ocv_rest, oi.anchor_soc) - ocv_true_a);
e_pseudo = 1e3 * (interp1(grid, ocv_pseudo, oi.anchor_soc) - ocv_true_a);
r_tot = steep.r0_ohm + sum(steep.r_rc_ohm, 1);
fprintf("Part C: steady-state resistance of the made-up cell %.0f mOhm at SOC 0.5, %.0f mOhm at SOC 0.05; one constant r_dc = %.1f mOhm (%.1f mV at C/10)\n", ...
    1e3 * interp1(xs, r_tot, 0.5), 1e3 * interp1(xs, r_tot, 0.05), 1e3 * r_dc, 1e3 * r_dc * steep.capacity_ah / 10);
fprintf("Part C: OCV error at the %d anchors: rule rest %+.2f..%+.2f mV (RMS %.2f), rule pseudo %+.2f..%+.2f mV (RMS %.2f); at SOC 0.05: rest %+.2f mV, pseudo %+.2f mV; D %.1f..%.1f mV\n", ...
    oi.n_anchors, min(e_rest), max(e_rest), sqrt(mean(e_rest.^2)), min(e_pseudo), max(e_pseudo), sqrt(mean(e_pseudo.^2)), e_rest(1), e_pseudo(1), 1e3 * oi.d_range_v);
% "rest": every anchor is a breakpoint of the grid here, so the table IS the rested voltage
% there. After a pulse that is the mean of 61 samples: the true OCV to within the noise of that
% mean (0.3 mV / sqrt(61) = 0.04 mV) and what is left of the slow pair after 3600 s (150 s:
% nothing); limit 0.5 mV. The anchor at SOC 1 is ONE sample with the 0.3 mV noise: limit
% 1.2 mV (four sigma).
% "pseudo": the constant is the grid mean of R0 + R1 + R2 times the C/10 current. At SOC 0.05
% the made-up cell has 96 mOhm against a mean of about 54 mOhm, so the table is about
% (96 - 54) mOhm x 0.5 A = 21 mV too low there, about 6 mV too high where the cell has
% 43 mOhm, and 14 mV too high at SOC 1, where the pairs have not built up when the record
% starts: more than 10 mV at the lowest anchor, more than 2 mV RMS over the anchors.
assert(abs(oi.anchor_soc(end) - 1) < 1e-12 && max(abs(e_rest(1:end - 1))) < 0.5 && abs(e_rest(end)) < 1.2, ...
    "OCV rule rest: %.2f mV from the true OCV at an anchor after a pulse (limit 0.5 mV), %.2f mV at SOC 1 (limit 1.2 mV)", max(abs(e_rest(1:end - 1))), e_rest(end));
assert(abs(e_pseudo(1)) > 10 && sqrt(mean(e_pseudo.^2)) > 2, "the made-up cell must bias the pseudo-OCV (lowest anchor %.2f mV, RMS %.2f mV), or Part C tests nothing", e_pseudo(1), sqrt(mean(e_pseudo.^2)));
assert(max(abs(e_rest)) < 0.1 * max(abs(e_pseudo)) && sqrt(mean(e_rest.^2)) < 0.1 * sqrt(mean(e_pseudo.^2)), "the rule rest must be far closer to the true OCV at the anchors than the rule pseudo");
% between the anchors D is linear in SOC, and so is the bias of this made-up cell (its tables
% are linear between the same SOC values): the whole table above the lowest anchor is within
% 1.5 mV (the lag of the slow pair on the C/10 curve, and the one-sample anchor at SOC 1);
% below the lowest anchor D is held
inside = grid >= oi.anchor_soc(1) - 1e-9;
e_grid = 1e3 * (ocv_rest - interp1(xs, steep.ocv_v, grid));
assert(max(abs(e_grid(inside))) < 1.5, "OCV rule rest: %.2f mV from the true OCV on the grid above the lowest anchor (limit 1.5 mV)", max(abs(e_grid(inside))));
assert(nnz(~inside) == 2 && all(abs(oi.d_v(~inside) - oi.anchor_d_v(1)) < 1e-15) && oi.n_bp_below >= 2 && oi.n_bp_above == 0, "D must be held below the lowest anchor");
fprintf("Part C: rule rest on the grid above the lowest anchor within %.2f mV; below it (D held) %+.1f / %+.1f mV at SOC 0 / 0.025, rule pseudo %+.1f / %+.1f mV there\n", ...
    max(abs(e_grid(inside))), e_grid(1), e_grid(2), 1e3 * (ocv_pseudo(1) - steep.ocv_v(1)), 1e3 * (ocv_pseudo(2) - interp1(xs, steep.ocv_v, 0.025)));
fprintf("Part C: OCV rule rest against pseudo PASS\n");

% ======================================================================================
% Part D: rest_voltage, fit_ocv_rest corner cases, the selection rule
% ======================================================================================
% rest_voltage: time-weighted mean of the last 60 s
tq = (0:1:100)';
assert(abs(bms_engine.ident.rest_voltage(tq, 3 + 0.001 * tq) - (3 + 0.001 * 70)) < 1e-12, "rest_voltage: the mean of a ramp over its last 60 s is its value 30 s before the end");
ti = [(0:10:90)'; 90 + (1:100)' / 10];               % 10 s logging, the last 10 s at 0.1 s
vi = 3 + 0.002 * (ti > 90.05);
assert(abs(bms_engine.ident.rest_voltage(ti, vi) - (3 + 0.002 * 9.95 / 60)) < 1e-9 && abs(bms_engine.ident.rest_voltage(ti, vi) - mean(vi(ti >= 40))) > 1e-3, ...
    "rest_voltage must weight by time, not by sample count");
assert(bms_engine.ident.rest_voltage(5, 3.3) == 3.3 && isnan(bms_engine.ident.rest_voltage([], [])) && ...
    abs(bms_engine.ident.rest_voltage((0:1:20)', 3 + 0.001 * (0:1:20)') - 3.010) < 1e-12 && ...
    abs(bms_engine.ident.rest_voltage(tq, 3 + 0.001 * tq, SpanS = 20) - 3.090) < 1e-12, "rest_voltage: single sample, empty rest, short rest, SpanS");
% fit_ocv_rest: one anchor shifts the whole curve; two anchors: linear between, held outside
[~, curve] = bms_engine.ident.fit_ocv(c10, SocBreakpoints = grid);
[~, o1, ~, i1] = bms_engine.ident.fit_ocv_rest(c10, 0.5, interp1(grid, curve, 0.5) + 0.020, SocBreakpoints = grid);
assert(max(abs(o1 - (curve + 0.020))) < 1e-12 && i1.n_anchors == 1 && i1.monotone, "fit_ocv_rest: one anchor is one constant shift");
[~, o2, ~, i2] = bms_engine.ident.fit_ocv_rest(c10, [0.8, 0.4], interp1(grid, curve, [0.8, 0.4]) + [0.010, 0.030], SocBreakpoints = grid);
d_exp = interp1([0.4, 0.8], [0.030, 0.010], min(max(grid, 0.4), 0.8));
assert(max(abs(o2 - (curve + d_exp))) < 1e-12 && isequal(i2.anchor_soc, [0.4, 0.8]) && max(abs(i2.anchor_d_v - [0.030, 0.010])) < 1e-12 && ...
    all(abs(i2.d_v(grid <= 0.4) - 0.030) < 1e-12) && all(abs(i2.d_v(grid >= 0.8) - 0.010) < 1e-12), "fit_ocv_rest: D linear between the anchors, held outside, anchors sorted");
[~, o3, ~, i3] = bms_engine.ident.fit_ocv_rest(c10, [0.5, 0.5, 0.9], interp1(grid, curve, [0.5, 0.5, 0.9]) + [0.010, 0.030, 0.020], SocBreakpoints = grid);
assert(i3.n_anchors == 2 && abs(i3.anchor_d_v(1) - 0.020) < 1e-12 && max(abs(o3(grid <= 0.5) - (curve(grid <= 0.5) + 0.020))) < 1e-12, "fit_ocv_rest: two rested voltages at one SOC are averaged");
% a table that comes out non-monotone is returned as it is, with a warning
w_state = warning("off", "bms_engine:ident:ocvNotMonotone");
lastwarn("");
[~, o4, ~, i4] = bms_engine.ident.fit_ocv_rest(c10, [0.50, 0.55], interp1(grid, curve, [0.50, 0.55]) + [0.300, 0.000], SocBreakpoints = grid);
[~, wid] = lastwarn();
warning(w_state);
assert(~i4.monotone && string(wid) == "bms_engine:ident:ocvNotMonotone" && any(diff(o4) <= 0) && max(abs(o4 - (curve + i4.d_v))) < 1e-12, ...
    "fit_ocv_rest must return a non-monotone table unrepaired, flag it and warn");
try
    bms_engine.ident.fit_ocv_rest(c10, zeros(1, 0), zeros(1, 0), SocBreakpoints = grid);
    error("test:unreachable", "fit_ocv_rest accepted no anchor");
catch err
    assert(err.identifier == "bms_engine:ident:ocvAnchors", "unexpected error without an anchor: %s", err.message);
end

% the selection rule, branch by branch (made-up numbers)
nm = ["s5_pseudo", "a_pseudo", "a_rest", "b_rest"];
ch = [0 1 2 2];
s1 = bms_engine.ident.select_rule_candidate(nm, ch, [19 10 9 12], [47 20 23 30], [19.6 13.5 10.0 12.6]);
assert(s1.selected == "a_rest" && s1.selected_index == 3 && isequal(s1.eligible, true(1, 4)) && isequal(s1.tied, [false false true false]) && s1.lowest == "a_rest", "selection: the lowest H2 RMSE wins when nothing is within 0.5 mV");
s2 = bms_engine.ident.select_rule_candidate(nm, ch, [19 10 9 12], [47 20 23 30], [19.6 10.4 10.0 12.6]);
assert(s2.selected == "a_pseudo" && isequal(s2.tied, [false true true false]) && s2.lowest == "a_rest", "selection: within 0.5 mV the candidate that changes fewer rules wins");
s3 = bms_engine.ident.select_rule_candidate(nm, ch, [19 10 9 8], [47 20 23 30], [19.6 13.5 10.0 10.3]);
assert(s3.selected == "b_rest" && isequal(s3.tied, [false false true true]), "selection: same number of changed rules, the lower H1 RMSE wins");
s4 = bms_engine.ident.select_rule_candidate(nm, ch, [19 10 21 12], [47 20 23 51], [19.6 13.5 10.0 9.0]);
assert(s4.selected == "a_pseudo" && isequal(s4.eligible, [true true false false]), "selection: a candidate outside the H1 limits does not count, whatever its H2 RMSE");
s5 = bms_engine.ident.select_rule_candidate(nm, ch, [20 10 9 12], [50 20 23 30], [10.5 13.5 10.0 12.6]);
assert(s5.selected == "s5_pseudo" && s5.eligible(1) && isequal(s5.tied, [true false true false]), "selection: the limits 20 / 50 mV and the 0.5 mV are included; today's model wins a tie");
s6 = bms_engine.ident.select_rule_candidate(nm, ch, [21 22 23 24], [47 20 23 30], [19.6 13.5 10.0 12.6]);
assert(s6.selected == "" && s6.selected_index == 0 && ~any(s6.eligible) && contains(s6.reasoning, "selects nothing"), "selection: nothing is selected when no candidate keeps H1 inside the limits");
s7 = bms_engine.ident.select_rule_candidate(nm, ch, [19 10 9 12], [47 20 23 30], [19.6 13.5 NaN 12.6]);
assert(s7.selected == "b_rest" && ~s7.eligible(3), "selection: a candidate without an H2 number is not eligible");

% the table rules of rule_params on hand-made RC points (opts.Rc; added after the review of
% 2026-11-30: no fit of these tests ever made them act). Five points ON the SOC grid (0.1, 0.3,
% 0.5, 0.7, 0.9), so that a table value at a point is the point value itself.
idx_h = [5 11 15 19 23];
s_h = grid(idx_h);
top = grid > s_h(end);                               % SOC 0.95 and 1: above the highest point
data_h = struct("c10_dis", c10, "gitt", pc);
% (1) held flat above and the 1e-7 floor (RC rule s5, OCV rule pseudo). R1: the top two points
% (10 and 2 mOhm) extrapolate below 0 at SOC 1. R2: exactly 0 at SOC 0.5.
r_h = [0.012 0.011 0.010 0.010 0.002; 0.008 0.006 0 0.004 0.005];
tau_h = [20 30 40 50 60; 200 300 400 500 600];
rc_h = hand_made_rc("s5", s_h, r_h, tau_h, 300 * ones(1, 5));
[p_h, i_h] = bms_engine.ident.rule_params(data_h, "s5", "pseudo", SocBreakpoints = grid, Rc = rc_h);
assert(interp1(s_h(4:5), r_h(1, 4:5), 1, "linear", "extrap") < 0 && nnz(top) == 2, "the top two R1 points must extrapolate below 0, or the rule is not tested");
assert(isequal(i_h.tables.held_flat_above, {'R1'}) && all(p_h.r_rc_ohm(1, top) == r_h(1, end)) && isequal(p_h.r_rc_ohm(1, ~top), interp1(s_h, r_h(1, :), min(max(grid(~top), s_h(1)), s_h(end)))), ...
    "held flat above: R1, and only R1, must be held at its value at the highest relaxation SOC (%.3f Ohm) above it, and be the linear table below", r_h(1, end));
assert(i_h.tables.n_r_floored == 1 && i_h.tables.r_floor_ohm == 1e-7 && p_h.r_rc_ohm(2, idx_h(3)) == 1e-7 && nnz(p_h.r_rc_ohm == 1e-7) == 1 && all(p_h.r_rc_ohm(:) >= 1e-7), ...
    "the 1e-7 floor: the one table value of exactly 0 (R2 at SOC 0.5) must be written as 1e-7 Ohm and counted (%d counted)", i_h.tables.n_r_floored);
r_unfloored = p_h.r_rc_ohm;
r_unfloored(2, idx_h(3)) = 0;
[~, ocv_h] = bms_engine.ident.fit_ocv(c10, R0Correction = i_h.ocv.r_dc_ohm, SocBreakpoints = grid);
assert(i_h.ocv.r_dc_ohm == mean(p_h.r0_ohm + sum(p_h.r_rc_ohm, 1)) && i_h.ocv.r_dc_ohm ~= mean(p_h.r0_ohm + sum(r_unfloored, 1)) && isequal(p_h.ocv_v, ocv_h), ...
    "OCV rule pseudo: r_dc must be the grid mean of R0 + R1 + R2 with the floored value, and the OCV table fit_ocv with that r_dc");
assert(~isfield(i_h.tables, "tau2_clip"), "the clip of tau2 belongs to the RC rule tau_pulse only");
% (2) the clip of the RC rule tau_pulse. Pulses of 300 s; tau2 rises to 296 s at the highest
% point, so its extrapolation passes 300 s above it (311 s at SOC 0.95, 326 s at SOC 1), and
% tau1 rises so that the clipped tau2 is no longer above 3 tau1 there (3 x 100 s, 3 x 105 s).
% At every point tau2 > 3 tau1 and tau2 <= 300 s.
tau_c = [20 30 40 75 95; 100 150 200 236 296];
r_c = 0.01 * ones(2, 5);
[p_c, i_c] = bms_engine.ident.rule_params(data_h, "tau_pulse", "pseudo", SocBreakpoints = grid, Rc = hand_made_rc("tau_pulse", s_h, r_c, tau_c, 300 * ones(1, 5)));
[p_c5, i_c5] = bms_engine.ident.rule_params(data_h, "s5", "pseudo", SocBreakpoints = grid, Rc = hand_made_rc("s5", s_h, r_c, tau_c, 300 * ones(1, 5)));
assert(all(tau_c(2, :) > 3 * tau_c(1, :)) && all(p_c5.tau_rc_s(2, top) > 300) && all(p_c5.tau_rc_s(2, top) > 3 * p_c5.tau_rc_s(1, top)) && ~isfield(i_c5.tables, "tau2_clip"), ...
    "without the clip (rule s5) the extrapolated tau2 must pass 300 s above the highest point and stay above 3 tau1 there, or the clip is not tested");
cl = i_c.tables.tau2_clip;
assert(all(p_c.tau_rc_s(2, top) == 300) && cl.bound_s == 300 && cl.n_clipped == 2 && cl.tau1_held_above && all(p_c.tau_rc_s(1, top) == tau_c(1, end)) && ...
    all(p_c.tau_rc_s(2, :) > 3 * p_c.tau_rc_s(1, :)), ...
    "tau_pulse: tau2 above the highest relaxation SOC must be clipped to the longest pulse (2 values counted), tau1 held at its value there, tau2 > 3 tau1 on the whole grid");
assert(isequal(p_c.tau_rc_s(:, ~top), p_c5.tau_rc_s(:, ~top)) && isequal(p_c.r_rc_ohm, p_c5.r_rc_ohm) && isequal(p_c.ocv_v, p_c5.ocv_v) && isempty(i_c.tables.held_flat_above), ...
    "tau_pulse: the clip must change nothing but the time constants above the highest relaxation SOC");
% (3) the same tau2 with a slow tau1: tau2 is clipped, 3 tau1 stays below it, tau1 is left as it is
tau_d = [20 30 40 50 60; 100 150 200 236 296];
[p_d, i_d] = bms_engine.ident.rule_params(data_h, "tau_pulse", "pseudo", SocBreakpoints = grid, Rc = hand_made_rc("tau_pulse", s_h, r_c, tau_d, 300 * ones(1, 5)));
p_d5 = bms_engine.ident.rule_params(data_h, "s5", "pseudo", SocBreakpoints = grid, Rc = hand_made_rc("s5", s_h, r_c, tau_d, 300 * ones(1, 5)));
assert(i_d.tables.tau2_clip.n_clipped == 2 && ~i_d.tables.tau2_clip.tau1_held_above && isequal(p_d.tau_rc_s(1, :), p_d5.tau_rc_s(1, :)) && ...
    all(p_d.tau_rc_s(2, top) == 300) && isequal(p_d.tau_rc_s(2, ~top), p_d5.tau_rc_s(2, ~top)), "tau_pulse with a slow tau1: tau2 clipped above the highest point, tau1 not held");
fprintf("Part D: table rules of rule_params on hand-made points: R1 held at %.0f mOhm above SOC 0.9, %d value floored to 1e-7 Ohm, tau2 %.1f / %.1f s clipped to %.0f s (tau1 held at %.0f s)\n", ...
    1e3 * r_h(1, end), i_h.tables.n_r_floored, p_c5.tau_rc_s(2, top), cl.bound_s, tau_c(1, end));
fprintf("Part D: rest_voltage, fit_ocv_rest corner cases, the selection rule and the table rules PASS\n");

% ======================================================================================
% Part E: run_rule_candidates on a made-up study
% ======================================================================================
[c10e, pe, soc_e] = made_up_records(slow, 9, 360, 3600, noise_mv);   % soc_e: the true SOC of the rests (Part F)
data = struct("datasheet", struct("capacity_ah", 5.2, "v_min", 2.50, "v_max", 4.20, "r_ac_ohm", 0.025), "c10_dis", c10e, "gitt", pe, "gitt_capacity_ah", slow.capacity_ah);
holdouts = made_up_holdouts(slow, noise_mv);
study_dir = fullfile(tmp, "study");
study = bms_engine.ident.identification_study(data, holdouts, study_dir, Label = "made-up cell");
stages = string({study.stages.stage});
assert(any(stages == "S3") && any(stages == "S5"), "the made-up study must hold the stages S3 and S5");
% shipped_stage.json of the made-up study, as run_m50t_study writes it for the real one
plant_stages = stages(stages ~= "S0");
maps = struct([]);
cov = struct();
nval = struct();
vb = struct();
for sname = plant_stages
    vm = bms_engine.ident.derive_validity_map(study, sname);
    maps = [maps, vm]; %#ok<AGROW>
    cov.(sname) = vm.coverage;
    nval.(sname) = numel(vm.map);
    bins = cell(1, numel(vm.map));
    for q = 1:numel(vm.map)
        bins{q} = struct("soc_lo", vm.map(q).soc_lo, "soc_hi", vm.map(q).soc_hi, "c_rate_lo", vm.map(q).c_rate_lo, "c_rate_hi", vm.map(q).c_rate_hi);
    end
    vb.(sname) = bins;
end
h1_pass = stages([study.stages.pass]);
dec = bms_engine.ident.select_shipped_stage(maps, h1_pass(h1_pass ~= "S0"));
shipped = struct("stage", dec.stage, "coverage_by_stage", cov, "n_validated_bins_by_stage", nval, "h1_pass_stages", {cellstr(dec.h1_pass_stages)});
shipped.rule4_sensitivity = struct("cases", {{struct("case", "as_decided", "oxford_counted", {{}}, "validated_bins", vb)}});
fid = fopen(fullfile(study_dir, "shipped_stage.json"), "w", "n", "UTF-8");
fwrite(fid, jsonencode(shipped, "PrettyPrint", true), "char");
fclose(fid);

out_dir = fullfile(tmp, "candidates");
out = bms_engine.ident.run_rule_candidates(OutDir = out_dir, Study = struct("data", data, "holdouts", holdouts), PlantDir = study_dir);
cn = [out.candidates.name];
assert(isequal(cn, ["s5_pseudo", "s5_rest", "tau_pulse_pseudo", "tau_pulse_rest", "sat_cap_pseudo", "sat_cap_rest", "one_pair_pseudo", "one_pair_rest"]), "eight candidates in a fixed order");
% ("s5", "pseudo") is S5 and ("one_pair", "pseudo") is S3 of the study, number for number
assert(out.reference_check.passed && out.reference_check.s5_max_rel_dev == 0 && out.reference_check.s3_max_rel_dev == 0, ...
    "(s5, pseudo) / (one_pair, pseudo) must be the stages S5 / S3 of identification_study on the same records (deviation %.3g / %.3g)", ...
    out.reference_check.s5_max_rel_dev, out.reference_check.s3_max_rel_dev);
s5 = study.stages(stages == "S5");
s3 = study.stages(stages == "S3");
for j = 1:numel(holdouts)
    assert(out.table.rmse_mv(1, j) == s5.holdouts(j).rmse_mv && out.table.max_abs_mv(1, j) == s5.holdouts(j).max_abs_mv && ...
        out.table.rmse_mv(7, j) == s3.holdouts(j).rmse_mv && out.table.max_abs_mv(7, j) == s3.holdouts(j).max_abs_mv, ...
        "hold-out %s: the candidates (s5, pseudo) and (one_pair, pseudo) must score exactly as the stages S5 and S3", holdouts(j).id);
end
assert(abs(out.candidates(1).map.coverage - cov.S5) < 1e-12 && ~out.candidates(1).rule3.ahead_of_the_study_stages, ...
    "the map of (s5, pseudo) must be the map of S5, and a tie with S5 is not ahead of it");
% ("tau_pulse", "rest") is stage S7 of the study (added 2026-11-30; both are built by
% bms_engine.ident.rule_params), number for number: tables, scores and map. As one more stage
% it is numbered after S7 and tied with it, so it is not ahead.
assert(any(stages == "S7") && isfile(fullfile(study_dir, "m50t_s7.json")), "the made-up study must hold the stage S7");
assert(isfield(out.reference_check, "s7_max_rel_dev") && out.reference_check.s7_max_rel_dev == 0, ...
    "(tau_pulse, rest) must be the stage S7 of identification_study on the same records, number for number");
s7 = study.stages(stages == "S7");
for j = 1:numel(holdouts)
    assert(out.table.rmse_mv(4, j) == s7.holdouts(j).rmse_mv && out.table.max_abs_mv(4, j) == s7.holdouts(j).max_abs_mv, ...
        "hold-out %s: the candidate (tau_pulse, rest) must score exactly as the stage S7", holdouts(j).id);
end
assert(abs(out.candidates(4).map.coverage - cov.S7) < 1e-12 && out.candidates(4).rule3.as_stage == "S8" && ~out.candidates(4).rule3.ahead_of_the_study_stages, ...
    "the map of (tau_pulse, rest) must be the map of S7; as stage S8 it is tied with S7 and not ahead of it");
% what S7 was built from is in the study: the two rules, tau2 within the pulse, the anchors
% of its OCV table; capacity, SOC grid and R0 are those of S5
q7 = study.s7;
p5e = jsondecode(fileread(fullfile(study_dir, "m50t_s5.json")));
p7e = jsondecode(fileread(fullfile(study_dir, "m50t_s7.json")));
assert(q7.rc_rule == "tau_pulse" && q7.ocv_rule == "rest" && all(q7.tau_s(2, q7.used) <= q7.duration_s(q7.used) * (1 + 1e-12)) && ...
    q7.n_anchors == numel(pe) + 1 && q7.ocv_monotone && p7e.n_rc == 2 && ~isfield(p7e, "hysteresis") && string(p7e.stage) == "S7" && ...
    p7e.capacity_ah == p5e.capacity_ah && isequal(p7e.soc_bp, p5e.soc_bp) && isequal(p7e.r0_ohm, p5e.r0_ohm) && ~isequal(p7e.ocv_v, p5e.ocv_v), ...
    "S7: the rules tau_pulse and rest, tau2 within the pulse, one anchor per rest and one at SOC 1, no hysteresis, capacity / SOC grid / R0 of S5");
for k = 1:8
    c = out.candidates(k);
    vmk = c.map;
    assert(c.rule3.ahead_of_the_study_stages == (vmk.coverage > max(cell2mat(struct2cell(cov))) + 1e-12), "candidate %s: rule 3 puts a candidate ahead exactly when its coverage is the largest", c.name);
    assert(c.n_changed_rules == double(c.rc_rule ~= "s5") + double(c.ocv_rule ~= "pseudo") && isequal(c.p.soc_bp, grid) && c.p.capacity_ah == out.candidates(1).p.capacity_ah && ...
        isequal(c.p.r0_ohm, out.candidates(1).p.r0_ohm), "candidate %s: capacity, R0 and the SOC grid are the same for every candidate", c.name);
    f = fullfile(out_dir, "m50t_" + c.name + ".json");
    txt = fileread(f);
    j = jsondecode(txt);
    cp = bms_engine.m50t_cell_params(c.p.stage, File = f);
    assert(cp.n_rc == c.p.n_rc && max(abs(cp.ocv_v(:, 2)' - c.p.ocv_v)) == 0 && contains(j.notes, "CANDIDATE") && contains(j.notes, """" + c.rc_rule + """") && ...
        contains(j.notes, """" + c.ocv_rule + """") && ~j.identified_from.shipped && contains(j.source, "records passed in") && ~isfield(j, "validity") && ...
        string(cp.file_sha256) == c.file_sha256, "candidate %s: the cell file must load, name its rules and say that it is not shipped", c.name);
    assert_no_wall_clock(txt, f);
    assert_no_machine_path(txt, f, [string(repo), tmp]);
end
% the candidates differ where their rules differ, and only there
assert(isequal(out.candidates(1).p.r_rc_ohm, out.candidates(2).p.r_rc_ohm) && ~isequal(out.candidates(1).p.ocv_v, out.candidates(2).p.ocv_v) && ...
    isequal(out.candidates(2).p.ocv_v, out.candidates(4).p.ocv_v) && isequal(out.candidates(2).p.ocv_v, out.candidates(8).p.ocv_v) && ...
    isequal(out.candidates(1).p.tau_rc_s, out.candidates(5).p.tau_rc_s) && all(out.candidates(5).rc.r_ohm(2, :) < out.candidates(1).rc.r_ohm(2, :)) && ...
    out.candidates(7).p.n_rc == 1 && max(out.candidates(3).rc.tau_s(2, :) ./ out.candidates(3).rc.duration_s) <= 1 + 1e-12, ...
    "the OCV rule rest gives one table whatever the RC rule; sat_cap keeps the time constants; tau_pulse keeps tau2 within the pulse");
% the selection is the rule applied to the table of this run
sel = out.selection;
chk = bms_engine.ident.select_rule_candidate(cn, [out.candidates.n_changed_rules], out.table.rmse_mv(:, 1)', out.table.max_abs_mv(:, 1)', out.table.rmse_mv(:, 2)');
assert(sel.selected == chk.selected && isequal(sel.eligible, chk.eligible) && isequal(sel.tied, chk.tied) && startsWith(sel.reasoning, chk.reasoning) && ...
    numel(sel.selected_vs_today) == numel(holdouts), "the selection of run_rule_candidates must be select_rule_candidate on its own table");
sm_txt = fileread(fullfile(out_dir, "summary.json"));
assert_no_wall_clock(sm_txt, "summary.json");
assert_no_machine_path(sm_txt, "summary.json", [string(repo), tmp]);
sm = jsondecode(sm_txt);
assert(numel(sm.candidates) == 8 && isequal(size(sm.rmse_mv_table), [8, numel(holdouts)]) && max(abs(sm.rmse_mv_table(:) - out.table.rmse_mv(:))) < 1e-12 && ...
    string(sm.selection.selected) == sel.selected && numel(sm.candidates(1).holdouts(1).bins) == 10 && isfield(sm.candidates(1).holdouts(1).bins, "mean_mv") && ...
    isfield(sm.candidates(1), "validity_map") && isfield(sm.candidates(1), "rule3") && contains(sm.scope, "passed in"), "summary.json content");
% the same records give the same bytes: no creation time and no folder name is in a file
out_dir2 = fullfile(tmp, "candidates_again");
bms_engine.ident.run_rule_candidates(OutDir = out_dir2, Study = struct("data", data, "holdouts", holdouts), PlantDir = study_dir);
for f = ["summary.json", "m50t_" + cn + ".json"]
    assert(string(bms_engine.sha256_files(fullfile(out_dir, f))) == string(bms_engine.sha256_files(fullfile(out_dir2, f))), ...
        "a second run on the same records must write the same bytes: %s differs", f);
end
fprintf("Part E: made-up study: (s5, pseudo) = S5 and (one_pair, pseudo) = S3 number for number; H2 RMSE %s mV; selected %s\n", ...
    strjoin(compose("%s %.2f", cn', out.table.rmse_mv(:, 2))', ", "), sel.selected);
fprintf("Part E: run_rule_candidates on a made-up study PASS\n");

% ======================================================================================
% Part F: stage S7 with a non-empty PulseFit, and S7 stopped by a check on the data (added
% after the review of 2026-11-30: before it, S7 was only ever built with the default PulseFit)
% ======================================================================================
% RelaxSocShift = false (a sensitivity run): the RC points of every stage sit at the onset
% SOC, but a rested voltage still belongs to the SOC after its pulse. The anchors of S7 must
% sit at the true SOC of the rests, one per rest and a separate one at SOC 1 (at the onset SOC
% the first rest would fall onto SOC 1 and merge with it), so the OCV table of S7 is the one of
% the default study; its RC tables move with the points.
dir_ns = fullfile(tmp, "study_no_soc_shift");
study_ns = bms_engine.ident.identification_study(data, holdouts, dir_ns, Label = "made-up cell", PulseFit = struct("RelaxSocShift", false));
q_ns = study_ns.s7;
assert(isequal(string({study_ns.stages.stage}), stages) && isfield(q_ns, "stage") && max(abs(q_ns.soc_relax - sort([pe.soc]))) < 1e-12, ...
    "RelaxSocShift = false: every stage, S7 built, its RC points at the onset SOC");
assert(q_ns.n_anchors == numel(pe) + 1 && max(abs(q_ns.anchors.soc(1:end - 1) - soc_e)) < 1e-9 && abs(q_ns.anchors.soc(end) - 1) < 1e-12 && ...
    isequal(q_ns.anchors.soc, q7.anchors.soc) && isequal(q_ns.anchors.v_rest, q7.anchors.v_rest), ...
    "RelaxSocShift = false: the anchors of S7 must sit at the true SOC of the rests (largest deviation %.3g), one per rest and one at SOC 1, as in the default study", ...
    max(abs(q_ns.anchors.soc(1:min(end - 1, numel(soc_e))) - soc_e(1:min(end, numel(q_ns.anchors.soc) - 1)))));
p7_ns = jsondecode(fileread(fullfile(dir_ns, "m50t_s7.json")));
assert(isequal(p7_ns.ocv_v, p7e.ocv_v) && ~isequal(p7_ns.r_rc_ohm, p7e.r_rc_ohm), "RelaxSocShift = false: the OCV table of S7 as in the default study, the RC tables moved to the onset SOC");
% FitRC = false: S2 and S7 set FitRC = true in their copy of PulseFit (before, S7 handed
% FitRC = false on and fit_rc_rule stopped the whole study), so the study completes and every
% stage file is the one of the default study, byte for byte (same Label, same records)
dir_nf = fullfile(tmp, "study_fitrc_false");
study_nf = bms_engine.ident.identification_study(data, holdouts, dir_nf, Label = "made-up cell", PulseFit = struct("FitRC", false));
assert(isequal(string({study_nf.stages.stage}), stages) && isfield(study_nf.s7, "stage"), "FitRC = false: the study must complete with every stage, S7 built");
for sname = stages
    f = "m50t_" + lower(sname) + ".json";
    assert(string(bms_engine.sha256_files(fullfile(dir_nf, f))) == string(bms_engine.sha256_files(fullfile(study_dir, f))), "FitRC = false: %s differs from the default study", f);
end
% a check of the identification functions stops S7 on the data: pulses without a duration and
% no capacity of their SOC axis, so the SOC of a rest is not known. S3 and S5 put their RC
% values at the onset SOC (fit_pulses warns); the OCV rule rest of S7 stops, and the study goes
% on without S7 and says why.
data_nd = rmfield(data, "gitt_capacity_ah");
data_nd.gitt = rmfield(data.gitt, "duration_s");
dir_nd = fullfile(tmp, "study_no_duration");
w_dur = warning("off", "bms_engine:ident:noPulseDuration");
w_soc = warning("off", "bms_engine:ident:noRelaxSoc");
study_nd = bms_engine.ident.identification_study(data_nd, holdouts, dir_nd, Label = "made-up cell without pulse durations");
warning(w_soc);
warning(w_dur);
st_nd = string({study_nd.stages.stage});
assert(isequal(st_nd, stages(stages ~= "S7")) && ~isfield(study_nd.s7, "stage") && isfield(study_nd.s7, "skipped_reason") && ...
    contains(study_nd.s7.skipped_reason, "bms_engine:ident:ocvAnchors") && ~isfile(fullfile(dir_nd, "m50t_s7.json")) && isfile(fullfile(dir_nd, "m50t_s5.json")), ...
    "without pulse durations and capacity: S7 must be skipped with its reason and every other stage built (stages %s)", strjoin(st_nd, ", "));
sj_nd = jsondecode(fileread(fullfile(dir_nd, "study.json")));
assert(isfield(sj_nd.s7, "skipped_reason") && string(sj_nd.s7.skipped_reason) == study_nd.s7.skipped_reason, "study.json must carry the reason why S7 was skipped");
fprintf("Part F: RelaxSocShift = false: S7 anchors at the true SOC of the rests (OCV table of S7 unchanged); FitRC = false: every stage file as in the default study; no pulse durations: %s\n", ...
    study_nd.s7.skipped_reason);
fprintf("Part F: S7 with a non-empty PulseFit PASS\n");

rmdir(tmp, "s");
fprintf("identification rule candidates test PASS (%.0f s)\n", toc(t_test));


function truth = made_up_cell(kind)
% Made-up two-pair cells (no measured value in them). Tables on SOC 0:0.05:1.
%   "slow"   slow pair 700..1000 s: longer than a 360 s pulse (the bound and the cap act)
%   "fast"   slow pair 120..200 s: shorter than a 360 s pulse (no rule is active)
%   "steep"  R0 and R2 rise steeply below SOC 0.2; pairs of 20 s and 150 s
x = linspace(0, 1, 21);
shape = x.^0.4 .* (0.7 + 0.3 * x);                   % a concave OCV between 2.6 V and 4.15 V
truth = struct("capacity_ah", 5.0, "soc_bp", x, "n_rc", 2);
truth.ocv_v = 2.60 + (4.15 - 2.60) * (shape - shape(1)) / (shape(end) - shape(1));
switch kind
    case "slow"
        truth.r0_ohm = 0.024 + 0.008 * (1 - x).^2;
        truth.r_rc_ohm = [0.009 + 0.004 * (1 - x); 0.007 + 0.005 * (1 - x)];
        truth.tau_rc_s = [35 + 25 * x; 700 + 300 * x];
    case "fast"
        truth.r0_ohm = 0.025 + 0.008 * (1 - x).^2;
        truth.r_rc_ohm = [0.008 + 0.004 * (1 - x); 0.006 + 0.006 * (1 - x)];
        truth.tau_rc_s = [15 + 10 * x; 120 + 80 * x];
    case "steep"
        truth.r0_ohm = 0.025 + 0.060 * exp(-x / 0.08);
        truth.r_rc_ohm = [0.010 * ones(size(x)); 0.008 + 0.040 * exp(-x / 0.08)];
        truth.tau_rc_s = [20 * ones(size(x)); 150 * ones(size(x))];
end
end


function [c10, pulses, soc_relax] = made_up_records(truth, n_pulses, t_pulse, t_rest, noise_mv)
% The two fitting records of a made-up cell, built with ecm_simulate at 1 s (pulses) and 10 s
% (low-rate discharge):
%   c10     one C/10 discharge from SOC 1 for exactly 10 h, so that it ends at the truth SOC 0
%           and the SOC axis of the fit is the SOC axis of the truth
%   pulses  n_pulses discharge pulses of t_pulse seconds, each moving 1 / (n_pulses + 1) of the
%           capacity, each followed by a rest of t_rest seconds; one simulation from the rested
%           SOC 1, so the pairs carry over from pulse to pulse. The current of a sample is held
%           until the next one: the onset sample holds the step of R0 alone, and the first rest
%           sample is the instant the current stops.
%   soc_relax  truth SOC of the rest after each pulse, ascending
cap = truth.capacity_ah;
t = (0:10:36000)';
i = -cap / 10 * ones(size(t));
v = bms_engine.ident.ecm_simulate(truth, t, i, 1.0);
c10 = struct("t", t, "i", i, "v", v + noise_mv * 1e-3 * randn(size(v)));

i_p = -cap * 3600 / (n_pulses + 1) / t_pulse;
one = [i_p * ones(t_pulse, 1); zeros(t_rest, 1)];
ii = [0; repmat(one, n_pulses, 1)];
tt = (0:numel(ii) - 1)';
[vv, ss] = bms_engine.ident.ecm_simulate(truth, tt, ii, 1.0);
vv = vv + noise_mv * 1e-3 * randn(size(vv));
pulses = struct("soc", {}, "i_pulse", {}, "v_before", {}, "v_step", {}, "t_relax", {}, "v_relax", {}, "duration_s", {});
soc_relax = zeros(1, n_pulses);
for k = 1:n_pulses
    s = 2 + (k - 1) * (t_pulse + t_rest);           % onset sample
    e = s + t_pulse;                                % first rest sample
    last = e + t_rest - 1;                          % last rest sample before the next onset
    pulses(k) = struct("soc", ss(s), "i_pulse", i_p, "v_before", vv(s - 1), "v_step", vv(s), ...
        "t_relax", tt(e:last) - tt(e), "v_relax", vv(e:last), "duration_s", tt(e) - tt(s));
    soc_relax(k) = ss(e);
end
soc_relax = fliplr(soc_relax);
end


function h = made_up_holdouts(truth, noise_mv)
% Two hold-outs of a made-up cell, with every field identification_study and
% run_rule_candidates read: H1 five long pulses with rests (primary), H2 a constant 0.5C
% discharge. Both start at SOC 0.95.
cap = truth.capacity_ah;
i1 = [0; repmat([-0.5 * cap * ones(1080, 1); zeros(1800, 1)], 5, 1)];
t1 = (0:numel(i1) - 1)';
v1 = bms_engine.ident.ecm_simulate(truth, t1, i1, 0.95);
t2 = (0:1:5760)';
i2 = -0.5 * cap * ones(size(t2));
v2 = bms_engine.ident.ecm_simulate(truth, t2, i2, 0.95);
mk = @(id, label, t, i, v, primary) struct("id", id, "label", label, "record", "made-up", "t", t, "i", i, "v", v + noise_mv * 1e-3 * randn(size(v)), ...
    "soc0", 0.95, "capacity_ah", cap, "capacity_ref_source", "made-up table capacity", "capacity_ref_is_fit", false, "primary", primary, ...
    "aged", false, "other_temperature", false, "cell_type_uncertain", false, "direction", "discharge", "h0", 1, "h0_basis", "made-up");
h = [mk("H1", "five long pulses (made-up)", t1, i1, v1, true), mk("H2", "0.5C discharge (made-up)", t2, i2, v2, false)];
end


function rc = hand_made_rc(rule, soc_relax, r_ohm, tau_s, duration_s)
% An RC fit as bms_engine.ident.fit_rc_rule returns it, with hand-made points: the fields that
% rule_params reads for the OCV rule "pseudo" (every point used; R0 linear over made-up onset
% SOC values; the options of the rule as fit_pulses reports them: tau2 <= 1 x the pulse for
% "tau_pulse", tau2 > 3 tau1)
n = numel(soc_relax);
soc_on = linspace(0.05, 0.95, n);
ratio = Inf;
if rule == "tau_pulse"
    ratio = 1;
end
fit = struct("soc_bp", soc_on, "r0_ohm", 0.030 - 0.005 * soc_on, "tau2_max_pulse_ratio", ratio, "two_rc", struct("tau2_min_ratio", 3));
rc = struct("rule", rule, "n_rc", 2, "stage", "S5", "soc_relax", soc_relax, "used", true(1, n), "r_ohm", r_ohm, "tau_s", tau_s, ...
    "duration_s", duration_s, "soc_range", [min(soc_relax), max(soc_relax)], "fit", fit);
end


function i_p = pulse_currents(pulses, fit)
% pulse currents in the order of the fit (every made-up pulse has the same current)
i_p = pulses(1).i_pulse * ones(1, fit.n_pulses);
end


function y = flat_table(soc, val, grid)
% linear between the points, held flat outside
y = interp1(soc, val, min(max(grid, min(soc)), max(soc)), "linear");
end


function assert_no_wall_clock(txt, file)
% no creation time: no created_utc key and no ISO-8601 date-time anywhere in the file
assert(isempty(regexp(char(txt), """created_utc""\s*:", "once")), "%s holds a created_utc field", file);
assert(isempty(regexp(char(txt), "\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?", "once")), "%s holds a date-time", file);
end


function assert_no_machine_path(txt, file, roots)
% no absolute path of this machine (repository root, temporary folder) inside the file
t = lower(strrep(string(txt), "\\", "/"));
for r = roots
    q = lower(strrep(string(r), "\", "/"));
    assert(~contains(t, q), "%s holds the machine-dependent path %s", file, r);
end
assert(isempty(regexp(char(t), "(?<![a-z0-9])[a-z]:/(?!/)", "once")), "%s holds an absolute Windows path", file);
end
