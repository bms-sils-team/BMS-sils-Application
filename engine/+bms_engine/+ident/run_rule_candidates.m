function out = run_rule_candidates(opts)
%RUN_RULE_CANDIDATES Eight candidate identification rules on the platform's own cell data.
%   out = bms_engine.ident.run_rule_candidates()
%   out = bms_engine.ident.run_rule_candidates(OutDir = "C:/tmp/rule_candidates")
%
%   Four RC rules (bms_engine.ident.fit_rc_rule: "s5", "tau_pulse", "sat_cap", "one_pair") x
%   two OCV rules ("pseudo": fit_ocv with the constant correction mean(R0 + sum of the RC
%   resistances); "rest": bms_engine.ident.fit_ocv_rest, the low-rate curve shifted onto the
%   rested voltages). The candidates were fixed on 2026-11-30 before any of their results;
%   nothing in them is tuned. ("s5", "pseudo") is identification stage S5 and ("one_pair",
%   "pseudo") is stage S3: both must reproduce the tables of the committed plant files
%   (asserted), and the map of ("s5", "pseudo") the coverage of S5 in shipped_stage.json.
%
%   Parameters: from the SAME fitting records as stage S5 of the identification study (cell D,
%   RPT0: C/10 discharge, 25-pulse GITT with its rests), obtained from
%   run_m50t_study(DataOnly = true), with the SOC grid and every other rule of S5: capacity =
%   the charge of the C/10 discharge; R0 from the pulse steps, linear over the onset SOC with
%   linear extrapolation; the RC values over the relaxation SOC of the used pulses, linear
%   inside, held flat below the lowest and extrapolated linearly above the highest one (the
%   rc_interp of identification_study). Two rules cover what S5 never met (written down
%   before any result; summary.json counts how often each acted):
%     - a row whose extrapolation above the highest relaxation SOC gives a resistance or a
%       time constant that is not positive is held flat above that SOC instead
%     - a resistance below 1e-7 Ohm (the non-negative least squares can return 0) is written
%       as 1e-7 Ohm, the plant value of an RC pair without effect
%   Anchors of the OCV rule "rest": the mean of the last 60 s of the rest after every pulse
%   that enters the RC fit, at its relaxation SOC, and at SOC 1 the v_before of the first
%   pulse (the last rest sample before its onset). That is the only sample of the rest at
%   full charge that belongs to the fitting range of the study: the samples before it are
%   hold-out H4, so they are not averaged.
%
%   Scoring: every candidate on every hold-out of the study with validate_ecm exactly as the
%   study does it (SOC window 0.1..0.9, the hold-out's own soc0, the study's criteria and
%   capacity handling); per SOC bin of 0.1 the RMSE, the largest error and the mean error;
%   the strict per-bin validity map of every candidate (derive_validity_map, the settings and
%   the counted hold-outs of the study) with its coverage, and whether rule 3
%   (select_shipped_stage: largest coverage, ties to the lower stage number) would put the
%   candidate ahead of the study's stages if it were one more stage (numbered after S6).
%
%   Selection rule (fixed before any number; applied here, not changed): among the eight, the
%   lowest RMSE on H2 in SOC 0.1..0.9, counting only candidates that keep H1 within 20 mV RMSE
%   and 50 mV largest error. Candidates within 0.5 mV of the lowest H2 RMSE count as tied with
%   it: of those the one that changes fewer rules against ("s5", "pseudo") is taken, and of
%   those with the same number of changed rules the one with the lower H1 RMSE.
%   The validity maps are reported beside the selection and do not enter it.
%
%   opts.OutDir    output folder (default <repo>/runs/rule_candidates; runs/ is not in git)
%   opts.Study     struct with data (c10_dis, gitt, optional gitt_capacity_ah) and holdouts
%                  (among them the ids "H1" and "H2") as identification_study takes them.
%                  Default: run_m50t_study(DataOnly = true) is called here. Records passed in
%                  (the self-test with made-up data) are named as such in the files, and
%                  PlantDir must then hold the stage files of a study of the same records.
%   opts.PlantDir  folder of the plant files for the reference check: m50t_s5.json,
%                  m50t_s3.json and shipped_stage.json (default <repo>/engine/plant, the
%                  committed files; only read)
%
%   Files in OutDir (no creation time and no machine-dependent path in any of them):
%     summary.json             every number of the tables, the reference check, the maps, the
%                              selection with its reasoning
%     m50t_<rc>_<ocv>.json     one plant-format cell file per candidate (the format of
%                              engine/plant/m50t_s5.json without validity; read by
%                              bms_core.pyengine.cells.load_cell(cell_file = ...) and by
%                              bms_engine.m50t_cell_params(File = ...)). These are NOT shipped
%                              files and nothing is written to engine/plant.
%
%   out: candidates (struct array: name, rc_rule, ocv_rule, p, rc, ocv, metrics, map, ...),
%   table (rmse_mv, max_abs_mv: candidates x hold-outs), holdout_ids, counted, selection,
%   reference_check, summary, out_dir, elapsed_s.

arguments
    opts.OutDir (1, 1) string = fullfile(bms_engine.repo_root(), "runs", "rule_candidates")
    opts.Study struct = struct([])
    opts.PlantDir (1, 1) string = fullfile(bms_engine.repo_root(), "engine", "plant")
end

t_start = tic;
R_NEGLIGIBLE_OHM = 1e-7;                                   % bms_engine.m50t_cell_params: an RC pair without effect
grid = [0:0.025:0.2, 0.25:0.05:1];                         % the SOC grid of identification_study
crit = struct("rmse_mv", 20, "max_abs_mv", 50, "capacity_pct", 3);
rc_rules = ["s5", "tau_pulse", "sat_cap", "one_pair"];
ocv_rules = ["pseudo", "rest"];
out_dir = opts.OutDir;
if ~isfolder(out_dir)
    mkdir(out_dir);
end

% ---- the identification set and the hold-outs of the study (no study is run)
st = opts.Study;
from_study = isempty(st);                                  % false: records passed in (the self-test with made-up data)
if from_study
    st = bms_engine.ident.run_m50t_study(DataOnly = true);
end
data = st.data;
holdouts = st.holdouts(:)';
n_h = numel(holdouts);
ids = string({holdouts.id});
counted = ~logical([holdouts.aged]) & ~logical([holdouts.other_temperature]) & ~logical([holdouts.cell_type_uncertain]);
gcap = NaN;
if isfield(data, "gitt_capacity_ah") && ~isempty(data.gitt_capacity_ah)
    gcap = data.gitt_capacity_ah;
end

% ---- capacity (S1) and the uncorrected curve; the same for every candidate
[~, ~, cap] = bms_engine.ident.fit_ocv(data.c10_dis, SocBreakpoints = grid);
io = data.c10_dis.i(:);

% ---- the candidates
cands = struct("name", {}, "rc_rule", {}, "ocv_rule", {}, "n_changed_rules", {}, "p", {}, "rc", {}, "ocv", {}, "tables", {}, ...
    "metrics", {}, "map", {}, "rule3", {}, "file", {}, "file_sha256", {});
r0_ref = [];
for a = 1:numel(rc_rules)
    rc = bms_engine.ident.fit_rc_rule(data.gitt, rc_rules(a), CapacityAh = gcap);
    u = rc.used;
    assert(nnz(u) >= 2, "bms_engine:ident:pulses", "run_rule_candidates: RC rule %s has %d usable pulses", rc_rules(a), nnz(u));
    % R0 as stage S2: linear over the onset SOC, linear extrapolation (the same for every RC rule)
    r0 = interp1(rc.fit.soc_bp, rc.fit.r0_ohm, grid, "linear", "extrap");
    if isempty(r0_ref)
        r0_ref = r0;
    end
    assert(isequal(r0, r0_ref), "bms_engine:ident:tables", "run_rule_candidates: R0 must not depend on the RC rule");
    % RC tables as stage S5 (rc_interp of identification_study), with the two written-down rules
    s_rc = rc.soc_relax(u);
    r_rc = zeros(rc.n_rc, numel(grid));
    tau_rc = zeros(rc.n_rc, numel(grid));
    held = strings(1, 0);
    for j = 1:rc.n_rc
        [r_rc(j, :), held_r] = rc_interp_study(s_rc, rc.r_ohm(j, u), grid);
        [tau_rc(j, :), held_tau] = rc_interp_study(s_rc, rc.tau_s(j, u), grid);
        if held_r
            held(end + 1) = sprintf("R%d", j); %#ok<AGROW>
        end
        if held_tau
            held(end + 1) = sprintf("tau%d", j); %#ok<AGROW>
        end
    end
    floored = r_rc < R_NEGLIGIBLE_OHM;
    r_rc(floored) = R_NEGLIGIBLE_OHM;
    assert(all(r0 > 0) && all(isfinite(r_rc(:))) && all(tau_rc(:) > 0) && all(isfinite(tau_rc(:))), ...
        "bms_engine:ident:tables", "run_rule_candidates: RC rule %s: the tables are not finite and positive", rc_rules(a));
    tables = struct("rc_soc_range", rc.soc_range, "held_flat_above", {cellstr(held)}, "n_r_floored", nnz(floored), "r_floor_ohm", R_NEGLIGIBLE_OHM, ...
        "n_grid_below", nnz(grid < min(s_rc)), "n_grid_above", nnz(grid > max(s_rc)));

    for b = 1:numel(ocv_rules)
        if ocv_rules(b) == "pseudo"
            r_dc = mean(r0 + sum(r_rc, 1));
            [soc_bp, ocv_v, cap2] = bms_engine.ident.fit_ocv(data.c10_dis, R0Correction = r_dc, SocBreakpoints = grid);
            ocv = struct("rule", "pseudo", "text", "the C/10 discharge curve plus one constant: mean over the SOC grid of (R0 + sum of the RC resistances) times the current", ...
                "r_dc_ohm", r_dc, "correction_mv", -1e3 * r_dc * mean(io), "monotone", all(diff(ocv_v) > 0), ...
                "anchors", struct("soc", zeros(1, 0), "v_rest", zeros(1, 0), "curve_v", zeros(1, 0), "d_v", zeros(1, 0), "kind", strings(1, 0)));
        else
            a_soc = rc.soc_relax(u);
            a_v = rc.v_rest_end(u);
            a_kind = repmat("end of the rest after a pulse", 1, nnz(u));
            if abs(data.gitt(1).soc - 1) < 1e-9
                a_soc(end + 1) = 1; %#ok<AGROW>
                a_v(end + 1) = data.gitt(1).v_before; %#ok<AGROW>
                a_kind(end + 1) = "last rest sample before the first pulse (the rest at full charge)"; %#ok<AGROW>
            end
            assert(all(isfinite(a_v)), "bms_engine:ident:ocvAnchors", "run_rule_candidates: a rest that enters the RC fit has no rested voltage");
            [soc_bp, ocv_v, cap2, oi] = bms_engine.ident.fit_ocv_rest(data.c10_dis, a_soc, a_v, SocBreakpoints = grid);
            [~, ia] = ismember(oi.anchor_soc, a_soc);
            ocv = struct("rule", "rest", "text", "the C/10 discharge curve shifted by D(SOC) onto the rested voltages; D linear in SOC between the anchors, held beyond them", ...
                "r_dc_ohm", NaN, "correction_mv", NaN, "monotone", oi.monotone, ...
                "anchors", struct("soc", oi.anchor_soc, "v_rest", oi.anchor_v, "curve_v", oi.anchor_curve_v, "d_v", oi.anchor_d_v, "kind", a_kind(ia)));
        end
        assert(cap2 == cap, "bms_engine:ident:capacity", "run_rule_candidates: the capacity must not depend on the OCV rule");
        p = struct("stage", rc.stage, "capacity_ah", cap, "soc_bp", soc_bp, "ocv_v", ocv_v, "r0_ohm", r0, "has_rc", true, "n_rc", rc.n_rc);
        p.r_rc_ohm = r_rc;
        p.tau_rc_s = tau_rc;
        p.r1_ohm = r_rc(1, :);
        p.tau1_s = tau_rc(1, :);

        % ---- every hold-out of the study, scored as the study scores a stage
        metrics = cell(1, n_h);
        for j = 1:n_h
            metrics{j} = score(p, holdouts(j), crit);
        end
        cands(end + 1) = struct("name", rc_rules(a) + "_" + ocv_rules(b), "rc_rule", rc_rules(a), "ocv_rule", ocv_rules(b), ...
            "n_changed_rules", double(rc_rules(a) ~= "s5") + double(ocv_rules(b) ~= "pseudo"), "p", p, "rc", rc, "ocv", ocv, "tables", tables, ...
            "metrics", {metrics}, "map", [], "rule3", [], "file", "", "file_sha256", ""); %#ok<AGROW>
        fprintf("[run_rule_candidates] %-18s H1 %.2f / %.2f mV, H2 %.2f / %.2f mV (%.1f s so far)\n", cands(end).name, ...
            metrics{ids == "H1"}.rmse_mv, metrics{ids == "H1"}.max_abs_mv, metrics{ids == "H2"}.rmse_mv, metrics{ids == "H2"}.max_abs_mv, toc(t_start));
    end
end
n_c = numel(cands);
names = [cands.name];

% ---- reference check: ("s5", "pseudo") is stage S5 and ("one_pair", "pseudo") stage S3 of the committed plant
ref = struct("s5_pseudo_against", "m50t_s5.json", "one_pair_pseudo_against", "m50t_s3.json");
ref.s5_max_rel_dev = plant_deviation(cands(names == "s5_pseudo").p, fullfile(opts.PlantDir, "m50t_s5.json"));
ref.s3_max_rel_dev = plant_deviation(cands(names == "one_pair_pseudo").p, fullfile(opts.PlantDir, "m50t_s3.json"));
assert(ref.s5_max_rel_dev < 1e-12, "bms_engine:ident:reference", ...
    "run_rule_candidates: (s5, pseudo) differs from the committed m50t_s5.json by up to %.3g (relative): the fitting records or the rules are not the ones of the study", ref.s5_max_rel_dev);
assert(ref.s3_max_rel_dev < 1e-12, "bms_engine:ident:reference", ...
    "run_rule_candidates: (one_pair, pseudo) differs from the committed m50t_s3.json by up to %.3g (relative)", ref.s3_max_rel_dev);
ref.passed = true;

% ---- tables: candidates x hold-outs
rmse = nan(n_c, n_h);
maxe = nan(n_c, n_h);
for k = 1:n_c
    for j = 1:n_h
        rmse(k, j) = cands(k).metrics{j}.rmse_mv;
        maxe(k, j) = cands(k).metrics{j}.max_abs_mv;
    end
end

% ---- validity map of every candidate, as derive_validity_map computes it for a stage of the study
hs = struct("id", {holdouts.id}, "label", {holdouts.label}, "aged", {holdouts.aged}, "other_temperature", {holdouts.other_temperature}, ...
    "cell_type_uncertain", {holdouts.cell_type_uncertain});
stages = struct("stage", {}, "holdouts", {});
for k = 1:n_c
    per = struct("id", {}, "pass_capacity", {}, "capacity_applicable", {}, "capacity_error_pct", {}, "bins", {});
    for j = 1:n_h
        m = cands(k).metrics{j};
        per(end + 1) = struct("id", ids(j), "pass_capacity", m.pass_capacity, "capacity_applicable", m.capacity_applicable, ...
            "capacity_error_pct", m.capacity_error_pct, "bins", m.bins_validate); %#ok<AGROW>
    end
    stages(end + 1) = struct("stage", cands(k).name, "holdouts", per); %#ok<AGROW>
end
study_like = struct("criteria", crit, "holdouts", hs, "stages", stages);
shipped = jsondecode(fileread(fullfile(opts.PlantDir, "shipped_stage.json")));
decided = shipped.rule4_sensitivity.cases;               % the case as_decided is the first one
if iscell(decided)
    decided = decided{1};
else
    decided = decided(1);
end
assert(string(decided.("case")) == "as_decided", "bms_engine:ident:reference", "run_rule_candidates: the first rule-4 case of shipped_stage.json is not as_decided");
study_maps = study_stage_maps(shipped, decided.validated_bins);
study_cov = shipped.coverage_by_stage;
h1_pass_study = string(shipped.h1_pass_stages(:)');
for k = 1:n_c
    vm = bms_engine.ident.derive_validity_map(study_like, cands(k).name);
    cands(k).map = vm;
    % rule 3 with the candidate as one more stage of the study, numbered after S6
    as_stage = struct("stage", "S7", "empty", vm.empty, "coverage", vm.coverage, "map", vm.map);
    dec = bms_engine.ident.select_shipped_stage([study_maps, as_stage], h1_pass_study);
    cands(k).rule3 = struct("as_stage", "S7", "ahead_of_the_study_stages", dec.stage == "S7", "shipped_stage", dec.stage, "basis", dec.basis, ...
        "coverage_minus_s5", vm.coverage - study_cov.S5);
end
% the map of ("s5", "pseudo") must be the map of S5 of the study
m5 = cands(names == "s5_pseudo").map;
ref.s5_map_coverage = m5.coverage;
ref.s5_map_coverage_shipped = study_cov.S5;
ref.s5_map_bins = numel(m5.map);
assert(abs(m5.coverage - study_cov.S5) < 1e-12 && numel(m5.map) == shipped.n_validated_bins_by_stage.S5, "bms_engine:ident:reference", ...
    "run_rule_candidates: the map of (s5, pseudo) has coverage %.12f in %d bins, shipped_stage.json has %.12f in %d bins for S5", ...
    m5.coverage, numel(m5.map), study_cov.S5, shipped.n_validated_bins_by_stage.S5);

% ---- selection (the rule of bms_engine.ident.select_rule_candidate) and the selected candidate
% against today's model on every counted hold-out
j1 = find(ids == "H1", 1);
j2 = find(ids == "H2", 1);
assert(~isempty(j1) && ~isempty(j2), "bms_engine:ident:selection", "run_rule_candidates: the hold-outs H1 and H2 are needed for the selection");
sel = bms_engine.ident.select_rule_candidate(names, [cands.n_changed_rules], rmse(:, j1)', maxe(:, j1)', rmse(:, j2)');
sel.h2_max_abs_mv = maxe(:, j2)';
sel.today = "s5_pseudo";
[sel.selected_vs_today, worse, sel.vs_today_text] = compare_with_today(sel.selected_index, find(names == "s5_pseudo", 1), rmse, maxe, ids, counted);
sel.worse_rmse_on = cellstr(worse);
sel.reasoning = sel.reasoning + " " + sel.vs_today_text;

% ---- cell files and summary
if from_study
    source = "Candidate identification rule on the fitting records of stage S5 (bms_engine.ident.run_rule_candidates): cell " + st.cell + ...
        ", RPT0, C/10 discharge and 25-pulse GITT with its rests. NOT a shipped stage. Data: " + ...
        bms_engine.data.citation("7235858", "fitting records: Expt 5 cell " + st.cell + ", RPT0; hold-outs H1-H4; paper doi 10.1021/acsaem.2c02047") + " " + ...
        bms_engine.data.citation("10637534", "hold-outs H5-H12 (Expt 4 set 1) and their capacity references; paper doi 10.1016/j.jpowsour.2024.234185") + " " + ...
        bms_engine.data.citation("23627601", "Oxford Brookes laboratory hold-outs H13 and above; only the measured data of data/laboratory/lg_m50 is used");
    scope = "Cell-level data only: the fitting records of stage S5 (Expt 5 cell " + st.cell + ", RPT0) and the hold-outs of the identification study. No module-level record was read. No candidate was tuned to an error number.";
else
    source = "Candidate identification rule (bms_engine.ident.run_rule_candidates) on records passed in by the caller, not read from a data set. NOT a shipped stage.";
    scope = "Records passed in by the caller (opts.Study), not read from a data set. No candidate was tuned to an error number.";
end
inputs = cell(1, 0);                                       % the fitting records by role and SHA-256 (none for records passed in without them)
if isfield(st, "fitting")
    for q = 1:numel(st.fitting)
        inputs{end + 1} = struct("role", string(st.fitting(q).role), "sha256", string(st.fitting(q).sha256)); %#ok<AGROW>
    end
end
rows = cell(1, n_c);
for k = 1:n_c
    file = fullfile(out_dir, "m50t_" + cands(k).name + ".json");
    write_cell_file(file, cands(k), source, inputs, grid, from_study);
    cands(k).file = "m50t_" + cands(k).name + ".json";
    cands(k).file_sha256 = bms_engine.sha256_files(file);
    rows{k} = summary_row(cands(k), holdouts, counted);
end
ho_rows = cell(1, n_h);
for j = 1:n_h
    h = holdouts(j);
    ho_rows{j} = struct("id", ids(j), "label", string(h.label), "counted", counted(j), "aged", logical(h.aged), "other_temperature", logical(h.other_temperature), ...
        "cell_type_uncertain", logical(h.cell_type_uncertain), "direction", string(h.direction), "soc0", h.soc0, "n_samples", numel(h.t), ...
        "duration_s", h.t(end) - h.t(1), "i_min_a", min(h.i), "i_max_a", max(h.i));
end
summary = struct("generator", "bms_engine.ident.run_rule_candidates", ...
    "scope", scope, ...
    "conventions", "current +charge / -discharge [A]; errors are model minus measurement [mV]; RMSE and largest error inside the model SOC window 0.1..0.9 (validate_ecm), per SOC bin of 0.1 as validate_ecm bins them", ...
    "criteria", crit, "soc_breakpoints", grid, "capacity_ah", cap, ...
    "rc_rules", {cellstr(rc_rules)}, "ocv_rules", {cellstr(ocv_rules)}, ...
    "table_rules", "tables on the SOC grid as stage S5: R0 linear over the onset SOC with linear extrapolation; RC values linear over the relaxation SOC of the used pulses, held flat below the lowest, extrapolated linearly above the highest; a row whose extrapolation is not positive is held flat above instead (held_flat_above); a resistance below 1e-7 Ohm is written as 1e-7 Ohm (n_r_floored)", ...
    "reference_check", ref, ...
    "study_coverage_by_stage", study_cov, "study_shipped_stage", string(shipped.stage), ...
    "study_validated_bins", "from engine/plant/shipped_stage.json (rule4_sensitivity, case as_decided)", ...
    "holdout_ids", {cellstr(ids)}, "counted_holdouts", {cellstr(ids(counted))}, ...
    "rmse_mv_table", rmse, "max_abs_mv_table", maxe, "candidate_names", {cellstr(names)}, ...
    "selection", sel);
summary.study_validated_bins_as_decided = decided.validated_bins;
summary.study_oxford_counted = decided.oxford_counted;
summary.holdouts = ho_rows;
summary.candidates = rows;
write_json(fullfile(out_dir, "summary.json"), summary);

out = struct("holdout_ids", ids, "counted", counted, "selection", sel, "reference_check", ref, "summary", summary, "out_dir", out_dir);
out.candidates = cands;
out.table = struct("rmse_mv", rmse, "max_abs_mv", maxe);
out.elapsed_s = toc(t_start);
fprintf("[run_rule_candidates] selected: %s. %s\n", sel.selected, sel.reasoning);
fprintf("[run_rule_candidates] %d candidates x %d hold-outs in %.1f s -> %s\n", n_c, n_h, out.elapsed_s, out_dir);
end


function [y, held] = rc_interp_study(soc_rc, val, soc_bp)
%RC_INTERP_STUDY The table rule of identification_study (its local rc_interp): linear inside,
%   held flat below the lowest relaxation SOC, linear extrapolation above the highest one.
%   Written-down exception: when that extrapolation gives a value that is not positive, the
%   row is held flat above the highest relaxation SOC (held = true).
[x, o] = sort(soc_rc(:)');
v = val(:)';
v = v(o);
[x, iu] = unique(x);
v = v(iu);
y = interp1(x, v, soc_bp, "linear", "extrap");
y(soc_bp < x(1)) = v(1);
above = soc_bp > x(end);
held = any(y(above) <= 0);
if held
    y(above) = v(end);
end
end


function m = score(p, holdout, crit)
%SCORE One hold-out exactly as the study scores a stage (validate_ecm), plus the mean error of
%   the window and, per SOC bin of validate_ecm, the mean error.
v = bms_engine.ident.validate_ecm(p, holdout, Criteria = crit);
err = v.err_mv;
soc = v.soc;
w = v.bin_width;
nb = round(1 / w);
bin_of = max(min(floor(soc / w + 1e-9) + 1, nb), 1);        % the bin index of validate_ecm
inwin = soc >= v.soc_window(1) & soc <= v.soc_window(2);
bins = struct("bin", {}, "soc_lo", {}, "soc_hi", {}, "n_samples", {}, "duration_s", {}, "rmse_mv", {}, "max_abs_mv", {}, "mean_mv", {}, ...
    "c_rate_min", {}, "c_rate_max", {});
for b = 1:nb
    g = v.bins(b);
    k = bin_of == b;
    assert(nnz(k) == g.n_samples, "bms_engine:ident:bins", "run_rule_candidates: bin %d holds %d samples here and %d in validate_ecm", b, nnz(k), g.n_samples);
    mean_mv = NaN;
    if any(k)
        mean_mv = mean(err(k));
        assert(abs(sqrt(mean(err(k).^2)) - g.rmse_mv) < 1e-9, "bms_engine:ident:bins", "run_rule_candidates: bin %d RMSE differs from validate_ecm", b);
    end
    bins(end + 1) = struct("bin", b, "soc_lo", g.soc_lo, "soc_hi", g.soc_hi, "n_samples", g.n_samples, "duration_s", g.duration_s, ...
        "rmse_mv", g.rmse_mv, "max_abs_mv", g.max_abs_mv, "mean_mv", mean_mv, "c_rate_min", g.c_rate_min, "c_rate_max", g.c_rate_max); %#ok<AGROW>
end
mean_win = NaN;
if any(inwin)
    mean_win = mean(err(inwin));
end
m = struct("rmse_mv", v.rmse_mv, "max_abs_mv", v.max_abs_mv, "mean_mv", mean_win, "max_error_ends_mv", v.max_error_ends_mv, ...
    "n_window", v.n_window, "n_samples", v.n_samples, "window_empty", v.window_empty, ...
    "pass_rmse", v.pass_rmse, "pass_max", v.pass_max, "pass_capacity", v.pass_capacity, "pass", v.pass, ...
    "capacity_applicable", v.capacity_applicable, "capacity_error_pct", v.capacity_error_pct, ...
    "rmse_all_mv", sqrt(mean(err.^2)), "max_abs_all_mv", max(abs(err)), "bins", bins, "bins_validate", v.bins);
end


function d = plant_deviation(p, file)
%PLANT_DEVIATION Largest relative deviation of a parameter set from a committed plant file
%   (capacity, OCV, R0 and the RC tables; 0 when the candidate is that stage, number for number).
c = jsondecode(fileread(file));
n = numel(c.soc_bp);
d = max(abs(p.soc_bp(:) - c.soc_bp(:)));
d = max(d, abs(p.capacity_ah / c.capacity_ah - 1));
d = max(d, max(abs(p.ocv_v(:) ./ c.ocv_v(:, 1) - 1)));
d = max(d, max(abs(p.r0_ohm(:) ./ c.r0_ohm(:, 1) - 1)));
r = reshape(double(c.r_rc_ohm), [], n);
tau = reshape(double(c.tau_rc_s), [], n);
if isvector(c.r_rc_ohm) && numel(c.r_rc_ohm) == n
    r = double(c.r_rc_ohm(:))';
    tau = double(c.tau_rc_s(:))';
end
if ~isequal(size(r), size(p.r_rc_ohm)) || c.n_rc ~= p.n_rc
    d = inf;
    return
end
d = max(d, max(abs(p.r_rc_ohm(:) ./ r(:) - 1)));
d = max(d, max(abs(p.tau_rc_s(:) ./ tau(:) - 1)));
end


function maps = study_stage_maps(shipped, vb)
%STUDY_STAGE_MAPS The fields of the study's stage maps that rule 3 reads (stage, empty,
%   coverage, map), from the committed shipped_stage.json: coverage_by_stage and the validated
%   bins vb of its case as_decided.
cov = shipped.coverage_by_stage;
maps = struct("stage", {}, "empty", {}, "coverage", {}, "map", {});
for f = string(fieldnames(cov))'
    bins = struct("soc_lo", {}, "soc_hi", {}, "c_rate_lo", {}, "c_rate_hi", {});
    if isfield(vb, f) && ~isempty(vb.(f))
        x = vb.(f);
        if iscell(x)
            x = [x{:}];
        end
        for q = 1:numel(x)
            bins(end + 1) = struct("soc_lo", x(q).soc_lo, "soc_hi", x(q).soc_hi, "c_rate_lo", x(q).c_rate_lo, "c_rate_hi", x(q).c_rate_hi); %#ok<AGROW>
        end
    end
    assert(numel(bins) == shipped.n_validated_bins_by_stage.(f), "bms_engine:ident:reference", ...
        "run_rule_candidates: shipped_stage.json names %d validated bins for %s and lists %d", shipped.n_validated_bins_by_stage.(f), f, numel(bins));
    maps(end + 1) = struct("stage", f, "empty", isempty(bins), "coverage", cov.(f), "map", bins); %#ok<AGROW>
end
end


function [cmp, worse, txt] = compare_with_today(k_sel, k0, rmse, maxe, ids, counted)
%COMPARE_WITH_TODAY The selected candidate against today's model (s5, pseudo) on every counted
%   hold-out: RMSE and largest error of both, their change, and the hold-outs on which the
%   RMSE of the selected candidate is higher (said plainly in txt).
cmp = cell(1, 0);
worse = strings(1, 0);
if k_sel == 0
    txt = "Nothing is selected, so nothing is compared with today's model.";
    return
end
for j = find(counted)
    d_rmse = rmse(k_sel, j) - rmse(k0, j);
    d_max = maxe(k_sel, j) - maxe(k0, j);
    cmp{end + 1} = struct("id", ids(j), "rmse_today_mv", rmse(k0, j), "rmse_selected_mv", rmse(k_sel, j), "rmse_change_mv", d_rmse, ...
        "max_today_mv", maxe(k0, j), "max_selected_mv", maxe(k_sel, j), "max_change_mv", d_max, "worse_rmse", d_rmse > 0, "worse_max", d_max > 0); %#ok<AGROW>
    if d_rmse > 0
        worse(end + 1) = sprintf("%s (%.2f -> %.2f mV)", ids(j), rmse(k0, j), rmse(k_sel, j)); %#ok<AGROW>
    end
end
if k_sel == k0
    txt = "The selected candidate is today's model.";
elseif isempty(worse)
    txt = "Against today's model (s5, pseudo) its RMSE is not higher on any counted hold-out.";
else
    txt = "Against today's model (s5, pseudo) its RMSE is HIGHER on the counted hold-outs " + strjoin(worse, ", ") + ".";
end
end


function row = summary_row(c, holdouts, counted)
% one candidate of summary.json
u = c.rc.used;
n_h = numel(holdouts);
ho = cell(1, n_h);
for j = 1:n_h
    m = c.metrics{j};
    e = struct("id", string(holdouts(j).id), "counted", counted(j), "rmse_mv", m.rmse_mv, "max_abs_mv", m.max_abs_mv, "mean_mv", m.mean_mv, ...
        "max_error_ends_mv", m.max_error_ends_mv, "n_window", m.n_window, "window_empty", m.window_empty, "pass_rmse", m.pass_rmse, "pass_max", m.pass_max, ...
        "pass_capacity", m.pass_capacity, "capacity_applicable", m.capacity_applicable, "capacity_error_pct", m.capacity_error_pct, ...
        "rmse_all_mv", m.rmse_all_mv, "max_abs_all_mv", m.max_abs_all_mv);
    e.bins = num2cell(m.bins);
    ho{j} = e;
end
vm = c.map;
mp = cell(1, numel(vm.map));
for q = 1:numel(vm.map)
    x = vm.map(q);
    mp{q} = struct("soc_lo", x.soc_lo, "soc_hi", x.soc_hi, "c_rate_lo", x.c_rate_lo, "c_rate_hi", x.c_rate_hi, "n_counted", x.n_counted, "holdouts", {cellstr(string(x.holdouts))});
end
bn = cell(1, numel(vm.bins));
for q = 1:numel(vm.bins)
    x = vm.bins(q);
    bn{q} = struct("soc_lo", x.soc_lo, "soc_hi", x.soc_hi, "validated", x.validated, "n_assessed", x.n_assessed, "n_failing", x.n_failing, ...
        "failing", {cellstr(string(x.failing))}, "reason", x.reason);       % no failing hold-out: derive_validity_map leaves [] there
end
row = struct("name", c.name, "rc_rule", c.rc_rule, "ocv_rule", c.ocv_rule, "n_changed_rules", c.n_changed_rules, ...
    "rc_text", c.rc.text, "ocv_text", c.ocv.text, "n_rc", c.rc.n_rc, "stage_structure", c.rc.stage, "capacity_ah", c.p.capacity_ah, ...
    "cell_file", c.file, "cell_file_sha256", c.file_sha256);
row.rc_points = struct("soc_relax", c.rc.soc_relax, "used", u, "r_ohm", {num2cell(c.rc.r_ohm, 2)}, "tau_s", {num2cell(c.rc.tau_s, 2)}, ...
    "sat_factor", {num2cell(c.rc.sat_factor, 2)}, "relax_rmse_mv", c.rc.rmse_relax_mv, "duration_s", c.rc.duration_s, "v_rest_end", c.rc.v_rest_end);
rg = struct("r1_mohm", 1e3 * [min(c.rc.r_ohm(1, u)), max(c.rc.r_ohm(1, u))], "tau1_s", [min(c.rc.tau_s(1, u)), max(c.rc.tau_s(1, u))], ...
    "sat_factor1", [min(c.rc.sat_factor(1, u)), max(c.rc.sat_factor(1, u))], "relax_rmse_mv", [min(c.rc.rmse_relax_mv(u)), max(c.rc.rmse_relax_mv(u))]);
if c.rc.n_rc >= 2
    rg.r2_mohm = 1e3 * [min(c.rc.r_ohm(2, u)), max(c.rc.r_ohm(2, u))];
    rg.tau2_s = [min(c.rc.tau_s(2, u)), max(c.rc.tau_s(2, u))];
    rg.sat_factor2 = [min(c.rc.sat_factor(2, u)), max(c.rc.sat_factor(2, u))];
    rg.r1_plus_r2_mohm = 1e3 * [min(sum(c.rc.r_ohm(:, u), 1)), max(sum(c.rc.r_ohm(:, u), 1))];
    rg.n_tau2_at_pulse_bound = nnz(c.rc.tau_s(2, u) >= 0.99 * c.rc.duration_s(u));
end
row.rc_ranges = rg;
row.tables = c.tables;
a = c.ocv.anchors;
row.ocv = struct("rule", c.ocv.rule, "r_dc_ohm", c.ocv.r_dc_ohm, "correction_mv", c.ocv.correction_mv, "monotone", c.ocv.monotone, ...
    "ocv_soc0_v", c.p.ocv_v(1), "ocv_soc1_v", c.p.ocv_v(end), "ocv_v", c.p.ocv_v, ...
    "anchors", struct("soc", a.soc, "v_rest", a.v_rest, "curve_v", a.curve_v, "d_mv", 1e3 * a.d_v, "kind", {cellstr(a.kind)}));
not_counted = strings(1, 0);
if ~isempty(vm.excluded)
    not_counted = [vm.excluded.holdout];
end
row.validity_map = struct("rule", vm.rule, "coverage", vm.coverage, "empty", vm.empty, "n_validated_bins", numel(vm.map), "map", {mp}, "bins", {bn}, ...
    "not_counted", {cellstr(not_counted)});
row.rule3 = c.rule3;
row.holdouts = ho;
end


function write_cell_file(file, c, source, inputs, grid, from_study)
% Plant-format file of one candidate (the format of identification_study's write_params,
% contract v2 without validity): N x 3 tables with the identified column replicated on a
% 0 / 25 / 45 degC axis, RC tables as nested arrays, r1_ohm / tau1_s for the first pair.
% No creation time and no machine-dependent path. NOT a shipped stage.
p = c.p;
temp_bp_k = [273.15 298.15 318.15];
n_t = numel(temp_bp_k);
notes = "CANDIDATE identification rule, not a shipped stage: RC rule """ + c.rc_rule + """ (" + c.rc.text + "), OCV rule """ + c.ocv_rule + """ (" + c.ocv.text + "). " + ...
    sprintf("OCV(SOC) + R0(SOC) + %d RC pair(s). SOC breakpoints refined below 0.2; RC values held flat below the lowest relaxation SOC of a used pulse. ", p.n_rc) + ...
    "Temperature axis NOT identified: 25 C data only, the identified 25 C column is replicated at 0 C and 45 C so that the breakpoints are strictly increasing. " + ...
    "No hysteresis model. No validity map in this file (the map of the candidate is in summary.json). v_range_v upper bound Inf is stored as null (m50t_cell_params restores Inf).";
s = struct("stage", string(p.stage), "source", string(source), ...
    "capacity_ah", p.capacity_ah, "soc_bp", p.soc_bp(:)', "temp_bp_k", temp_bp_k, ...
    "ocv_v", repmat(p.ocv_v(:), 1, n_t), "r0_ohm", repmat(p.r0_ohm(:), 1, n_t), "n_rc", p.n_rc, ...
    "r_rc_ohm", {{}}, "tau_rc_s", {{}}, "v_range_v", [0 inf], "has_rc", p.n_rc >= 1, "notes", notes);
s.r_rc_ohm = num2cell(p.r_rc_ohm, 2);
s.tau_rc_s = num2cell(p.tau_rc_s, 2);
s.r1_ohm = p.r_rc_ohm(1, :);
s.tau1_s = p.tau_rc_s(1, :);
idf = struct("generator", "bms_engine.ident.run_rule_candidates", "candidate", c.name, "rc_rule", c.rc_rule, "ocv_rule", c.ocv_rule, ...
    "shipped", false, "soc_breakpoints", grid);
if from_study
    idf.dataset_doi = "10.5281/zenodo.7235858";
end
idf.inputs = inputs;
idf.tables = c.tables;
idf.note = "Deterministic: this file holds no creation time and no machine-dependent path; the fitting records are named by their role and SHA-256.";
s.identified_from = idf;
write_json(file, s);
end


function write_json(file, s)
fid = fopen(file, "w", "n", "UTF-8");
assert(fid > 0, "bms_engine:ident:cannotWrite", "cannot write %s", file);
fwrite(fid, jsonencode(s, "PrettyPrint", true), "char");
fclose(fid);
end
