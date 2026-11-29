function [p, info] = identify_piombo_cell(cell_name, opts)
%IDENTIFY_PIOMBO_CELL Per-cell equivalent-circuit model of one LG M50T cell of Piombo et al.
%   (2024) from its two single-cell records, by the rules of identification stage S5.
%   [p, info] = bms_engine.ident.identify_piombo_cell("P7")
%   [p, info] = bms_engine.ident.identify_piombo_cell("P7", DataRoot = "D:/data")
%   [p, info] = bms_engine.ident.identify_piombo_cell("SYN", OcvRecord = ocv, HppcRecord = hppc)
%
%   Data: bms_engine.data.piombo2024 (Mendeley Data zh58byr53c, CC BY 4.0), records "ocv" (one
%   C/20 discharge) and "hppc" (nine cycles of a 1C / 6 min pulse with a 60 min rest, a 10 s
%   discharge pulse, a 10 s charge pulse and a multi-sine step). Only single-cell records are
%   read. With OcvRecord and HppcRecord (structs with t, i, v; the pulse record may carry step
%   and cycle) nothing is read from disk: the synthetic self-test uses this.
%
%   Rules (fixed on 2026-11-29 before any result; nothing here is tuned to an error number):
%     1. SOC convention of the repository: SOC 1 at the rested state after the CC-CV charge,
%        SOC 0 at the 2.5 V cut-off of the low-rate discharge; current +charge / -discharge.
%     2. Capacity and OCV: fit_ocv on the C/20 discharge on the SOC grid opts.SocBreakpoints
%        (default 0:0.025:0.2 then 0.05 steps, the grid of identification_study) with
%        R0Correction = mean over the SOC grid of (R0 + R1 + R2), as stage S5 does with its
%        C/10 record. capacity_ah = the charge that record moves.
%     3. R0(SOC): the 10 s DISCHARGE pulses, v_before = last rest sample before the onset,
%        v_step = the first sample under current (0.1 s logging), SOC of each pulse by Coulomb
%        counting from SOC 1 at the first sample of the pulse record with the capacity of
%        rule 2; fit_pulses(..., FitRC = false).
%     4. Two RC pairs: the 1C / 6 min discharge pulses with their 60 min rests, fit_pulses
%        defaults for the two-pair fit (whole rest up to 3600 s, tau2 > 3 tau1, saturation
%        correction, relaxation SOC shift), CapacityAh = the capacity of rule 2. The R0 of
%        that call is not used (1 s logging).
%     5. Tables on the SOC grid: R0 over the onset SOC of the 10 s pulses, the RC values over
%        the relaxation SOC of the 1C pulses, linear between the identified points and held
%        flat outside them; pulses that fit_pulses excludes from the RC fit are left out.
%        (This is the rule as written for this comparison. identification_study differs outside
%        the identified range: it extrapolates R0 linearly on both sides, and its rc_interp
%        holds the RC values flat below the lowest point but extrapolates linearly above the
%        highest one. Its pulses span SOC 1..0.04; here the identified range is about
%        0.1..0.9 only, so the flat hold covers about SOC 0..0.1 and 0.9..1.)
%     6. n_rc = 2, no hysteresis, no temperature dependence.
%   General rules for what the six rules leave open (the same for every cell; info.choices
%   holds them as text, with how often each one acted):
%     - segmentation by current and rest (bms_engine.data.piombo2024_pulses defaults): a rest
%       is a run of |i| < 0.05 A of at least 20 s; a constant-current discharge of at least
%       60 s is a 1C pulse, a shorter one a 10 s pulse; the step index only cross-checks
%     - a 10 s pulse is used for R0 only when its first sample under current comes at most
%       opts.MaxStepDelayS (default 0.5 s) after the last rest sample (rule 3 needs the 0.1 s
%       logging); otherwise the function stops
%     - a 1C pulse without a finite two-pair result (no rest recorded after it) is left out of
%       the RC tables like a truncated pulse
%     - an RC resistance of exactly 0 (the non-negative least squares of fit_pulses can return
%       it) is written as 1e-7 Ohm, the value the plant uses for an RC pair without effect,
%       because the plant readers accept only positive resistances
%
%   p (the fields of the S5 parameter struct of identification_study):
%     stage "S5", capacity_ah, soc_bp (1xN), ocv_v (1xN), r0_ohm (1xN), has_rc true, n_rc 2,
%     r_rc_ohm, tau_rc_s (2xN), r1_ohm, tau1_s (1xN, the first pair)
%   info:
%     cell, capacity_ah, r_dc_ohm (the OCV correction resistance), soc_breakpoints
%     ocv      n, duration_h, i_mean_a, v_first, v_last, correction_mv, ocv_monotone,
%              temp_range_c
%     hppc     n, duration_h, v_first, ah_net, soc_end, temp_range_c
%     r0       per 10 s pulse, sorted by SOC: soc, r0_ohm, cycle, i_pulse_a, duration_s,
%              dt_step_s, v_before, v_step; n, n_used, soc_range
%     rc       per 1C pulse, sorted by relaxation SOC: soc_onset, soc_relax, used, cycle,
%              r_ohm (2xn), tau_s (2xn), amp_v, sat_factor, rmse_relax_mv (time-weighted
%              residual of the two-exponential fit), window_s, v_inf, duration_s, i_pulse_a,
%              relax_n; n, n_used, n_excluded_short, n_excluded_no_fit, nominal_duration_s,
%              soc_range (of the used pulses), one_pair (r1_ohm, tau1_s, rmse_relax_mv of the
%              600 s one-pair fit that fit_pulses also returns; not used for the tables)
%     tables   n_grid_below / n_grid_above the identified range (held flat) for R0 and RC,
%              n_r_floored
%     segmentation  info of piombo2024_pulses (without its sample masks)
%     holdout  the hold-out masks of piombo2024_pulses (charge pulses, multi-sine steps)
%     fit_mask samples of the pulse record whose voltage is handed to fit_pulses
%     inputs   member and sha256 of the two files (empty when records are passed in)
%     choices  text of the general rules above with their counts for this cell
%     fit_r0, fit_rc  the two fit_pulses outputs

arguments
    cell_name (1, 1) string
    opts.DataRoot (1, 1) string = ""
    opts.OcvRecord struct = struct([])
    opts.HppcRecord struct = struct([])
    opts.SocBreakpoints (1, :) double = [0:0.025:0.2, 0.25:0.05:1]
    opts.MaxStepDelayS (1, 1) double = 0.5
end

R_NEGLIGIBLE_OHM = 1e-7;                 % bms_engine.m50t_cell_params: an RC pair without effect
grid = opts.SocBreakpoints;
assert(abs(grid(1)) < 1e-12 && abs(grid(end) - 1) < 1e-12 && all(diff(grid) > 0), "bms_engine:ident:socBreakpoints", ...
    "identify_piombo_cell: SocBreakpoints must increase strictly from 0 to 1");
assert(isempty(opts.OcvRecord) == isempty(opts.HppcRecord), "bms_engine:ident:records", ...
    "identify_piombo_cell: pass both OcvRecord and HppcRecord, or neither");

% ---- records
if isempty(opts.OcvRecord)
    ocv = bms_engine.data.piombo2024("ocv", cell_name, DataRoot = opts.DataRoot);
    hppc = bms_engine.data.piombo2024("hppc", cell_name, DataRoot = opts.DataRoot);
else
    ocv = opts.OcvRecord;
    hppc = opts.HppcRecord;
end
for f = ["t", "i", "v"]
    assert(isfield(ocv, f) && isfield(hppc, f), "bms_engine:ident:records", "identify_piombo_cell: the records need the field %s", f);
end

% ---- rule 2, first part: capacity = the charge the C/20 record moves
[~, ~, cap] = bms_engine.ident.fit_ocv(ocv, SocBreakpoints = grid);

% ---- pulses of the pulse record (segmented by current and rest)
[long, short, holdout, seg] = bms_engine.data.piombo2024_pulses(hppc, cap);
assert(numel(short) >= 2, "bms_engine:ident:pulses", "identify_piombo_cell: %s has %d short discharge pulses, at least 2 are needed for R0(SOC)", cell_name, numel(short));
assert(numel(long) >= 2, "bms_engine:ident:pulses", "identify_piombo_cell: %s has %d long discharge pulses, at least 2 are needed for the RC pairs", cell_name, numel(long));
assert(all(seg.short.dt_step_s <= opts.MaxStepDelayS), "bms_engine:ident:pulses", ...
    "identify_piombo_cell: %s: the first sample under current of a short pulse comes %.2f s after the last rest sample (limit %.2f s); R0 needs the 0.1 s logging", ...
    cell_name, max(seg.short.dt_step_s), opts.MaxStepDelayS);

% ---- rule 3: R0(SOC) from the step of the 10 s discharge pulses
f0 = bms_engine.ident.fit_pulses(short, FitRC = false, CapacityAh = cap);

% ---- rule 4: two RC pairs from the rests after the 1C pulses
f2 = bms_engine.ident.fit_pulses(long, CapacityAh = cap);
tw = f2.two_rc;
assert(tw.fitted, "bms_engine:ident:pulses", "identify_piombo_cell: the two-pair fit did not run");
finite2 = all(isfinite(tw.r_ohm), 1) & all(isfinite(tw.tau_s), 1);
u = f2.rc_used & finite2;
assert(nnz(u) >= 2, "bms_engine:ident:pulses", "identify_piombo_cell: %s has %d usable 1C pulses for the RC fit, at least 2 are needed", cell_name, nnz(u));

% ---- rule 5: tables on the SOC grid, linear inside the identified range, held flat outside
r0 = table_on_grid(f0.soc_bp, f0.r0_ohm, grid);
s_rc = f2.soc_rc_bp(u);
r_rc = [table_on_grid(s_rc, tw.r_ohm(1, u), grid); table_on_grid(s_rc, tw.r_ohm(2, u), grid)];
tau_rc = [table_on_grid(s_rc, tw.tau_s(1, u), grid); table_on_grid(s_rc, tw.tau_s(2, u), grid)];
floored = r_rc < R_NEGLIGIBLE_OHM;
r_rc(floored) = R_NEGLIGIBLE_OHM;
assert(all(r0 > 0) && all(isfinite(r0)) && all(isfinite(r_rc(:))) && all(tau_rc(:) > 0) && all(isfinite(tau_rc(:))), ...
    "bms_engine:ident:tables", "identify_piombo_cell: %s: the identified tables are not finite and positive", cell_name);

% ---- rule 2, second part: OCV with the steady-state resistance R0 + R1 + R2 removed
r_dc = mean(r0 + sum(r_rc, 1));
[soc_bp, ocv_v, cap2] = bms_engine.ident.fit_ocv(ocv, R0Correction = r_dc, SocBreakpoints = grid);
assert(cap2 == cap, "bms_engine:ident:capacity", "identify_piombo_cell: the capacity must not depend on the OCV correction");

% ---- rule 6: the parameter struct (fields of the S5 struct of identification_study)
p = struct("stage", "S5", "capacity_ah", cap, "soc_bp", soc_bp, "ocv_v", ocv_v, "r0_ohm", r0, "has_rc", true, "n_rc", 2);
p.r_rc_ohm = r_rc;
p.tau_rc_s = tau_rc;
p.r1_ohm = r_rc(1, :);
p.tau1_s = tau_rc(1, :);

% ---- info
to = ocv.t(:);
io = ocv.i(:);
vo = ocv.v(:);
th = hppc.t(:);
info = struct();
info.cell = cell_name;
info.capacity_ah = cap;
info.r_dc_ohm = r_dc;
info.soc_breakpoints = grid;
info.ocv = struct("n", numel(to), "duration_h", (to(end) - to(1)) / 3600, "i_mean_a", mean(io), "v_first", vo(1), "v_last", vo(end), ...
    "correction_mv", -1e3 * r_dc * mean(io), "ocv_monotone", all(diff(ocv_v) > 0), "temp_range_c", temp_range(ocv));
info.hppc = struct("n", numel(th), "duration_h", (th(end) - th(1)) / 3600, "v_first", hppc.v(1), "ah_net", seg.ah_net, ...
    "soc_end", seg.soc_end, "temp_range_c", temp_range(hppc));

% 10 s pulses in the order of fit_pulses (ascending onset SOC)
[~, o0] = sort([short.soc]);
info.r0 = struct("soc", f0.soc_bp, "r0_ohm", f0.r0_ohm, "cycle", seg.short.cycle(o0)', "i_pulse_a", [short(o0).i_pulse], ...
    "duration_s", [short(o0).duration_s], "dt_step_s", seg.short.dt_step_s(o0)', "v_before", [short(o0).v_before], ...
    "v_step", [short(o0).v_step], "n", numel(short), "n_used", numel(short), "soc_range", [min(f0.soc_bp), max(f0.soc_bp)]);

% 1C pulses in the order of fit_pulses (ascending relaxation SOC; the same order as the onset SOC)
[~, o2] = sort([long.soc] + [long.i_pulse] .* [long.duration_s] / 3600 / cap);
info.rc = struct("soc_onset", [long(o2).soc], "soc_relax", f2.soc_rc_bp, "used", u, "cycle", seg.long.cycle(o2)', ...
    "r_ohm", tw.r_ohm, "tau_s", tw.tau_s, "amp_v", tw.amp_v, "sat_factor", tw.sat_factor, "rmse_relax_mv", tw.rmse_relax_mv, ...
    "window_s", tw.window_s, "v_inf", tw.v_inf, "duration_s", f2.duration_s, "i_pulse_a", [long(o2).i_pulse], ...
    "relax_n", seg.long.relax_n(o2)', "n", numel(long), "n_used", nnz(u), "n_excluded_short", nnz(~f2.rc_used), ...
    "n_excluded_no_fit", nnz(f2.rc_used & ~finite2), "nominal_duration_s", f2.nominal_duration_s, ...
    "soc_range", [min(s_rc), max(s_rc)], ...
    "one_pair", struct("r1_ohm", f2.r1_ohm, "tau1_s", f2.tau1_s, "rmse_relax_mv", f2.rmse_relax_mv));
assert(max(abs(info.rc.soc_relax - (info.rc.soc_onset + info.rc.i_pulse_a .* info.rc.duration_s / 3600 / cap))) < 1e-9, ...
    "bms_engine:ident:order", "identify_piombo_cell: the 1C pulses are not in the order of fit_pulses");
assert(max(abs(info.r0.soc - [short(o0).soc])) < 1e-12, "bms_engine:ident:order", "identify_piombo_cell: the 10 s pulses are not in the order of fit_pulses");

info.tables = struct("r0_n_grid_below", nnz(grid < min(f0.soc_bp)), "r0_n_grid_above", nnz(grid > max(f0.soc_bp)), ...
    "rc_n_grid_below", nnz(grid < min(s_rc)), "rc_n_grid_above", nnz(grid > max(s_rc)), "n_r_floored", nnz(floored), ...
    "r_floor_ohm", R_NEGLIGIBLE_OHM);
info.segmentation = rmfield(seg, "fit_mask");
info.holdout = holdout;
info.fit_mask = seg.fit_mask;
info.inputs = struct("role", {}, "member", {}, "sha256", {});
recs = {ocv, hppc};
roles = ["C/20 pseudo-OCV discharge (capacity, OCV)", "HPPC / multi-sine record (R0 from the 10 s discharge pulses, RC pairs from the 1C pulses and their rests)"];
for k = 1:2
    r = recs{k};
    if isfield(r, "member") && isfield(r, "sha256")
        info.inputs(end + 1) = struct("role", roles(k), "member", string(r.member), "sha256", string(r.sha256));
    end
end
info.choices = [ ...
    sprintf("Tables outside the identified SOC range are held flat (R0 identified over SOC %.4f..%.4f: %d grid points below, %d above; RC pairs over SOC %.4f..%.4f: %d below, %d above).", ...
        min(f0.soc_bp), max(f0.soc_bp), info.tables.r0_n_grid_below, info.tables.r0_n_grid_above, min(s_rc), max(s_rc), info.tables.rc_n_grid_below, info.tables.rc_n_grid_above); ...
    sprintf("Segmentation by current and rest: rest = |i| < %.2f A for at least %g s; constant current = every sample within %g %% of the segment median; a constant-current discharge of at least %g s is a 1C pulse, a shorter one a 10 s pulse (%d + %d found, %d charge pulses, %d variable-current segments; step-index cross-check %s).", ...
        seg.rest_current_a, seg.min_rest_s, 100 * seg.constant_tolerance, seg.long_pulse_min_s, seg.n_long, seg.n_short, seg.n_charge, seg.n_variable, check_text(seg.step_check)); ...
    sprintf("SOC of a pulse = 1 + Ah moved from the first sample of the pulse record to the last rest sample before the pulse / capacity (trapezoid integration of the current, hold-out windows included)."); ...
    sprintf("A 10 s pulse gives R0 only when its first sample under current comes at most %g s after the last rest sample (found %.3f..%.3f s).", ...
        opts.MaxStepDelayS, min(seg.short.dt_step_s), max(seg.short.dt_step_s)); ...
    sprintf("1C pulses left out of the RC tables: %d shorter than %g %% of the nominal %.1f s, %d without a finite two-pair result.", ...
        info.rc.n_excluded_short, 100 * f2.min_duration_fraction, f2.nominal_duration_s, info.rc.n_excluded_no_fit); ...
    sprintf("RC resistances of exactly 0 written as %g Ohm (the plant value of an RC pair without effect): %d table values.", R_NEGLIGIBLE_OHM, nnz(floored))];
info.choices = string(info.choices);
info.fit_r0 = f0;
info.fit_rc = f2;
end


function y = table_on_grid(soc, val, grid)
%TABLE_ON_GRID Table on the SOC grid from per-pulse values: linear between the identified
%   points, held flat below the lowest and above the highest one.
[x, o] = sort(soc(:)');
v = val(:)';
v = v(o);
[x, iu] = unique(x);
v = v(iu);
assert(numel(x) >= 2, "bms_engine:ident:tables", "table_on_grid: at least two SOC points are needed");
y = interp1(x, v, min(max(grid, x(1)), x(end)), "linear");
end


function r = temp_range(rec)
r = [NaN NaN];
if isfield(rec, "temp_c") && ~isempty(rec.temp_c)
    r = [min(rec.temp_c), max(rec.temp_c)];
end
end


function s = check_text(chk)
if ~chk.available
    s = "not available";
elseif chk.ok
    s = "passed";
else
    s = "FAILED: " + strjoin(chk.issues, "; ");
end
end
