% Per-cell identification of the LG M50T cells of Piombo et al. (2024) from their single-cell
% records (bms_engine.data.piombo2024, piombo2024_pulses, bms_engine.ident.identify_piombo_cell,
% run_piombo_cells). No module-level record is read anywhere in this test.
%   Part 0: the data citations. The four Zenodo citations are unchanged, the Mendeley Data
%           record has its own.
%   Part 1: synthetic cell with MADE-UP parameters (two RC pairs). Its two records are built
%           with ecm_simulate in the step structure and with the logging of the public files
%           (C/20 discharge to 2.5 V; 30 min rest, then nine cycles of 1C / 6 min, rest 60 min,
%           -2.66 A / 10 s, rest 40 s, +2.0 A / 10 s, rest 120 s, a multi-sine step, rest
%           120 s; the first sample of a step one logging interval after the step starts, one
%           extra sample at the end of every step). The segmentation, the identification and
%           the checks of run_piombo_cells must recover the truth within the tolerances
%           stated and justified below. Needs no data.
%   Part 2: one real cell (P7): the structure of its records and of its plant file. SKIPPED
%           with a message when the data folder is absent.
%   Added 2026-11-30 (candidate rules RcRule / OcvRule; nothing above was changed):
%   Part 1b: the eight combinations on the made-up records: the defaults are the rules as they
%           were, byte for byte; every other combination loads and names its rules.
%   Part 2b: P7: the default cell file keeps its SHA-256; the rules tau_pulse / rest run.
%   Part 2c: the aged cell Y1 (reader, step indices 4 / 6 / 8, nine pulses of each kind).
%   Added after a review of 2026-11-30: in Part 1 the two-pair results of the made-up 1C
%   pulses against frozen numbers of the code of commit eeda7e5, and in Part 1b the anchor at
%   SOC 1 of the OCV rule "rest" with an offset on the logged rest current (both need no data).
% Every output goes to a temporary folder that is removed at the end; runs/ is not written.
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_piombo_cells.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
t_test = tic;
tmp = string(tempname);
mkdir(tmp);

% ======================================================================================
% Part 0: citations
% ======================================================================================
old = struct();
old.r7235858 = "Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022). Data from: ""Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes"" [data set]. Zenodo. https://doi.org/10.5281/zenodo.7235858. Licence CC BY 4.0";
old.r10637534 = "Kirkaldy N., Samieian M.A., Offer G., Marinescu M., Patel Y. (2024). Data from: ""Lithium-ion battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells"" [data set]. Zenodo. https://doi.org/10.5281/zenodo.10637534. Licence CC BY 4.0";
old.r23627601 = "Mori F.S.M., Costa A.G., Morrey D., Collier G. (2026). Motorsport battery digital twin: physics-informed neural networks solving the Single Particle Model with Electrolyte [data set]. Zenodo. https://doi.org/10.5281/zenodo.23627601. Licence CC BY 4.0";
old.r4032561 = "Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E. (2020). Experimental data for ""Development of Experimental Techniques for Parameterization of Multi-scale Lithium-ion Battery Models"" [data set]. Zenodo. https://doi.org/10.5281/zenodo.4032561. Licence CC BY 4.0";
for id = ["7235858", "10637534", "23627601", "4032561"]
    assert(bms_engine.data.citation(id) == old.("r" + id) + ".", "citation(%s) without a role changed", id);
    assert(bms_engine.data.citation(id, "a role") == old.("r" + id) + " (a role).", "citation(%s) with a role changed", id);
end
assert(bms_engine.data.citation(7235858) == old.r7235858 + ".", "citation of a numeric record id changed");
cite_new = "Piombo G., Fasolato S., Heymer R., Hidalgo M.F., Faraji Niri M., Raimondo D.M., Marco J., Onori S. (2024). Full factorial design of experiments dataset for parallel-connected lithium-ion cells imbalanced performance investigation [data set]. Mendeley Data, V2. https://doi.org/10.17632/zh58byr53c.2. Licence CC BY 4.0";
assert(bms_engine.data.citation("zh58byr53c") == cite_new + ".", "citation of the Mendeley Data record");
assert(bms_engine.data.citation("zh58byr53c", "x") == cite_new + " (x).", "citation of the Mendeley Data record with a role");
try
    bms_engine.data.citation("0000");
    error("test:unreachable", "an unknown record did not raise");
catch err
    assert(err.identifier == "bms_engine:data:citation" && string(err.message) == "citation: unknown Zenodo record 0000", ...
        "the error for an unknown record changed: %s", err.message);
end
fprintf("Part 0: citations PASS (four Zenodo citations unchanged, Mendeley Data record added)\n");

% ======================================================================================
% Part 1: synthetic cell with made-up parameters
% ======================================================================================
rng(20261129, "twister");
truth = struct("capacity_ah", 4.90, "soc_bp", linspace(0, 1, 21), "n_rc", 2);
x = truth.soc_bp;
shape = x.^0.35 .* (0.75 + 0.25 * x);                                   % concave OCV, 2.50..4.20 V
truth.ocv_v = 2.50 + (4.20 - 2.50) * (shape - shape(1)) / (shape(end) - shape(1));
truth.r0_ohm = 0.026 + 0.010 * (1 - x).^2;                              % 26..36 mOhm
truth.r_rc_ohm = [0.010 + 0.004 * (1 - x); 0.008 + 0.006 * (1 - x)];    % R1 10..14, R2 8..14 mOhm
truth.tau_rc_s = [40 + 30 * x; 700 + 300 * x];                          % tau1 40..70 s, tau2 700..1000 s
noise_mv = 0.3;
[ocv, hppc, soc_true] = synthetic_records(truth, noise_mv);
fprintf("Part 1: synthetic records: C/20 %d samples, %.3f h, ends at %.4f V; pulse record %d samples, %.2f h, truth SOC at its end %.4f\n", ...
    numel(ocv.t), ocv.t(end) / 3600, ocv.v(end), numel(hppc.t), hppc.t(end) / 3600, soc_true(end));

% ---- segmentation
cap_rec = 0.2425 * ocv.t(end) / 3600;                  % the charge the constant-current record moves
[long, short, holdout, seg] = bms_engine.data.piombo2024_pulses(hppc, cap_rec);
assert(seg.n_long == 9 && seg.n_short == 9 && seg.n_charge == 9 && seg.n_variable == 9 && seg.n_segments == 36, ...
    "segmentation: %d long, %d short, %d charge, %d variable segments, expected 9 of each", seg.n_long, seg.n_short, seg.n_charge, seg.n_variable);
assert(seg.step_check.available && seg.step_check.ok, "segmentation: step cross-check failed: %s", strjoin(seg.step_check.issues, "; "));
assert(isequal(seg.step_check.steps.variable, [17 18 19 20 21]) && isequal(seg.long.cycle', 1:9) && isequal(seg.short.cycle', 1:9), "segmentation: step / cycle bookkeeping");
assert(isequal(sort(string(fieldnames(long))), sort(["soc"; "i_pulse"; "v_before"; "v_step"; "t_relax"; "v_relax"; "duration_s"])) && ...
    isequal(fieldnames(long), fieldnames(short)), "segmentation: the pulses must have exactly the fit_pulses fields");
% durations: the onset sample comes one logging interval after the step starts and so does the
% first rest sample, so the duration is the step length (360 s, 10 s) plus the 0.0515 s between
% the end of a step and the start of the next one in the synthetic rig
assert(all(abs(seg.long.duration_s - 360.0515) < 1e-6) && all(abs(seg.short.duration_s - 10.0515) < 1e-6), "segmentation: pulse durations %s / %s", ...
    mat2str(seg.long.duration_s', 8), mat2str(seg.short.duration_s', 8));
assert(all(abs(seg.long.dt_step_s - 1.05) < 1e-6) && all(abs(seg.short.dt_step_s - 0.15) < 1e-6), "segmentation: time from the last rest sample to the onset sample");
assert(all(abs([long.i_pulse] + 4.85) < 1e-12) && all(abs([short.i_pulse] + 2.66) < 1e-12), "segmentation: pulse currents");
assert(all(abs(seg.long.relax_s - 3599.0015) < 1e-6) && all(seg.long.relax_n == 3601), "segmentation: the rest after a 1C pulse must be the whole 60 min rest");
% v_before is the last rest sample, v_step the first sample under current
kb = seg.short.before_idx;
ko = seg.short.onset_idx;
assert(all(hppc.i(kb) == 0) && all(hppc.i(ko) == -2.66) && all(ko == kb + 1) && isequal([short.v_before]', hppc.v(kb)) && isequal([short.v_step]', hppc.v(ko)), ...
    "segmentation: v_before / v_step samples of the short pulses");
% SOC of the pulses: Ah moved before the pulse, against the truth simulation (trapezoid on the
% logged samples against the exact charge of the simulation grid: below 1 mAh)
ah_true = (1 - soc_true([seg.long.before_idx; seg.short.before_idx])) * truth.capacity_ah;
ah_seg = (1 - [long.soc, short.soc]') * cap_rec;
assert(max(abs(ah_true - ah_seg)) < 1e-3, "segmentation: Ah before the pulses differ from the truth by up to %.2e Ah", max(abs(ah_true - ah_seg)));
assert(long(1).soc == 1 && all(diff([long.soc]) < 0) && all(diff([short.soc]) < 0), "segmentation: the first 1C pulse starts at SOC 1 and the SOC falls");
% hold-out windows: exactly the charge-pulse step; the multi-sine steps except samples at rest
% level at their edges; nothing of them in the pulses for fitting
ms_step = ismember(hppc.step, 17:21);
assert(isequal(holdout.charge_pulse, hppc.step == 14), "hold-out: the charge-pulse mask must be the samples of step 14");
assert(~any(holdout.multisine & ~ms_step) && all(abs(hppc.i(ms_step & ~holdout.multisine)) < 0.05) && nnz(ms_step & ~holdout.multisine) <= 18, ...
    "hold-out: the multi-sine mask must be the multi-sine steps, except rest-level samples at their edges");
assert(isequal(holdout.mask, holdout.charge_pulse | holdout.multisine) && numel(holdout.windows) == 18 && ~any(holdout.mask & seg.fit_mask), "hold-out: masks");
assert(nnz(abs(hppc.i(holdout.multisine)) < 0.05) > 0, "the synthetic multi-sine must cross zero inside a window (rest-level samples that do not split it)");
fprintf("Part 1: segmentation PASS (9 + 9 pulses, 18 hold-out windows with %d samples, %d rest-level samples inside the multi-sine windows, %d multi-sine step samples at rest level outside)\n", ...
    nnz(holdout.mask), nnz(abs(hppc.i(holdout.multisine)) < 0.05), nnz(ms_step & ~holdout.multisine));

% ---- identification and checks through the driver (records passed in: nothing is read from disk)
out = bms_engine.ident.run_piombo_cells("SYN", OutDir = tmp, Records = struct("SYN", struct("ocv", ocv, "hppc", hppc)));
p = out.cells.p;
info = out.cells.info;
grid = [0:0.025:0.2, 0.25:0.05:1];
assert(isequal(size(p.soc_bp), [1 25]) && max(abs(p.soc_bp - grid)) < 1e-12 && p.n_rc == 2 && p.has_rc && isequal(size(p.r_rc_ohm), [2 25]) && ...
    isequal(size(p.tau_rc_s), [2 25]) && isequal(p.r1_ohm, p.r_rc_ohm(1, :)) && isequal(p.tau1_s, p.tau_rc_s(1, :)) && string(p.stage) == "S5", "parameter struct fields");

% capacity. By the SOC convention the capacity IS the charge the low-rate record moves down to
% 2.5 V: recovered exactly (trapezoid of a constant current). It is below the made-up table
% capacity because the terminal voltage reaches 2.5 V while the truth SOC is still slightly
% above 0: about (R0 + R1 + R2) * 0.2425 A = 16 mV above the truth OCV(0), which the first
% table segment (9 V per unit SOC) reaches at SOC 0.002. Tolerance against the table capacity
% 0.5 %.
assert(abs(p.capacity_ah - cap_rec) < 1e-9, "capacity %.6f Ah is not the charge of the C/20 record %.6f Ah", p.capacity_ah, cap_rec);
cap_dev = p.capacity_ah / truth.capacity_ah - 1;
assert(abs(cap_dev) < 0.005, "capacity %.4f Ah deviates %.3f %% from the table capacity", p.capacity_ah, 100 * cap_dev);

% R0. At the nine pulse SOCs the error is the voltage noise on two samples, sqrt(2) * 0.3 mV /
% 2.66 A = 0.16 mOhm (0.5 % of 30 mOhm, one sigma), plus the RC voltage built in the 0.1 s
% before the first sample (0.02 mOhm). Tolerance 3 % (about 5 sigma). Between the points the
% table is linear (the made-up R0 is a parabola: 0.03 mOhm more); outside them it is held
% flat, which is asserted as such and not against the truth.
soc_p0 = soc_true(seg.short.before_idx(end:-1:1))';          % truth SOC of the pulses, ascending
r0_true = interp1(x, truth.r0_ohm, soc_p0);
r0_err = max(abs(info.r0.r0_ohm ./ r0_true - 1));
inside0 = grid >= info.r0.soc_range(1) & grid <= info.r0.soc_range(2);
r0_tab_err = max(abs(p.r0_ohm(inside0) ./ interp1(x, truth.r0_ohm, grid(inside0)) - 1));
assert(r0_err < 0.03 && r0_tab_err < 0.03, "R0 recovery %.2f %% at the pulses, %.2f %% on the grid inside the identified range (limit 3 %%)", 100 * r0_err, 100 * r0_tab_err);
assert(all(p.r0_ohm(grid < info.r0.soc_range(1)) == info.r0.r0_ohm(1)) && all(p.r0_ohm(grid > info.r0.soc_range(2)) == info.r0.r0_ohm(end)) && ...
    info.tables.r0_n_grid_below >= 4 && info.tables.r0_n_grid_above >= 2, "R0 must be held flat outside the identified SOC range");

% RC pairs at the nine relaxation SOCs against the truth tables at the truth SOC of the rest.
soc_p2 = soc_true(seg.long.end_idx(end:-1:1))';              % truth SOC during the rests, ascending
u = info.rc.used;
assert(all(u) && info.rc.n == 9 && info.rc.n_excluded_short == 0 && info.rc.n_excluded_no_fit == 0, "every 1C pulse of the synthetic record must enter the RC fit");
rc_true = [interp1(x, truth.r_rc_ohm(1, :), soc_p2); interp1(x, truth.r_rc_ohm(2, :), soc_p2); interp1(x, truth.tau_rc_s(1, :), soc_p2); interp1(x, truth.tau_rc_s(2, :), soc_p2)];
rc_fit = [info.rc.r_ohm; info.rc.tau_s];
rc_err = max(abs(rc_fit ./ rc_true - 1), [], 2)';
fprintf("Part 1: RC recovery at the nine rests: R1 %.2f %%, R2 %.2f %%, tau1 %.2f %%, tau2 %.2f %% (largest deviation); relaxation fit residual %.3f..%.3f mV\n", ...
    100 * rc_err, min(info.rc.rmse_relax_mv), max(info.rc.rmse_relax_mv));
% The two pairs ARE separately recoverable for this truth (time constants 40..70 s and
% 700..1000 s against a 360 s pulse and a 3600 s rest logged at 1 s). R1 comes out low by about
% 1 / tau1 (1.4..2.5 %): the first rest sample is logged 1 s after the current stops and
% fit_pulses takes the amplitudes at that sample. R2 belongs to a pulse that sweeps 10 % SOC,
% over which the made-up R2 changes by up to 6 %, and a pulse does not start fully rested.
% Tolerance 10 % for the resistances (the tolerance of the two-RC part of
% test_ident_synthetic) and 5 % for the time constants, which do not depend on the amplitudes.
% The residual of the two-exponential fit must be at the noise level (0.3 mV).
assert(all(rc_err(1:2) < 0.10) && all(rc_err(3:4) < 0.05), "RC recovery R1 %.2f %%, R2 %.2f %% (limit 10 %%), tau1 %.2f %%, tau2 %.2f %% (limit 5 %%)", 100 * rc_err);
assert(all(info.rc.rmse_relax_mv < 2 * noise_mv), "two-exponential fit residual %.3f mV above twice the noise", max(info.rc.rmse_relax_mv));
% Frozen reference (added after the review of 2026-11-30; Part 1b compares the default rules
% with the new code itself). The two-pair results of fit_pulses with its defaults on these
% made-up 1C pulses (rng 20261129; CapacityAh = the capacity of the C/20 record) as the code of
% commit eeda7e5 gives them, before the options Tau2MaxPulseRatio and SaturationFactorMax
% existed: computed once with that file (git show eeda7e5:engine/+bms_engine/+ident/fit_pulses.m,
% run outside the repository) and written here with mat2str(x, 17), which gives the doubles
% back exactly. A change of the default path fails here, without the data set. Bit for bit.
PC_REF_R = [0.013226228446701046 0.012849122712524695 0.012482009380429798 0.012112050799622699 0.011719023845419398 0.011323270027971117 0.010966210097824208 0.010557678518766066 0.010184612894087178;0.012954642984551214 0.012404242293375551 0.011788610508794635 0.011250839684083016 0.010646387674285872 0.010048089499677042 0.0095084069873195096 0.0089088456239156868 0.0082582009592662656];
PC_REF_TAU = [42.995833710829231 46.299965727481251 49.152937241635804 52.259340679013356 55.114391115016247 58.141330737760413 61.139522086360266 63.729910092652673 66.848057089097367;729.81158667212685 765.01321852929834 791.69187005209142 825.67651997232781 853.85866400582631 882.06052169915574 916.8097667419778 935.16877409498898 975.92664400696242];
PC_REF_RMSE = [0.30507635084755469 0.29824901617799493 0.29577507706249823 0.29775324724957786 0.30008335577787099 0.29278103939372313 0.30126812589530366 0.30200544496188814 0.30347070651997404];
tw_ref = info.fit_rc.two_rc;
assert(isequal(tw_ref.r_ohm, PC_REF_R) && isequal(tw_ref.tau_s, PC_REF_TAU) && isequal(tw_ref.rmse_relax_mv, PC_REF_RMSE) && ...
    isequal(info.rc.r_ohm, PC_REF_R) && isequal(info.rc.tau_s, PC_REF_TAU), ...
    "fit_pulses with its defaults no longer gives the two-pair results of the code of eeda7e5 on the made-up 1C pulses (largest relative difference %.3g)", ...
    max(abs([tw_ref.r_ohm(:) ./ PC_REF_R(:); tw_ref.tau_s(:) ./ PC_REF_TAU(:); tw_ref.rmse_relax_mv(:) ./ PC_REF_RMSE(:)] - 1)));
flat_ok = true;
for row = 1:2
    flat_ok = flat_ok && all(p.r_rc_ohm(row, grid < info.rc.soc_range(1)) == info.rc.r_ohm(row, 1)) && all(p.r_rc_ohm(row, grid > info.rc.soc_range(2)) == info.rc.r_ohm(row, end)) && ...
        all(p.tau_rc_s(row, grid < info.rc.soc_range(1)) == info.rc.tau_s(row, 1)) && all(p.tau_rc_s(row, grid > info.rc.soc_range(2)) == info.rc.tau_s(row, end));
end
assert(flat_ok && info.tables.n_r_floored == 0, "the RC tables must be held flat outside the identified SOC range");
% inside the identified range the tables are the linear interpolation of the pulse values
inside2 = grid >= info.rc.soc_range(1) & grid <= info.rc.soc_range(2);
rel = @(a, b) max(abs(a - b) ./ abs(b));
lin_dev = rel(p.r0_ohm(inside0), interp1(info.r0.soc, info.r0.r0_ohm, grid(inside0)));
for row = 1:2
    lin_dev = max([lin_dev, rel(p.r_rc_ohm(row, inside2), interp1(info.rc.soc_relax, info.rc.r_ohm(row, :), grid(inside2))), ...
        rel(p.tau_rc_s(row, inside2), interp1(info.rc.soc_relax, info.rc.tau_s(row, :), grid(inside2)))]);
end
assert(lin_dev < 1e-12 && nnz(inside0) == 25 - info.tables.r0_n_grid_below - info.tables.r0_n_grid_above && ...
    nnz(inside2) == 25 - info.tables.rc_n_grid_below - info.tables.rc_n_grid_above, "inside the identified SOC range the tables must be linear between the pulse values");
assert(max(abs(info.rc.soc_relax - soc_p2)) < 0.004 && max(abs(info.r0.soc - soc_p0)) < 0.004, "pulse SOCs differ from the truth SOC by more than the capacity difference explains");

% OCV on the grid against the made-up table.
ocv_dev_mv = 1e3 * (p.ocv_v - interp1(x, truth.ocv_v, grid));
core = grid >= 0.1 - 1e-9 & grid <= 0.95 + 1e-9;
fprintf("Part 1: capacity %.4f Ah (table %.2f Ah, %+.3f %%); R0 %.2f %% (pulses) / %.2f %% (grid); OCV deviation %+.2f..%+.2f mV over SOC 0.1..0.95, %+.2f mV at SOC 1, %+.2f mV at SOC 0; r_dc %.2f mOhm\n", ...
    p.capacity_ah, truth.capacity_ah, 100 * cap_dev, 100 * r0_err, 100 * r0_tab_err, min(ocv_dev_mv(core)), max(ocv_dev_mv(core)), ocv_dev_mv(end), ocv_dev_mv(1), 1e3 * info.r_dc_ohm);
% One mean resistance (r_dc, about 53 mOhm against 44..64 mOhm locally) corrects the whole
% C/20 curve: up to 11 mOhm * 0.2425 A = 2.7 mV. The SOC axis ends 0.17 % above the truth SOC 0
% (see the capacity), which shifts the curve by up to 0.0017 * 2.3 V per unit SOC = 4 mV at
% SOC 0.1 and less above, against the under-correction there. Tolerance 5 mV for SOC
% 0.1..0.95. At SOC 1 the RC voltages of the truth have not built up when the record starts
% (it has no rest sample), so the steady-state correction is (R1 + R2) * 0.2425 A = 4.4 mV too
% large there on top of the mean-against-local difference: tolerance 10 mV. At SOC 0 and at
% SOC 1 the table is by construction the last / first sample of the record plus the
% correction; that is asserted as such (the truth OCV at SOC 0 is not the reference: by the
% SOC convention SOC 0 is where the loaded cell reaches 2.5 V).
assert(max(abs(ocv_dev_mv(core))) < 5 && abs(ocv_dev_mv(end)) < 10, "OCV deviation %.2f mV over SOC 0.1..0.95 (limit 5 mV), %.2f mV at SOC 1 (limit 10 mV)", ...
    max(abs(ocv_dev_mv(core))), ocv_dev_mv(end));
assert(abs(p.ocv_v(1) - (ocv.v(end) + info.r_dc_ohm * 0.2425)) < 1e-9 && abs(p.ocv_v(end) - (ocv.v(1) + info.r_dc_ohm * 0.2425)) < 1e-9 && ...
    abs(info.ocv.correction_mv - 1e3 * info.r_dc_ohm * 0.2425) < 1e-9, "the OCV table ends must be the record ends plus the correction r_dc * |i|");
assert(abs(info.r_dc_ohm - mean(p.r0_ohm + sum(p.r_rc_ohm, 1))) < 1e-15, "r_dc must be the mean over the SOC grid of R0 + R1 + R2");
assert(info.ocv.ocv_monotone && all(diff(p.ocv_v) > 0), "the identified OCV must increase with SOC");

% replay (check a) and hold-out windows (check b) of the driver
ra = out.cells.replay;
hb = out.cells.holdout;
fprintf("Part 1: replay (a) SOC 0.1..0.9 RMSE %.2f mV, max %.2f mV (%d of %d samples; all samples RMSE %.2f, max %.2f mV); hold-out (b) RMSE %.2f mV, max %.2f mV, |i| up to %.2f A (multi-sine %.2f / %.2f mV, charge pulses %.2f / %.2f mV)\n", ...
    ra.rmse_mv, ra.max_abs_mv, ra.n_window, ra.n_samples, ra.rmse_all_mv, ra.max_abs_all_mv, hb.all.rmse_mv, hb.all.max_abs_mv, hb.all.max_abs_current_a, ...
    hb.multisine.rmse_mv, hb.multisine.max_abs_mv, hb.charge_pulse.rmse_mv, hb.charge_pulse.max_abs_mv);
assert(ra.contains_fitting_data && ~hb.fitting_data && ra.n_samples == numel(hppc.t) && hb.all.n_samples == nnz(holdout.mask) && hb.n_windows == 18 && numel(hb.windows) == 18, "check bookkeeping");
assert(hb.all.max_abs_current_a == max(abs(hppc.i(holdout.mask))) && abs(hb.multisine.current_min_a + 12) < 1e-9 && hb.charge_pulse.max_abs_current_a == 2.0, ...
    "largest |current| of the hold-out windows");
% the two sums of squares must add up
ss = hb.multisine.rmse_mv^2 * hb.multisine.n_samples + hb.charge_pulse.rmse_mv^2 * hb.charge_pulse.n_samples;
assert(abs(ss / hb.all.n_samples - hb.all.rmse_mv^2) < 1e-9, "hold-out metrics of the two kinds must add up to the total");
% What is left in the replay of the identified model on its own pulse record: the OCV deviation
% above (up to 2 mV in SOC 0.1..0.95, a bias), the R0 error times the current (1.2 % of 30 mOhm
% at up to 12.6 A = 4.5 mV at the multi-sine peaks), the low R1 (2.6 % of 12 mOhm at 4.85 A =
% 1.5 mV), the current steps that the replay applies one logging interval late (ecm_simulate
% holds the previous current up to the first sample of a step: 1..2 mV for some seconds after a
% step) and the 0.3 mV noise. The worst cases add up to about 7 mV at a multi-sine peak.
% Tolerances: RMSE 4 mV and largest error 12 mV, for the SOC window of check (a) and for the
% hold-out windows of check (b).
assert(ra.rmse_mv < 4 && ra.max_abs_mv < 12, "replay (a): RMSE %.2f mV (limit 4), max %.2f mV (limit 12)", ra.rmse_mv, ra.max_abs_mv);
assert(hb.all.rmse_mv < 4 && hb.all.max_abs_mv < 12, "hold-out (b): RMSE %.2f mV (limit 4), max %.2f mV (limit 12)", hb.all.rmse_mv, hb.all.max_abs_mv);
% the numbers of the driver are the ones of a replay done here
mv = bms_engine.ident.validate_ecm(p, struct("t", hppc.t, "i", hppc.i, "v", hppc.v, "soc0", 1));
assert(mv.rmse_mv == ra.rmse_mv && mv.max_abs_mv == ra.max_abs_mv && sqrt(mean(mv.err_mv(holdout.mask).^2)) == hb.all.rmse_mv && ...
    max(abs(mv.err_mv(holdout.mask))) == hb.all.max_abs_mv, "the driver must report the numbers of validate_ecm on the same record");
% check (c): the samples under the current of the nine 1C pulses, which the step index of the made-up record names
% (step 10). The same limits as for the replay: these samples are part of it.
uc = out.cells.under_load;
one_c = hppc.step == 10;
assert(uc.n_pulses == 9 && numel(uc.pulses) == 9 && uc.all.n_samples == nnz(one_c) && abs(uc.all.rmse_mv - sqrt(mean(mv.err_mv(one_c).^2))) < 1e-12 && ...
    uc.in_window.n_samples > 0 && uc.in_window.n_samples <= uc.all.n_samples, "check (c): the samples of the nine 1C pulses");
assert(uc.in_window.rmse_mv < 4 && uc.in_window.max_abs_mv < 12, "under load (c): RMSE %.2f mV (limit 4), max %.2f mV (limit 12)", uc.in_window.rmse_mv, uc.in_window.max_abs_mv);
fprintf("Part 1: under the current of the 1C pulses (c) SOC 0.1..0.9 RMSE %.2f mV, max %.2f mV, mean %+.2f mV (%d samples)\n", ...
    uc.in_window.rmse_mv, uc.in_window.max_abs_mv, uc.in_window.mean_mv, uc.in_window.n_samples);
% negative control: the limits can fail. The same model with R0 raised by 30 % misses them.
p_bad = p;
p_bad.r0_ohm = 1.3 * p.r0_ohm;
mb = bms_engine.ident.validate_ecm(p_bad, struct("t", hppc.t, "i", hppc.i, "v", hppc.v, "soc0", 1));
assert(sqrt(mean(mb.err_mv(holdout.mask).^2)) > 4 && max(abs(mb.err_mv(holdout.mask))) > 12, "negative control: a model with R0 + 30 %% must miss the hold-out limits");
% no voltage sample of a hold-out window enters a fit: with 1 V added to every one of them the
% identification returns the same parameters, bit for bit
hppc_shift = hppc;
hppc_shift.v(holdout.mask) = hppc_shift.v(holdout.mask) + 1;
p_shift = bms_engine.ident.identify_piombo_cell("SYN", OcvRecord = ocv, HppcRecord = hppc_shift);
assert(isequal(p_shift, p), "the identified parameters changed when only the voltage of the hold-out windows was changed");
fprintf("Part 1: replay limits, negative control (R0 + 30 %%: hold-out RMSE %.1f mV) and hold-out independence PASS\n", sqrt(mean(mb.err_mv(holdout.mask).^2)));

% plant file of the synthetic cell
file = fullfile(tmp, "SYN.json");
txt = fileread(file);
c = jsondecode(txt);
for f = ["stage", "source", "capacity_ah", "soc_bp", "temp_bp_k", "ocv_v", "r0_ohm", "n_rc", "r_rc_ohm", "tau_rc_s", "v_range_v", "has_rc", "notes", "r1_ohm", "tau1_s", "identified_from"]
    assert(isfield(c, f), "plant file lacks %s", f);
end
assert(isequal(size(c.ocv_v), [25 3]) && isequal(size(c.r0_ohm), [25 3]) && isequal(size(c.r_rc_ohm), [2 25]) && isequal(size(c.tau_rc_s), [2 25]) && ...
    isequal(c.temp_bp_k(:)', [273.15 298.15 318.15]) && all(c.ocv_v(:, 1) == c.ocv_v(:, 2)) && all(c.ocv_v(:, 2) == c.ocv_v(:, 3)) && c.n_rc == 2 && c.has_rc && string(c.stage) == "S5", ...
    "plant file tables: N x 3 copies, RC tables 2 x N");
assert(~contains(c.source, "Mendeley") && contains(c.source, "records passed in") && ~isfield(c.identified_from, "dataset_doi") && isempty(c.identified_from.inputs), ...
    "a cell identified from records passed in must not name the data set as its source");
assert(max(abs(c.ocv_v(:, 1)' - p.ocv_v)) == 0 && max(abs(c.r_rc_ohm(:) - p.r_rc_ohm(:))) == 0 && c.capacity_ah == p.capacity_ah, "plant file numbers must be the identified ones, digit for digit");
cp = bms_engine.m50t_cell_params("S5", File = file);
assert(cp.n_rc == 2 && isequal(cp.v_range_v, [0 inf]) && string(cp.hysteresis.model) == "none" && cp.file_sha256 == out.cells.file_sha256, "plant file must load through m50t_cell_params");
assert_no_wall_clock(txt, file);
assert_no_machine_path(txt, file, [string(repo), tmp]);
sm = fileread(fullfile(tmp, "summary.json"));
assert_no_wall_clock(sm, "summary.json");
assert_no_machine_path(sm, "summary.json", [string(repo), tmp]);
sj = jsondecode(sm);
assert(numel(sj.cells) == 1 && string(sj.cells.cell) == "SYN" && numel(sj.cells.r0_points.soc) == 9 && numel(sj.cells.rc_points.tau2_s) == 9 && ...
    sj.cells.check_a_replay.contains_fitting_data && numel(sj.cells.check_b_holdout.windows) == 18, "summary.json content");
fprintf("Part 1: synthetic self-test PASS\n");

% ---- Part 1b: the candidate rules of 2026-11-30 (RcRule, OcvRule) on the same made-up records.
% The defaults are the rules above, number for number and byte for byte; every other
% combination gives a file that loads and names its rules. What the rules do to the numbers is
% tested with made-up cells in test_ident_rule_candidates.
p_same = bms_engine.ident.identify_piombo_cell("SYN", OcvRecord = ocv, HppcRecord = hppc, RcRule = "s5", OcvRule = "pseudo");
assert(isequal(p_same, p), "the rules s5 / pseudo named explicitly must be the default identification");
rec_in = struct("SYN", struct("ocv", ocv, "hppc", hppc));
n_combo = 0;
for rc_rule = ["s5", "tau_pulse", "sat_cap", "one_pair"]
    for ocv_rule = ["pseudo", "rest"]
        n_combo = n_combo + 1;
        dir_r = fullfile(tmp, "rules_" + rc_rule + "_" + ocv_rule);
        orr = bms_engine.ident.run_piombo_cells("SYN", OutDir = dir_r, Records = rec_in, RcRule = rc_rule, OcvRule = ocv_rule);
        pr = orr.cells.p;
        ir = orr.cells.info;
        fr = fullfile(dir_r, "SYN.json");
        tr_txt = fileread(fr);
        jr = jsondecode(tr_txt);
        sr = jsondecode(fileread(fullfile(dir_r, "summary.json")));
        n_pairs = 2 - double(rc_rule == "one_pair");
        cpr = bms_engine.m50t_cell_params(pr.stage, File = fr);
        assert(pr.n_rc == n_pairs && isequal(size(pr.r_rc_ohm), [n_pairs 25]) && isequal(size(pr.tau_rc_s), [n_pairs 25]) && cpr.n_rc == n_pairs && ...
            max(abs(cpr.ocv_v(:, 2)' - pr.ocv_v)) == 0 && pr.capacity_ah == p.capacity_ah && isequal(pr.r0_ohm, p.r0_ohm) && isequal(pr.soc_bp, p.soc_bp), ...
            "%s / %s: %d RC pair(s), a file that loads, and the capacity, R0 and SOC grid of the default rules", rc_rule, ocv_rule, n_pairs);
        assert(string(sr.rc_rule) == rc_rule && string(sr.ocv_rule) == ocv_rule && string(sr.cells.rc_rule) == rc_rule && string(sr.cells.ocv_rule) == ocv_rule && ...
            ir.rc_rule == rc_rule && ir.ocv_rule == ocv_rule && ir.ocv.ocv_monotone, "%s / %s: summary.json and info must name the rules; the OCV table must increase", rc_rule, ocv_rule);
        assert_no_wall_clock(tr_txt, fr);
        assert_no_machine_path(tr_txt, fr, [string(repo), tmp]);
        if rc_rule == "s5" && ocv_rule == "pseudo"
            assert(orr.cells.file_sha256 == out.cells.file_sha256 && isequal(pr, p) && numel(ir.choices) == 6 && ~isfield(jr.identified_from, "rc_rule"), ...
                "the default rules must write the cell file of the rules as they were, byte for byte");
        else
            assert(contains(jr.notes, "CANDIDATE") && contains(jr.notes, """" + rc_rule + """") && contains(jr.notes, """" + ocv_rule + """") && ...
                string(jr.identified_from.rc_rule) == rc_rule && string(jr.identified_from.ocv_rule) == ocv_rule && numel(ir.choices) == 8 && ...
                contains(jr.source, """" + rc_rule + """") && orr.cells.file_sha256 ~= out.cells.file_sha256, "%s / %s: the cell file must name its rules", rc_rule, ocv_rule);
        end
        u_r = ir.rc.used;
        switch rc_rule
            case "tau_pulse"
                assert(all(ir.rc.tau_s(2, u_r) <= ir.rc.duration_s(u_r) * (1 + 1e-12)) && all(ir.rc.tau_s(2, u_r) > 3 * ir.rc.tau_s(1, u_r)), "tau_pulse: tau2 within the pulse and above 3 tau1");
            case "sat_cap"
                assert(all(ir.rc.sat_factor(:) <= 1 / (1 - exp(-1))) && isequal(ir.rc.tau_s, info.rc.tau_s) && all(ir.rc.r_ohm(2, u_r) < info.rc.r_ohm(2, u_r)), ...
                    "sat_cap: the time constants of the default fit, every factor capped, the slow pair smaller");
            case "one_pair"
                assert(string(pr.stage) == "S3" && isequal(ir.rc.r_ohm, info.rc.one_pair.r1_ohm) && isequal(ir.rc.tau_s, info.rc.one_pair.tau1_s) && ~isfield(sr.cells.rc_points, "r2_ohm"), ...
                    "one_pair: the one-pair fit that fit_pulses also returns for the default rules, stage S3");
        end
        if ocv_rule == "rest"
            an = ir.ocv.anchors;
            % ten anchors: the nine rests after the 1C pulses and the rest at full charge (SOC 1)
            assert(numel(an.soc) == 10 && abs(an.soc(end) - 1) < 1e-12 && isnan(ir.r_dc_ohm) && max(abs(an.v_rest(1:9) - ir.rc.v_rest_end)) < 1e-15 && ...
                max(abs(an.soc(1:9) - ir.rc.soc_relax)) < 1e-15 && abs(pr.ocv_v(end) - an.v_rest(end)) < 1e-12, ...
                "rest: ten anchors, the table at SOC 1 is the rested voltage at full charge");
            % the rested voltage at full charge is the mean of the last 60 s of the first rest (step 9)
            k9 = find(hppc.step == 9);
            assert(abs(an.v_rest(end) - bms_engine.ident.rest_voltage(hppc.t(k9), hppc.v(k9))) < 1e-15 && all(ir.fit_mask(k9(hppc.t(k9) >= hppc.t(k9(end)) - 60))) && ...
                ~any(ir.fit_mask & holdout.mask), "rest: the anchor at SOC 1 and the samples it uses");
            % D: every rested voltage lies above the low-rate curve under load (a discharge), by the
            % steady-state drop of the made-up cell (44..64 mOhm at 0.2425 A = 11..16 mV), less at
            % SOC 1 where the record starts before the pairs have built up (R0 alone: 6 mV)
            assert(all(an.d_v > 0.004) && all(an.d_v < 0.020), "rest: D %.1f..%.1f mV outside 4..20 mV", 1e3 * min(an.d_v), 1e3 * max(an.d_v));
            if rc_rule == "s5"
                % no voltage sample of a hold-out window enters the rest anchors either
                p_rs = bms_engine.ident.identify_piombo_cell("SYN", OcvRecord = ocv, HppcRecord = hppc_shift, OcvRule = "rest");
                assert(isequal(p_rs, pr), "OCV rule rest: the parameters changed when only the voltage of the hold-out windows was changed");
            end
        else
            assert(isempty(ir.ocv.anchors.soc) && abs(ir.r_dc_ohm - mean(pr.r0_ohm + sum(pr.r_rc_ohm, 1))) < 1e-15, "pseudo: the constant is the grid mean of R0 + the RC resistances of the rule in use");
        end
    end
end
assert(n_combo == 8, "eight combinations of the candidate rules");
% the anchor at SOC 1 does not hang on the Coulomb-counted SOC of the first 1C pulse (added after
% the review of 2026-11-30): with an offset of 1e-4 A on every rest-level sample of the made-up
% pulse record that pulse starts about 1e-5 above SOC 1, and the rest at full charge is still
% found by the rest test alone
hppc_off = hppc;
at_rest = abs(hppc.i) < 0.05;
hppc_off.i(at_rest) = hppc.i(at_rest) + 1e-4;
[~, i_off] = bms_engine.ident.identify_piombo_cell("SYN", OcvRecord = ocv, HppcRecord = hppc_off, OcvRule = "rest");
an_off = i_off.ocv.anchors;
assert(abs(i_off.rc.soc_onset(end) - 1) > 1e-6 && numel(an_off.soc) == 10 && an_off.soc(end) == 1 && startsWith(an_off.kind(end), "end of the rest at full charge"), ...
    "OCV rule rest: the anchor at SOC 1 must be kept when the logged rest current has an offset (first 1C pulse at SOC %.7f, %d anchors)", ...
    i_off.rc.soc_onset(end), numel(an_off.soc));
fprintf("Part 1b: the eight combinations of RcRule and OcvRule on the made-up records PASS (defaults byte-identical; anchor at SOC 1 kept with a rest-current offset, first pulse at SOC %.7f)\n", ...
    i_off.rc.soc_onset(end));

% ======================================================================================
% Part 2: one real cell
% ======================================================================================
root = bms_engine.data.data_root();
have = isfolder(fullfile(root, "mendeley_zh58byr53c"));
% a missing folder must raise a clear error whether or not the data is here
try
    bms_engine.data.piombo2024("ocv", "P7", DataRoot = fullfile(tmp, "no_such_data_root"));
    error("test:unreachable", "a missing data folder did not raise");
catch err
    assert(err.identifier == "bms_engine:data:missingFolder" && contains(err.message, "10.17632/zh58byr53c.2"), "unexpected error for a missing data folder: %s", err.message);
end
if ~have
    fprintf("Part 2 SKIPPED: the data set folder mendeley_zh58byr53c is not under %s (Mendeley Data, https://doi.org/10.17632/zh58byr53c.2)\n", root);
else
    names = bms_engine.data.piombo2024("list");
    assert(any(names == "P7"), "cell P7 not found among %s", strjoin(names, " "));
    ro = bms_engine.data.piombo2024("ocv", "p7");
    rh = bms_engine.data.piombo2024("hppc", "P7");
    for r = {ro, rh}
        q = r{1};
        assert(q.t(1) == 0 && all(diff(q.t) > 0) && iscolumn(q.t) && iscolumn(q.i) && iscolumn(q.v) && iscolumn(q.temp_c) && q.n == numel(q.t) && ...
            ~any(isnan(q.v)) && strlength(q.sha256) == 64 && q.cell == "P7" && q.source.doi == "10.17632/zh58byr53c.2", "%s record: reader contract", q.kind);
        assert(startsWith(q.member, "Full factorial design") && contains(q.member, "1_Single_cell_characterisation/NMC_cells/") && ~contains(q.member, "Module_level"), ...
            "%s record: member must be a single-cell file inside the data set folder", q.kind);
    end
    assert(all(ro.i < 0) && ro.v(1) > 4.1 && ro.v(end) < 2.51 && ~isfield(ro, "step"), "ocv record: one discharge from full to the 2.5 V cut-off");
    assert(isequal(unique(rh.cycle)', 1:9) && iscolumn(rh.step) && rh.i(1) == 0 && rh.v(1) > 4.15 && rh.v(1) < 4.21, "hppc record: nine cycles, starting rested at full charge");
    try
        bms_engine.data.piombo2024("hppc", "P99");
        error("test:unreachable", "a missing cell did not raise");
    catch err
        assert(err.identifier == "bms_engine:data:missingFile", "unexpected error for a missing cell: %s", err.message);
    end
    try
        bms_engine.data.piombo2024("hppc", "cell7");
        error("test:unreachable", "a bad cell name did not raise");
    catch err
        assert(err.identifier == "bms_engine:data:badCell", "unexpected error for a bad cell name: %s", err.message);
    end

    out2 = bms_engine.ident.run_piombo_cells("P7", OutDir = fullfile(tmp, "real"));
    p7 = out2.cells.p;
    i7 = out2.cells.info;
    sg = i7.segmentation;
    assert(sg.n_long == 9 && i7.rc.n == 9, "P7: %d 1C pulses, expected nine", sg.n_long);
    assert(sg.n_short == 9 && i7.r0.n == 9, "P7: %d 10 s discharge pulses, expected nine", sg.n_short);
    assert(sg.n_charge == 9 && sg.n_variable == 9 && numel(i7.holdout.windows) == 18, "P7: nine charge pulses and nine multi-sine steps expected");
    assert(sg.step_check.available && sg.step_check.ok, "P7: step cross-check failed: %s", strjoin(sg.step_check.issues, "; "));
    assert(p7.capacity_ah > 4.7 && p7.capacity_ah < 5.0, "P7: capacity %.4f Ah outside 4.7..5.0 Ah", p7.capacity_ah);
    assert(all(diff(p7.ocv_v) > 0) && i7.ocv.ocv_monotone, "P7: the OCV table must increase with SOC");
    assert(all(sg.long.duration_s > 355 & sg.long.duration_s < 365) && all(sg.short.duration_s > 9.5 & sg.short.duration_s < 10.5) && all(sg.short.dt_step_s < 0.5), ...
        "P7: pulse durations / logging of the short pulses");
    assert(all(abs([i7.rc.i_pulse_a] + 4.85) < 0.01) && all(abs(i7.r0.i_pulse_a + 2.66) < 0.01), "P7: pulse currents");
    assert(i7.r0.soc(end) < 0.92 && i7.r0.soc(end) > 0.88 && i7.r0.soc(1) < 0.12 && i7.r0.soc(1) > 0.07 && abs(i7.rc.soc_onset(end) - 1) < 1e-12, "P7: SOC of the pulses");
    assert(all(p7.r0_ohm > 0.010 & p7.r0_ohm < 0.060) && all(p7.r_rc_ohm(:) > 0) && all(p7.tau_rc_s(:) > 0) && all(p7.tau_rc_s(2, :) > 3 * p7.tau_rc_s(1, :) - 1e-9), "P7: tables positive, R0 10..60 mOhm, tau2 > 3 tau1");
    assert(isequal(isnan([out2.cells.replay.rmse_mv, out2.cells.replay.max_abs_mv, out2.cells.holdout.all.rmse_mv, out2.cells.holdout.all.max_abs_mv]), false(1, 4)) && ...
        out2.cells.holdout.all.max_abs_current_a > 15, "P7: checks (a) and (b) must give numbers, the multi-sine reaches more than 15 A");
    f7 = fullfile(tmp, "real", "P7.json");
    t7 = fileread(f7);
    c7 = jsondecode(t7);
    assert(contains(c7.source, cite_new + " (") && contains(c7.source, "Data in Brief 53 (2024) 110227") && string(c7.identified_from.dataset_doi) == "10.17632/zh58byr53c.2", "P7 plant file: citation in source");
    assert(numel(c7.identified_from.inputs) == 2 && all(strlength(string({c7.identified_from.inputs.sha256})) == 64) && ...
        all(contains(string({c7.identified_from.inputs.member}), "1_Single_cell_characterisation/NMC_cells/")), "P7 plant file: the two input files with their SHA-256");
    assert_no_wall_clock(t7, f7);
    assert_no_machine_path(t7, f7, [string(repo), tmp, root]);
    cp7 = bms_engine.m50t_cell_params("S5", File = f7);
    assert(cp7.n_rc == 2 && abs(cp7.capacity_ah - p7.capacity_ah) < 1e-12 && isequal(size(cp7.ocv_v), [25 3]), "P7 plant file must load through m50t_cell_params");
    fprintf("Part 2: real cell P7 PASS (capacity %.4f Ah, 9 + 9 pulses, 18 hold-out windows, OCV monotone, plant file loads)\n", p7.capacity_ah);

    % ---- Part 2b (added 2026-11-30): the default rules still write the cell file of P7 as it
    % was on 2026-11-29, byte for byte (this SHA-256 is the one of that file; it changes only
    % with the data, with the rules or with the text of the file), and the candidate rules run
    % on a real cell
    assert(out2.cells.file_sha256 == "3c5b42e3897e413f4ab6f1ac2933eda418ee71fe9a7c2ce419a3654fa3b27aaf", ...
        "P7: the cell file of the default rules changed (SHA-256 %s)", out2.cells.file_sha256);
    out3 = bms_engine.ident.run_piombo_cells("P7", OutDir = fullfile(tmp, "real_rules"), RcRule = "tau_pulse", OcvRule = "rest");
    i3 = out3.cells.info;
    assert(isfile(fullfile(tmp, "real_rules", "P7.json")) && all(i3.rc.tau_s(2, :) <= i3.rc.duration_s * (1 + 1e-12)) && numel(i3.ocv.anchors.soc) == 10 && ...
        i3.ocv.ocv_monotone && out3.cells.p.capacity_ah == p7.capacity_ah && isequal(out3.cells.p.r0_ohm, p7.r0_ohm) && ...
        out3.cells.file_sha256 ~= out2.cells.file_sha256, "P7 with the rules tau_pulse / rest: tau2 within the pulse, ten anchors, a monotone OCV table, capacity and R0 unchanged");
    % the rested voltage at full charge is above the first sample of the C/20 record (which is
    % under load), and the table at SOC 1 is that rested voltage
    assert(i3.ocv.anchors.d_v(end) > 0.005 && i3.ocv.anchors.d_v(end) < 0.030 && abs(out3.cells.p.ocv_v(end) - i3.ocv.anchors.v_rest(end)) < 1e-12 && ...
        i3.ocv.anchors.v_rest(end) > 4.18 && i3.ocv.anchors.v_rest(end) < 4.20, "P7 with the OCV rule rest: the anchor at SOC 1");
    fprintf("Part 2b: P7: default cell file unchanged (SHA-256); rules tau_pulse / rest: tau2 %.0f..%.0f s, D %+.1f..%+.1f mV at ten anchors\n", ...
        min(i3.rc.tau_s(2, :)), max(i3.rc.tau_s(2, :)), 1e3 * min(i3.ocv.anchors.d_v), 1e3 * max(i3.ocv.anchors.d_v));

    % ---- Part 2c (added 2026-11-30): the aged cell Y1 (folder Aged_cells): the same current
    % steps under other step indices, which the reader names for the cross-check
    ry = bms_engine.data.piombo2024("hppc", "y1");
    oy = bms_engine.data.piombo2024("ocv", "Y1");
    assert(ry.aged && oy.aged && ~rh.aged && ry.cell == "Y1" && isequal(ry.pulse_steps, [4 6 8]) && isequal(rh.pulse_steps, [10 12 14]) && ry.t(1) == 0 && ...
        contains(ry.member, "1_Single_cell_characterisation/Aged_cells/") && contains(oy.member, "1_Single_cell_characterisation/Aged_cells/") && ...
        contains(ry.source.cell_type, "aged") && ~contains(ry.member, "Module_level"), "Y1: reader contract of the aged cell");
    outy = bms_engine.ident.run_piombo_cells("Y1", OutDir = fullfile(tmp, "real_y1"));
    sy = outy.cells.info.segmentation;
    assert(sy.n_long == 9 && sy.n_short == 9 && sy.n_charge == 9 && sy.n_variable == 9 && sy.step_check.available && sy.step_check.ok && ...
        isequal(sy.step_check.steps.long_discharge, 4) && isequal(sy.step_check.steps.short_discharge, 6) && isequal(sy.step_check.steps.charge, 8), ...
        "Y1: nine pulses of each kind, cross-checked against the step indices 4 / 6 / 8 (%s)", strjoin(sy.step_check.issues, "; "));
    cy1 = jsondecode(fileread(fullfile(tmp, "real_y1", "Y1.json")));
    assert(outy.cells.p.capacity_ah > 4.5 && outy.cells.p.capacity_ah < p7.capacity_ah && all(diff(outy.cells.p.ocv_v) > 0) && contains(cy1.source, "aged cell Y1") && ...
        contains(cy1.source, cite_new + " ("), "Y1: an aged cell (less capacity than P7), a monotone OCV table, a source that says so");
    % summary.json names the folder Aged_cells exactly when the aged cell is among the cells
    assert(contains(outy.summary.scope, "Aged_cells") && contains(outy.summary.data, "aged cell Y1") && ~contains(out2.summary.scope, "Aged_cells") && ...
        ~contains(out2.summary.data, "aged"), "summary.json must name the folder Aged_cells for Y1 and only then");
    fprintf("Part 2c: aged cell Y1 PASS (capacity %.4f Ah, 9 + 9 pulses, step indices 4 / 6 / 8)\n", outy.cells.p.capacity_ah);
end

rmdir(tmp, "s");
fprintf("Piombo single-cell identification test PASS (%.0f s)\n", toc(t_test));


function [ocv, hppc, soc_logged] = synthetic_records(truth, noise_mv)
% The two single-cell records of the public files for a made-up cell, built with ecm_simulate.
% C/20 record: -0.2425 A from SOC 1 with 10 s logging until the terminal voltage reaches 2.5 V;
% no rest sample (the first sample is already under current), as in the public files.
t = (0:10:24 * 3600)';
i = -0.2425 * ones(size(t));
v = bms_engine.ident.ecm_simulate(truth, t, i, 1.0);
k = find(v <= 2.5, 1);
assert(~isempty(k), "synthetic C/20 record never reaches 2.5 V");
ocv = struct("t", t(1:k), "i", i(1:k), "v", v(1:k) + noise_mv * 1e-3 * randn(k, 1), "temp_c", 23 * ones(k, 1));

% Pulse record. Logging as the cycler of the public files does it: a step starts 0.05 s after
% the last sample of the step before; its first sample comes one logging interval later; it
% ends with one extra sample 1.5 ms after its last regular one. The simulation grid also holds
% the instants at which the steps start (the current changes there); those are not logged,
% except the very first sample of the record.
ms_step = [17 18 18 19 19 19 20 20 21];
ms_dur = [120 80 80 66.6 66.6 66.6 65.5 65.5 68.2];
gap = 0.05;
tail = 0.0015;
tt = cell(0, 1);
ii = cell(0, 1);
lg = cell(0, 1);
st = cell(0, 1);
cy = cell(0, 1);
t0 = 0;
for c = 1:9
    % step index, current [A] (NaN: multi-sine), duration [s], logging interval [s]
    steps = [10 -4.85 360 1; 11 0 3600 1; 12 -2.66 10 0.1; 13 0 40 0.1; 14 2.0 10 0.1; 15 0 120 0.1; ms_step(c) NaN ms_dur(c) 0.1; 22 0 120 0.1];
    if c == 1
        steps = [9 0 1800 1; steps]; %#ok<AGROW>
    end
    for s = 1:size(steps, 1)
        dt = steps(s, 4);
        n_s = round(steps(s, 3) / dt);
        rel = (0:n_s)' * dt;
        if isnan(steps(s, 2))
            w = sin(2 * pi * rel / 60 + 0.4) + 0.8 * sin(2 * pi * rel / 17.3 + 1.1) + 0.6 * sin(2 * pi * rel / 5.1 + 2.0) + ...
                0.5 * sin(2 * pi * rel / 1.9 + 0.3) + 0.4 * sin(2 * pi * rel / 0.7 + 1.7);
            w = w - mean(w);                       % about zero net charge
            cur = 12 * w / abs(min(w));            % down to -12 A
        else
            cur = steps(s, 2) * ones(n_s + 1, 1);
        end
        ts = [t0 + rel; t0 + rel(end) + tail];
        cur = [cur; cur(end)]; %#ok<AGROW>
        logged = [isempty(tt); true(n_s + 1, 1)];
        tt{end + 1, 1} = ts; %#ok<AGROW>
        ii{end + 1, 1} = cur; %#ok<AGROW>
        lg{end + 1, 1} = logged; %#ok<AGROW>
        st{end + 1, 1} = steps(s, 1) * ones(n_s + 2, 1); %#ok<AGROW>
        cy{end + 1, 1} = c * ones(n_s + 2, 1); %#ok<AGROW>
        t0 = ts(end) + gap;
    end
end
tt = vertcat(tt{:});
ii = vertcat(ii{:});
lg = vertcat(lg{:});
st = vertcat(st{:});
cy = vertcat(cy{:});
[vv, ss] = bms_engine.ident.ecm_simulate(truth, tt, ii, 1.0);
vv = vv + noise_mv * 1e-3 * randn(size(vv));
hppc = struct("t", tt(lg), "i", ii(lg), "v", vv(lg), "temp_c", 23 * ones(nnz(lg), 1), "cycle", cy(lg), "step", st(lg));
soc_logged = ss(lg);
end


function assert_no_wall_clock(txt, file)
% no creation time: no created_utc key and no ISO-8601 date-time anywhere in the file
assert(isempty(regexp(char(txt), """created_utc""\s*:", "once")), "%s holds a created_utc field", file);
assert(isempty(regexp(char(txt), "\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?", "once")), "%s holds a date-time", file);
end


function assert_no_machine_path(txt, file, roots)
% no absolute path of this machine (repository root, temporary folder, data root) inside the file
t = lower(strrep(string(txt), "\\", "/"));
for r = roots
    q = lower(strrep(string(r), "\", "/"));
    assert(~contains(t, q), "%s holds the machine-dependent path %s", file, r);
end
assert(isempty(regexp(char(t), "(?<![a-z0-9])[a-z]:/(?!/)", "once")), "%s holds an absolute Windows path", file);
end
