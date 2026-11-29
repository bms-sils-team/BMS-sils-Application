function out = run_piombo_cells(cells, opts)
%RUN_PIOMBO_CELLS Per-cell models of LG M50T cells of Piombo et al. (2024) with their checks.
%   out = bms_engine.ident.run_piombo_cells()
%   out = bms_engine.ident.run_piombo_cells(["P7", "P17"], OutDir = "C:/tmp/cells")
%
%   For every cell: identify_piombo_cell (the stage S5 rules on the cell's two single-cell
%   records: C/20 discharge, 10 s discharge pulses, 1C pulses with their rests), then two
%   checks on the cell's own pulse record, and one plant file per cell. Only single-cell
%   records are read (bms_engine.data.piombo2024, Mendeley Data zh58byr53c, CC BY 4.0); no
%   module-level record is opened and nothing is tuned to an error number.
%
%   cells          cell names (default the seven cells "P7" "P17" "P19" "P13" "P4" "P10" "P16";
%                  "Y1" is the aged cell of bms_engine.data.piombo2024)
%   opts.OutDir    output folder (default <repo>/runs/module_1s4p/cells for the default rules,
%                  <repo>/runs/module_1s4p/cells_<RcRule>_<OcvRule> for another combination;
%                  runs/ is not in git)
%   opts.DataRoot  folder that holds mendeley_zh58byr53c/ (default bms_engine.data.data_root())
%   opts.Records   struct with one field per cell name holding ocv and hppc record structs:
%                  such a cell is identified from these records and not read from disk (the
%                  synthetic self-test); its file names no data set as its source
%   opts.RcRule    "s5" (default) | "tau_pulse" | "sat_cap" | "one_pair", and
%   opts.OcvRule   "pseudo" (default) | "rest": the candidate identification rules of
%                  identify_piombo_cell (2026-11-30). With the defaults every cell file is,
%                  byte for byte, the file of the rules as they were; another combination is
%                  named in the notes and in identified_from of its cell files and in
%                  summary.json (rc_rule, ocv_rule).
%
%   Check (a), replay: the whole pulse record is simulated with ecm_simulate from SOC 1 at its
%   first sample; validate_ecm gives the RMSE and the largest |error| inside SOC 0.1..0.9 (the
%   model SOC). THIS REPLAY CONTAINS FITTING DATA (the rests after the 1C pulses and the steps
%   of the 10 s discharge pulses come from this record), so it shows how well the model
%   reproduces its own record, not how well it predicts. The numbers outside the window and
%   over all samples are reported next to it. The pulse record ends near SOC 0.1 and its first
%   1C pulse ends near SOC 0.9, so which samples of the first and of the last cycle fall inside
%   the window depends on the capacity of the cell (see soc_start of the hold-out windows).
%   Check (b), hold-out windows inside that replay: the samples of the multi-sine steps and of
%   the 10 s charge pulses. No voltage sample of these windows enters a fit (asserted by
%   piombo2024_pulses); the model state at the start of a window comes from the replay of
%   everything before it. Reported: RMSE, largest |error|, mean error and the largest |current|
%   over these samples, for all windows together, per kind and per window.
%   Data note for check (b): inside the multi-sine steps the published records show a slope
%   dv/di below the first-sample resistance of the 10 s pulses by a factor that is constant
%   per cell (1.20 to 1.63, see bms_engine.data.piombo2024). R0 comes from the pulses (rule 3),
%   so the errors of the multi-sine windows carry about (1 - 1 / factor) * R0 * current, which
%   differs from cell to cell. Nothing in the identification is changed because of it.
%   Check (c), under a constant discharge current: the samples of the nine 1C pulses inside that
%   replay (first to last sample under current), all together inside the SOC window and per
%   pulse. This is the kind of load of a constant-current discharge. No voltage sample under
%   the current of a 1C pulse enters the identified parameters, with one exception that does
%   not act: the onset sample (the first sample under current) is handed to fit_pulses as
%   v_step of the pulse and marked in info.fit_mask, but the R0 that fit_pulses computes from
%   it is not used (R0 comes from the 10 s pulses, rule 3 of identify_piombo_cell). The RC
%   values come from the rest after the same pulse, so these samples are neither fitting data
%   nor a hold-out. (The definition text written into summary.json says "no voltage sample of
%   them enters a fit"; it is left as it was so that the files keep their bytes.)
%   The acceptance criteria of the identification study (20 mV / 50 mV) are NOT applied here:
%   the criteria of this comparison are not part of this function.
%
%   Files in OutDir (no creation time and no machine-dependent path in any of them, so the
%   same code and data give the same bytes):
%     <cell>.json   plant file in the format of engine/plant/m50t_s5.json without validity
%                   (stage, source, capacity_ah, soc_bp, temp_bp_k, ocv_v N x 3, r0_ohm N x 3,
%                   n_rc, r_rc_ohm, tau_rc_s, v_range_v, has_rc, notes, r1_ohm, tau1_s,
%                   identified_from); read by bms_engine.m50t_cell_params(File = ...) and by
%                   bms_core.pyengine.cells.load_cell(cell_file = ...). The three temperature
%                   columns are copies: the temperature axis is not identified.
%     summary.json  per cell: capacity, every R0 point and every RC point with its SOC, the
%                   numbers of checks (a), (b) and (c), the temperature range of the records, the
%                   segmentation counts and the general rules that acted
%
%   out: cells (struct array: cell, p, info, replay, holdout, under_load, file, file_sha256), summary (the
%   content of summary.json), out_dir, elapsed_s.

arguments
    cells (1, :) string = ["P7", "P17", "P19", "P13", "P4", "P10", "P16"]
    opts.OutDir (1, 1) string = ""
    opts.DataRoot (1, 1) string = ""
    opts.Records struct = struct()
    opts.RcRule (1, 1) string {mustBeMember(opts.RcRule, ["s5", "tau_pulse", "sat_cap", "one_pair"])} = "s5"
    opts.OcvRule (1, 1) string {mustBeMember(opts.OcvRule, ["pseudo", "rest"])} = "pseudo"
end

t_start = tic;
default_rules = opts.RcRule == "s5" && opts.OcvRule == "pseudo";
out_dir = opts.OutDir;
if strlength(out_dir) == 0
    out_dir = fullfile(bms_engine.repo_root(), "runs", "module_1s4p", "cells");
    if ~default_rules
        out_dir = out_dir + "_" + opts.RcRule + "_" + opts.OcvRule;
    end
end
if ~isfolder(out_dir)
    mkdir(out_dir);
end
article = "article: Data in Brief 53 (2024) 110227";
% how the identification is named in the source text of a cell file (the default as it was)
if default_rules
    by_rules = "the stage S5 rules";
    what = "C/20 pseudo-OCV discharge (capacity, OCV), 10 s discharge pulses (R0), 1C / 6 min pulses with 60 min rests (two RC pairs)";
else
    by_rules = "the stage S5 rules with the candidate RC rule """ + opts.RcRule + """ and OCV rule """ + opts.OcvRule + """";
    what = "C/20 discharge (capacity, OCV curve), 10 s discharge pulses (R0), 1C / 6 min pulses with 60 min rests (RC pairs" + ...
        rest_part(opts.OcvRule) + ")";
end
res = struct("cell", {}, "p", {}, "info", {}, "replay", {}, "holdout", {}, "under_load", {}, "file", {}, "file_sha256", {});
rows = cell(1, numel(cells));
grid = [];
any_aged = false;                                    % true: the aged cell Y1 is among the cells (named in summary.json)
for k = 1:numel(cells)
    t_cell = tic;
    from_disk = ~isfield(opts.Records, cells(k));
    if from_disk
        ocv = bms_engine.data.piombo2024("ocv", cells(k), DataRoot = opts.DataRoot);
        hppc = bms_engine.data.piombo2024("hppc", cells(k), DataRoot = opts.DataRoot);
        c = ocv.cell;
        cell_words = "NMC cell " + c + " (LG INR21700-M50T)";
        if isfield(ocv, "aged") && ocv.aged
            cell_words = "aged cell " + c + " (LG INR21700-M50T, folder Aged_cells)";
            any_aged = true;
        end
        source = "Per-cell identification by " + by_rules + " (bms_engine.ident.identify_piombo_cell), cell " + c + ...
            ": " + what + ". Data: " + ...
            bms_engine.data.citation("zh58byr53c", "single-cell pseudo-OCV and HPPC / multi-sine records of the " + cell_words + ...
            ", 23 degC chamber; " + article);
    else
        c = cells(k);
        ocv = opts.Records.(c).ocv;
        hppc = opts.Records.(c).hppc;
        source = "Per-cell identification by " + by_rules + " (bms_engine.ident.identify_piombo_cell), cell " + c + ...
            ": records passed in by the caller, not read from a data set.";
    end
    [p, info] = bms_engine.ident.identify_piombo_cell(c, OcvRecord = ocv, HppcRecord = hppc, RcRule = opts.RcRule, OcvRule = opts.OcvRule);
    grid = info.soc_breakpoints;

    % ---- check (a): replay of the whole pulse record from SOC 1 (contains fitting data)
    m = bms_engine.ident.validate_ecm(p, struct("t", hppc.t, "i", hppc.i, "v", hppc.v, "soc0", 1));
    err = m.err_mv;
    reg = m.regions;
    replay = struct("contains_fitting_data", true, "soc0", 1, "soc_window", m.soc_window, ...
        "rmse_mv", m.rmse_mv, "max_abs_mv", m.max_abs_mv, "n_window", m.n_window, ...
        "max_abs_outside_window_mv", m.max_error_ends_mv, "n_samples", m.n_samples, ...
        "rmse_all_mv", sqrt(mean(err.^2)), "max_abs_all_mv", max(abs(err)), "mean_all_mv", mean(err), ...
        "soc_end", m.soc(end), "soc_min", min(m.soc), ...
        "regions", struct("region", {reg.region}, "soc_lo", {reg.soc_lo}, "soc_hi", {reg.soc_hi}, "n_samples", {reg.n_samples}, ...
            "duration_s", {reg.duration_s}, "rmse_mv", {reg.rmse_mv}, "max_abs_mv", {reg.max_abs_mv}, "soc_at_max", {reg.soc_at_max}, ...
            "t_at_max_s", {reg.t_at_max_s}));

    % ---- check (b): the hold-out windows inside that replay
    ho = info.holdout;
    assert(~any(ho.mask & info.fit_mask), "bms_engine:ident:holdoutLeak", "run_piombo_cells: %s: hold-out samples overlap fitting samples", c);
    w = ho.windows;
    per = cell(1, numel(w));
    for q = 1:numel(w)
        r = (w(q).first:w(q).last)';
        head = struct("kind", w(q).kind, "cycle", w(q).cycle, "soc_start", m.soc(w(q).first), "t_start_s", w(q).t_start_s, ...
            "duration_s", w(q).t_end_s - w(q).t_start_s, "temp_range_c", temp_range(hppc, r));
        per{q} = merge(head, window_metrics(err(r), hppc.i(r)));
    end
    holdout = struct("fitting_data", false, ...
        "definition", "samples of the multi-sine steps and of the 10 s charge pulses, first to last sample under current; no voltage sample of them enters a fit", ...
        "all", window_metrics(err(ho.mask), hppc.i(ho.mask)), ...
        "multisine", window_metrics(err(ho.multisine), hppc.i(ho.multisine)), ...
        "charge_pulse", window_metrics(err(ho.charge_pulse), hppc.i(ho.charge_pulse)), ...
        "n_windows", numel(w), "temp_range_c", temp_range(hppc, ho.mask));
    holdout.windows = per;

    % ---- check (c): the samples under the constant current of the 1C pulses inside that replay
    lg = info.segmentation.long;
    loaded = false(numel(hppc.t), 1);
    perl = cell(1, numel(lg.onset_idx));
    for q = 1:numel(lg.onset_idx)
        r = (lg.onset_idx(q):lg.end_idx(q) - 1)';    % end_idx is the first rest sample after the pulse
        loaded(r) = true;
        head = struct("cycle", lg.cycle(q), "soc_start", m.soc(r(1)), "soc_end", m.soc(r(end)), "duration_s", lg.duration_s(q));
        perl{q} = merge(head, window_metrics(err(r), hppc.i(r)));
    end
    assert(~any(loaded & ho.mask), "bms_engine:ident:holdoutLeak", "run_piombo_cells: %s: samples of a 1C pulse lie in a hold-out window", c);
    assert(all(abs(hppc.i(loaded)) >= info.segmentation.rest_current_a), "bms_engine:ident:underLoad", "run_piombo_cells: %s: a sample counted as under the current of a 1C pulse is at rest", c);
    inwin = m.soc >= m.soc_window(1) & m.soc <= m.soc_window(2);
    under_load = struct("definition", "samples of the 1C discharge pulses, first to last sample under current; no voltage sample of them enters a fit, but the RC values come from the rest after the same pulse", ...
        "soc_window", m.soc_window, "in_window", window_metrics(err(loaded & inwin), hppc.i(loaded & inwin)), ...
        "all", window_metrics(err(loaded), hppc.i(loaded)), "n_pulses", numel(perl));
    under_load.pulses = perl;

    % ---- plant file of the cell
    file = fullfile(out_dir, c + ".json");
    write_cell_file(file, p, info, source, from_disk, default_rules);
    sha = bms_engine.sha256_files(file);

    res(end + 1) = struct("cell", c, "p", p, "info", info, "replay", replay, "holdout", holdout, "under_load", under_load, ...
        "file", string(strrep(char(file), "\", "/")), "file_sha256", sha); %#ok<AGROW>
    rows{k} = summary_row(c, p, info, replay, holdout, under_load, sha, from_disk);
    u = info.rc.used;
    tau_text = sprintf("tau1 %.1f..%.1f s", min(info.rc.tau_s(1, u)), max(info.rc.tau_s(1, u)));
    if p.n_rc >= 2
        tau_text = tau_text + sprintf(", tau2 %.0f..%.0f s", min(info.rc.tau_s(2, u)), max(info.rc.tau_s(2, u)));
    end
    fprintf("[run_piombo_cells] %-4s %.4f Ah, R0 %.2f..%.2f mOhm, %s; (a) SOC 0.1..0.9 RMSE %.2f mV max %.2f mV (all samples %.2f / %.2f); (b) hold-out RMSE %.2f mV max %.2f mV at up to %.2f A; (c) 1C pulses RMSE %.2f mV max %.2f mV; %.1f s\n", ...
        c, p.capacity_ah, 1e3 * min(info.r0.r0_ohm), 1e3 * max(info.r0.r0_ohm), tau_text, ...
        replay.rmse_mv, replay.max_abs_mv, replay.rmse_all_mv, replay.max_abs_all_mv, ...
        holdout.all.rmse_mv, holdout.all.max_abs_mv, holdout.all.max_abs_current_a, under_load.in_window.rmse_mv, under_load.in_window.max_abs_mv, toc(t_cell));
end

% the cells and the folders that summary.json names (the text as it was unless the aged cell is among them)
cells_words = "the NMC cells (LG INR21700-M50T)";
folders = "1_Single_cell_characterisation/NMC_cells";
if any_aged
    cells_words = "the NMC cells and of the aged cell Y1 (LG INR21700-M50T)";
    folders = "1_Single_cell_characterisation/NMC_cells and, for the aged cell Y1, 1_Single_cell_characterisation/Aged_cells";
end
summary = struct("generator", "bms_engine.ident.run_piombo_cells", "method", "bms_engine.ident.identify_piombo_cell", ...
    "rc_rule", opts.RcRule, "ocv_rule", opts.OcvRule, ...
    "rules", "RC rule: s5 = two exponentials over the rest up to 3600 s, tau2 > 3 tau1, full saturation correction; tau_pulse = the same with tau2 <= the duration of the pulse before the rest; sat_cap = s5 with the saturation factor of each pair capped at 1.582; one_pair = one exponential over the first 600 s (stage S3). OCV rule: pseudo = the C/20 curve plus mean(R0 + sum of the RC resistances) times the current; rest = the C/20 curve shifted by D(SOC) onto the rested voltages at the end of the rests (and at full charge). The defaults (s5, pseudo) are the rules of 2026-11-29.", ...
    "data", bms_engine.data.citation("zh58byr53c", "single-cell pseudo-OCV and HPPC / multi-sine records of " + cells_words + ", 23 degC chamber; " + article), ...
    "data_doi", "10.17632/zh58byr53c.2", ...
    "scope", "Single-cell records only (" + folders + "), or records passed in by the caller. No module-level record was read. Nothing was tuned to an error number.", ...
    "conventions", "current +charge / -discharge [A]; SOC 1 at the rested state after the CC-CV charge to 4.2 V, SOC 0 at the 2.5 V cut-off of the C/20 discharge; errors are model minus measurement [mV]", ...
    "check_a", "replay of the whole pulse record from SOC 1 with ecm_simulate; rmse_mv / max_abs_mv inside the model SOC window 0.1..0.9 (validate_ecm). CONTAINS FITTING DATA.", ...
    "check_b", "hold-out windows inside that replay: the multi-sine steps and the 10 s charge pulses; no voltage sample of them enters a fit.", ...
    "check_c", "the samples under the constant current of the 1C discharge pulses inside that replay; the RC values come from the rest after the same pulse.", ...
    "soc_breakpoints", grid);
summary.cells = rows;
write_json(fullfile(out_dir, "summary.json"), summary);

out = struct("summary", summary, "out_dir", out_dir, "elapsed_s", toc(t_start));
out.cells = res;
fprintf("[run_piombo_cells] %d cells in %.1f s -> %s\n", numel(cells), out.elapsed_s, out_dir);
end


function s = window_metrics(err_mv, cur)
% RMSE, largest |error| and mean of the errors [mV] of a set of samples, with their largest |current|
s = struct("n_samples", numel(err_mv), "rmse_mv", NaN, "max_abs_mv", NaN, "mean_mv", NaN, "max_abs_current_a", NaN, ...
    "current_min_a", NaN, "current_max_a", NaN);
if ~isempty(err_mv)
    s.rmse_mv = sqrt(mean(err_mv.^2));
    s.max_abs_mv = max(abs(err_mv));
    s.mean_mv = mean(err_mv);
    s.max_abs_current_a = max(abs(cur));
    s.current_min_a = min(cur);
    s.current_max_a = max(cur);
end
end


function a = merge(a, b)
for f = string(fieldnames(b))'
    a.(f) = b.(f);
end
end


function r = temp_range(rec, k)
r = [NaN NaN];
if isfield(rec, "temp_c") && ~isempty(rec.temp_c)
    x = rec.temp_c(k);
    if ~isempty(x)
        r = [min(x), max(x)];
    end
end
end


function row = summary_row(c, p, info, replay, holdout, under_load, sha, from_disk)
% one cell of summary.json: capacity, every R0 and RC point, the checks, the temperatures
u = info.rc.used;
row = struct();
row.cell = c;
row.from_data_set = from_disk;
row.cell_file = c + ".json";
row.cell_file_sha256 = sha;
row.capacity_ah = p.capacity_ah;
row.ocv = struct("r_dc_ohm", info.r_dc_ohm, "correction_mv", info.ocv.correction_mv, "record_v_first", info.ocv.v_first, ...
    "record_v_last", info.ocv.v_last, "record_i_mean_a", info.ocv.i_mean_a, "ocv_soc0_v", p.ocv_v(1), "ocv_soc1_v", p.ocv_v(end), ...
    "monotone", info.ocv.ocv_monotone);
row.ocv.rule = info.ocv.rule;
an = info.ocv.anchors;                               % the rested voltages of the OCV rule "rest" (empty for "pseudo")
row.ocv.anchors = struct("soc", an.soc, "v_rest", an.v_rest, "curve_v", an.curve_v, "d_mv", 1e3 * an.d_v, "kind", {cellstr(an.kind)});
row.r0_points = struct("basis", "10 s discharge pulses: (v_step - v_before) / i_pulse at the onset SOC, sorted by SOC", ...
    "soc", info.r0.soc, "r0_ohm", info.r0.r0_ohm, "cycle", info.r0.cycle, "i_pulse_a", info.r0.i_pulse_a, "dt_step_s", info.r0.dt_step_s);
if info.rc.n_rc >= 2
    basis = "1C pulses: two exponentials over the rest (fit_pulses two_rc) at the relaxation SOC, sorted by SOC";
    if info.rc.rule ~= "s5"
        basis = "1C pulses, RC rule """ + info.rc.rule + """: " + info.rc.text + "; at the relaxation SOC, sorted by SOC";
    end
    row.rc_points = struct("basis", basis, ...
        "soc_onset", info.rc.soc_onset, "soc_relax", info.rc.soc_relax, "used", u, "cycle", info.rc.cycle, ...
        "r1_ohm", info.rc.r_ohm(1, :), "tau1_s", info.rc.tau_s(1, :), "r2_ohm", info.rc.r_ohm(2, :), "tau2_s", info.rc.tau_s(2, :), ...
        "sat_factor1", info.rc.sat_factor(1, :), "sat_factor2", info.rc.sat_factor(2, :), "relax_rmse_mv", info.rc.rmse_relax_mv, ...
        "window_s", info.rc.window_s, "duration_s", info.rc.duration_s, "i_pulse_a", info.rc.i_pulse_a);
    row.ranges = struct("r0_mohm", 1e3 * [min(info.r0.r0_ohm), max(info.r0.r0_ohm)], ...
        "r1_mohm", 1e3 * [min(info.rc.r_ohm(1, u)), max(info.rc.r_ohm(1, u))], "r2_mohm", 1e3 * [min(info.rc.r_ohm(2, u)), max(info.rc.r_ohm(2, u))], ...
        "tau1_s", [min(info.rc.tau_s(1, u)), max(info.rc.tau_s(1, u))], "tau2_s", [min(info.rc.tau_s(2, u)), max(info.rc.tau_s(2, u))], ...
        "relax_rmse_mv", [min(info.rc.rmse_relax_mv(u)), max(info.rc.rmse_relax_mv(u))]);
else
    % one RC pair (RC rule "one_pair"): no second pair
    row.rc_points = struct("basis", "1C pulses, RC rule """ + info.rc.rule + """: " + info.rc.text + "; at the relaxation SOC, sorted by SOC", ...
        "soc_onset", info.rc.soc_onset, "soc_relax", info.rc.soc_relax, "used", u, "cycle", info.rc.cycle, ...
        "r1_ohm", info.rc.r_ohm(1, :), "tau1_s", info.rc.tau_s(1, :), ...
        "sat_factor1", info.rc.sat_factor(1, :), "relax_rmse_mv", info.rc.rmse_relax_mv, ...
        "window_s", info.rc.window_s, "duration_s", info.rc.duration_s, "i_pulse_a", info.rc.i_pulse_a);
    row.ranges = struct("r0_mohm", 1e3 * [min(info.r0.r0_ohm), max(info.r0.r0_ohm)], ...
        "r1_mohm", 1e3 * [min(info.rc.r_ohm(1, u)), max(info.rc.r_ohm(1, u))], ...
        "tau1_s", [min(info.rc.tau_s(1, u)), max(info.rc.tau_s(1, u))], ...
        "relax_rmse_mv", [min(info.rc.rmse_relax_mv(u)), max(info.rc.rmse_relax_mv(u))]);
end
row.rc_points.v_rest_end = info.rc.v_rest_end;
row.rc_rule = info.rc_rule;
row.ocv_rule = info.ocv_rule;
row.n_rc = p.n_rc;
row.check_a_replay = replay;
row.check_b_holdout = holdout;
row.check_c_under_load = under_load;
row.temperature_c = struct("ocv_record", info.ocv.temp_range_c, "hppc_record", info.hppc.temp_range_c, "hppc_holdout_windows", holdout.temp_range_c);
sg = info.segmentation;
row.segmentation = struct("n_long_pulses", sg.n_long, "n_short_discharge_pulses", sg.n_short, "n_charge_pulses", sg.n_charge, ...
    "n_variable_segments", sg.n_variable, "long_duration_s", [min(sg.long.duration_s), max(sg.long.duration_s)], ...
    "short_duration_s", [min(sg.short.duration_s), max(sg.short.duration_s)], "hppc_soc_end", info.hppc.soc_end, "hppc_ah_net", info.hppc.ah_net, ...
    "hppc_v_first", info.hppc.v_first, "step_check_available", sg.step_check.available, "step_check_ok", sg.step_check.ok);
row.segmentation.step_check_issues = cellstr(sg.step_check.issues);
row.tables = info.tables;
row.rules_applied = cellstr(info.choices);
row.inputs = num2cell(info.inputs);
end


function write_cell_file(file, p, info, source, from_disk, default_rules)
% Plant file of one cell in the format of identification_study's write_params (contract v2
% without validity): N x M tables with the identified column replicated on a 0 / 25 / 45 degC
% axis (Simscape Battery needs strictly increasing temperature breakpoints; the temperature
% axis is NOT identified), RC tables as nested arrays, r1_ohm / tau1_s kept for the first pair.
% No creation time and no machine-dependent path. With the default rules the file is, byte
% for byte, the one of 2026-11-29; another combination is named in notes and identified_from.
temp_bp_k = [273.15 298.15 318.15];
n_t = numel(temp_bp_k);
if from_disk
    t_note = "single-cell records in a 23 degC chamber only";
else
    t_note = "records at one temperature only";
end
head = "OCV(SOC) + R0(SOC) + 2 RC pairs (R1, tau1, R2, tau2)(SOC), tau2 > 3 tau1. SOC breakpoints refined below 0.2. ";
rules = "stage S5 rules on single-cell records: fit_ocv on the C/20 discharge with R0Correction = mean(R0 + R1 + R2) over the SOC grid; R0 from the step of the 10 s discharge pulses (fit_pulses, FitRC = false); two RC pairs from the rests after the 1C pulses (fit_pulses defaults); tables linear inside the identified SOC range and held flat outside";
if ~default_rules
    an = info.ocv.anchors;
    if info.ocv_rule == "rest"
        ocv_words = sprintf("the C/20 curve shifted by D(SOC) onto %d rested voltages (mean of the last 60 s of the rest after every 1C pulse that enters the RC fit, at its relaxation SOC, and of the rest at full charge at SOC 1 when the record starts with one), D linear in SOC between the anchors and held beyond them, D at the anchors %+.1f..%+.1f mV", ...
            numel(an.soc), 1e3 * min(an.d_v), 1e3 * max(an.d_v));
        if ~info.ocv.ocv_monotone
            ocv_words = ocv_words + "; THE TABLE IS NOT MONOTONE (written as it came out)";
        end
    else
        ocv_words = sprintf("the C/20 curve plus mean over the SOC grid of (R0 + sum of the RC resistances) = %.2f mOhm times the current", 1e3 * info.r_dc_ohm);
    end
    pairs = "2 RC pairs (R1, tau1, R2, tau2)(SOC), tau2 > 3 tau1";
    if p.n_rc == 1
        pairs = "1 RC pair (R1, tau1)(SOC)";
    end
    head = "CANDIDATE identification rules, not the rules of 2026-11-29. RC rule """ + info.rc_rule + """: " + info.rc.text + ". OCV rule """ + info.ocv_rule + """: " + ocv_words + ". " + ...
        "OCV(SOC) + R0(SOC) + " + pairs + ". SOC breakpoints refined below 0.2. ";
    rules = "stage S5 rules on single-cell records with the candidate RC rule """ + info.rc_rule + """ (" + info.rc.text + ") and OCV rule """ + info.ocv_rule + """ (" + ocv_words + "); capacity = the charge of the C/20 discharge; R0 from the step of the 10 s discharge pulses (fit_pulses, FitRC = false); tables linear inside the identified SOC range and held flat outside";
end
notes = head + ...
    sprintf("R0 identified over SOC %.3f..%.3f (onset SOC of the 10 s discharge pulses), the RC pairs over SOC %.3f..%.3f (relaxation SOC of the 1C pulses); ", ...
        info.r0.soc_range, info.rc.soc_range) + ...
    "linear between the identified points and held flat outside them. Temperature axis NOT identified: " + t_note + ...
    ", the identified column is replicated at 0 C, 25 C and 45 C so that the breakpoints are strictly increasing. No hysteresis model. " + ...
    "No validity map: this file was not validated against hold-out records of other tests. v_range_v upper bound Inf is stored as null (m50t_cell_params restores Inf).";
c = struct("stage", string(p.stage), "source", string(source), ...
    "capacity_ah", p.capacity_ah, "soc_bp", p.soc_bp(:)', "temp_bp_k", temp_bp_k, ...
    "ocv_v", repmat(p.ocv_v(:), 1, n_t), "r0_ohm", repmat(p.r0_ohm(:), 1, n_t), "n_rc", p.n_rc, ...
    "r_rc_ohm", {{}}, "tau_rc_s", {{}}, "v_range_v", [0 inf], "has_rc", p.n_rc >= 1, "notes", notes);
c.r_rc_ohm = num2cell(p.r_rc_ohm, 2);
c.tau_rc_s = num2cell(p.tau_rc_s, 2);
c.r1_ohm = p.r_rc_ohm(1, :);
c.tau1_s = p.tau_rc_s(1, :);
idf = struct("generator", "bms_engine.ident.run_piombo_cells", "method", "bms_engine.ident.identify_piombo_cell", "cell", info.cell, ...
    "rules", rules, ...
    "soc_breakpoints", info.soc_breakpoints, "r_dc_ohm", info.r_dc_ohm);
if from_disk
    idf.dataset_doi = "10.17632/zh58byr53c.2";
end
idf.inputs = num2cell(info.inputs);
idf.rules_applied = cellstr(info.choices);
idf.note = "Deterministic: this file holds no creation time and no machine-dependent path; inputs are named by their path inside the data set folder and their SHA-256.";
if ~default_rules
    idf.rc_rule = info.rc_rule;
    idf.ocv_rule = info.ocv_rule;
    an = info.ocv.anchors;
    idf.ocv_anchors = struct("soc", an.soc, "v_rest", an.v_rest, "d_mv", 1e3 * an.d_v);
end
c.identified_from = idf;
write_json(file, c);
end


function s = rest_part(ocv_rule)
s = "";
if ocv_rule == "rest"
    s = " and the rested voltages of the OCV table";
end
end


function write_json(file, s)
fid = fopen(file, "w", "n", "UTF-8");
assert(fid > 0, "bms_engine:ident:cannotWrite", "cannot write %s", file);
fwrite(fid, jsonencode(s, "PrettyPrint", true), "char");
fclose(fid);
end
