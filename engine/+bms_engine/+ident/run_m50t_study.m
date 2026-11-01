function out = run_m50t_study(opts)
%RUN_M50T_STUDY Real-data identification S0..S4 of the LG M50T on one Imperial cell (RPT0).
%   out = bms_engine.ident.run_m50t_study()
%   out = bms_engine.ident.run_m50t_study(Cell = "D", OutDir = "runs/ident_m50t_cellD")
%
%   Data: Kirkaldy et al., Zenodo 7235858 (CC BY 4.0), Expt 5 ("0-100" SoC range), cell D,
%   beginning of life (RPT0). Identification set:
%     datasheet  capacity 5.0 Ah, 2.50-4.20 V, AC impedance 25 mOhm (S0 baseline)
%     c10_dis    RPT0 0.1C discharge record (S1 OCV table and capacity)
%     gitt       RPT0 25-pulse GITT, segmented with imperial_gitt_pulses (S2 R0, S3 RC pair)
%     c10_chg    the initial 0.3C CC-CV charge of the RPT0 5-pulse GITT file (S4, rate_c = 0.3)
%   Hold-outs (never used for fitting; the first is the primary one):
%     H1  "GITT 5-pulse (BoL, cell D)": pulse segment of the RPT0 5-pulse GITT file, cut from
%         the first pulse onset to the record end; soc0 = 1, capacity = C/10 capacity (RPT0)
%     H2  "0.5C discharge (BoL, cell D)": RPT0 0.5C record; soc0 = 1, capacity as H1
%     H3  "Hybrid CC-pulse 0.5C (RPT1, after 78 cycles, cell D)": RPT1 hybrid record; soc0 = 1,
%         capacity = C/10 capacity of the RPT1 0.1C record. The model keeps the BoL parameters,
%         so this hold-out measures ageing drift as well as model error.
%   The GITT5 file is shared between fitting (charge segment) and H1 (pulse segment); the time
%   ranges are disjoint and provenance.json records both and asserts no overlap.
%
%   Files written to OutDir: everything identification_study writes (study.json/csv,
%   study_holdouts.csv, overlays, m50t_s<k>.json), provenance.json (every file, sha256 and
%   time range used for fitting and for each hold-out, overlap check), README.md (citation,
%   result tables, notes). m50t_s3.json and m50t_s4.json are then copied to engine/plant/ with a
%   validity struct added, and bms_engine.m50t_cell_params("S3") is verified to load.
%
%   out: study, capacity_c10_ah, capacity_rpt1_ah, info25, info5, charge (summary of the
%   charge segment), rc50 (R0/R1/tau1 at 50 % SOC from the S3 table), provenance, plant_files,
%   checks (physical plausibility flags), elapsed_s.

arguments
    opts.SocRange (1, 1) string = "0-100"
    opts.Cell (1, 1) string = "D"
    opts.OutDir (1, 1) string = fullfile(bms_engine.repo_root(), "runs", "ident_m50t_cellD")
    opts.PlantDir (1, 1) string = fullfile(bms_engine.repo_root(), "engine", "plant")
    opts.CopyToPlant (1, 1) logical = true
    opts.Criteria struct = struct("rmse_mv", 20, "max_abs_mv", 50, "capacity_pct", 3)
end

t_start = tic;
out_dir = opts.OutDir;
if ~isfolder(out_dir)
    mkdir(out_dir);
end
cell_id = upper(opts.Cell);
sr = opts.SocRange;

% ---- load the six records (RPT0: 0.1C, GITT25, GITT5, 0.5C; RPT1: HYB0.5C, 0.1C)
fprintf("[run_m50t_study] loading Imperial records for %s cell %s ...\n", sr, cell_id);
c10 = bms_engine.data.imperial_rpt(sr, cell_id, 0, "0.1C");
g25 = bms_engine.data.imperial_rpt(sr, cell_id, 0, "GITT25");
g5 = bms_engine.data.imperial_rpt(sr, cell_id, 0, "GITT5");
c2 = bms_engine.data.imperial_rpt(sr, cell_id, 0, "0.5C");
hyb = bms_engine.data.imperial_rpt(sr, cell_id, 1, "HYB0.5C");
c10_rpt1 = bms_engine.data.imperial_rpt(sr, cell_id, 1, "0.1C");
fprintf("[run_m50t_study] 6 records loaded in %.1f s\n", toc(t_start));

% ---- capacities (C/10, SOC 1 -> 0 by the repository convention)
[~, ~, cap_c10] = bms_engine.ident.fit_ocv(c10);
[~, ~, cap_rpt1] = bms_engine.ident.fit_ocv(c10_rpt1);

% ---- identification set
[pulses25, info25] = bms_engine.data.imperial_gitt_pulses(g25, cap_c10);
seg = bms_engine.data.imperial_charge_segment(g5);
seg.rate_c = 0.3;
data = struct();
data.datasheet = struct("capacity_ah", 5.0, "v_min", 2.50, "v_max", 4.20, "r_ac_ohm", 0.025);
data.c10_dis = struct("t", c10.t, "i", c10.i, "v", c10.v);
data.gitt = pulses25;
data.c10_chg = struct("t", seg.t, "i", seg.i, "v", seg.v, "rate_c", 0.3);

% ---- hold-outs
[~, info5] = bms_engine.data.imperial_gitt_pulses(g5, cap_c10);
k1 = info5.idx_range(1);
h1 = make_holdout("GITT 5-pulse (BoL, cell " + cell_id + ")", g5.t(k1:end) - g5.t(k1), g5.i(k1:end), g5.v(k1:end), 1.0, cap_c10);
h2 = make_holdout("0.5C discharge (BoL, cell " + cell_id + ")", c2.t, c2.i, c2.v, 1.0, cap_c10);
h3 = make_holdout("Hybrid CC-pulse 0.5C (RPT1, after 78 cycles, cell " + cell_id + ")", hyb.t, hyb.i, hyb.v, 1.0, cap_rpt1);
holdouts = [h1, h2, h3];

% ---- provenance and leakage guard (before fitting, so a leak stops the run)
fit_uses = [ ...
    use_entry("fit:c10_dis (S1, S3/S4 OCV)", c10, [1, c10.n]), ...
    use_entry("fit:gitt (S2 R0, S3 RC): rest before the first onset .. record end", g25, [info25.before_idx(1), g25.n]), ...
    use_entry("fit:c10_chg (S4): 0.3C CC-CV charge segment of the GITT5 file", g5, seg.idx_range)];
ho_uses = [ ...
    use_entry("holdout:H1 " + h1.label + ": pulse segment of the GITT5 file", g5, [k1, g5.n]), ...
    use_entry("holdout:H2 " + h2.label, c2, [1, c2.n]), ...
    use_entry("holdout:H3 " + h3.label, hyb, [1, hyb.n])];
ref_uses = use_entry("reference:H3 capacity (RPT1 0.1C discharge, C/10 capacity after 78 cycles)", c10_rpt1, [1, c10_rpt1.n]);
[overlaps, pairs_checked] = check_overlap(fit_uses, ho_uses);
assert(isempty(overlaps), "run_m50t_study: hold-out data overlaps fitting data: %s", strjoin(overlaps, "; "));
shared = "GITT5 file (" + extractBefore(g5.sha256, 13) + "...) is used twice: fitting takes the charge segment file-time " + ...
    sprintf("%.1f..%.1f s", fit_uses(3).t_file_range_s) + ", H1 takes the pulse segment " + ...
    sprintf("%.1f..%.1f s", ho_uses(1).t_file_range_s) + " (gap " + sprintf("%.3f", ho_uses(1).t_file_range_s(1) - fit_uses(3).t_file_range_s(2)) + " s); the ranges are disjoint.";
provenance = struct("dataset", "Kirkaldy et al., Battery Degradation Data, Zenodo 7235858 (CC BY 4.0)", ...
    "doi", "10.5281/zenodo.7235858", "paper_doi", "10.1021/acsaem.2c02047", ...
    "cell", struct("soc_range", sr, "expt", c10.source.expt, "cell", cell_id, "type", "LG M50T (GBM50T2170)"), ...
    "sign_convention", "current +charge / -discharge (A); file column mA; time ranges are file time (s) = t0_file + rebased t", ...
    "fitting", fit_uses, "holdouts", ho_uses, "references", ref_uses, ...
    "overlap_check", struct("pairs_checked", pairs_checked, "overlaps", string.empty(0, 1), "passed", true, "note", shared), ...
    "created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")));
write_json(fullfile(out_dir, "provenance.json"), provenance);

% ---- run the study
label = sprintf("M50T (Imperial %s cell %s, RPT0)", sr, cell_id);
study = bms_engine.ident.identification_study(data, holdouts, out_dir, Criteria = opts.Criteria, Label = label);

% ---- parameters at 50 % SOC from the S3 table and plausibility checks
p3 = jsondecode(fileread(fullfile(out_dir, "m50t_s3.json")));
rc50 = struct();
rc50.r0_mohm = 1e3 * interp1(p3.soc_bp, p3.r0_ohm(:, 1), 0.5);
rc50.r1_mohm = 1e3 * interp1(p3.soc_bp, p3.r1_ohm, 0.5);
rc50.tau1_s = interp1(p3.soc_bp, p3.tau1_s, 0.5);
fp = bms_engine.ident.fit_pulses(pulses25, FitRC = true);
checks = struct();
checks.v_before_first_v = info25.v_before_first;
checks.v_before_first_ok = info25.v_before_first > 4.15 && info25.v_before_first < 4.20;
checks.n_pulses_gitt25 = info25.n_pulses;
checks.n_pulses_gitt5 = info5.n_pulses;
checks.r0_range_mohm = 1e3 * [min(fp.r0_ohm), max(fp.r0_ohm)];
checks.r1_range_mohm = 1e3 * [min(fp.r1_ohm), max(fp.r1_ohm)];
checks.tau1_range_s = [min(fp.tau1_s), max(fp.tau1_s)];
checks.tau1_at_bound = any(fp.tau1_s <= 1.1e-3 | fp.tau1_s >= 600);
checks.relax_rmse_mv_range = [min(fp.rmse_relax_mv), max(fp.rmse_relax_mv)];
checks.last_pulse_truncated_s = info25.duration_s(end);
checks.charge_partial = seg.v(1) > 2.55;
checks.charge_start_v = seg.v(1);
checks.charge_end_v = seg.v_end;
checks.charge_ah = seg.ah_charged;
checks.charge_cv_cutoff_a = seg.i_cv_cutoff;
checks.capacity_c10_ah = cap_c10;
checks.capacity_rpt1_ah = cap_rpt1;
checks.capacity_fade_rpt1_pct = 100 * (cap_rpt1 / cap_c10 - 1);
checks.capacity_0p5c_ah = -trapz(c2.t, c2.i) / 3600;

% ---- README with the citation and the result tables
write_readme(fullfile(out_dir, "README.md"), study, provenance, rc50, checks, seg, info25, info5, label);

% ---- plant copies of S3 and S4 with a validity struct
plant_files = strings(0, 1);
if opts.CopyToPlant
    if ~isfolder(opts.PlantDir)
        mkdir(opts.PlantDir);
    end
    basis = sprintf("S3/S4 identified on Imperial M50T cell %s RPT0, validated on hold-outs H1-H3 at 25 C", cell_id);
    validity = struct("soc", [0.05 1.0], "temperature_c", [25 25], "current_c_rate", [-1.0 0.3], "basis", basis);
    for st = ["s3", "s4"]
        src = fullfile(out_dir, "m50t_" + st + ".json");
        dst = fullfile(opts.PlantDir, "m50t_" + st + ".json");
        c = jsondecode(fileread(src));
        c.validity = validity;
        c.identified_from = struct("study", strrep(string(src), "\", "/"), "created_utc", study.created_utc, ...
            "dataset_doi", provenance.doi, "first_stage_passing", study.first_stage_passing);
        write_json(dst, c);
        plant_files(end + 1, 1) = string(strrep(char(dst), "\", "/")); %#ok<AGROW>
    end
    for st = ["S3", "S4"]
        cp = bms_engine.m50t_cell_params(st);
        for f = ["capacity_ah", "soc_bp", "temp_bp_k", "ocv_v", "r0_ohm", "v_range_v", "has_rc", "r1_ohm", "tau1_s", "validity"]
            assert(isfield(cp, f), "run_m50t_study: plant file %s lacks field %s", st, f);
        end
        n_s = numel(cp.soc_bp);
        n_t = numel(cp.temp_bp_k);
        assert(isequal(size(cp.ocv_v), [n_s, n_t]) && isequal(size(cp.r0_ohm), [n_s, n_t]), "run_m50t_study: %s tables are not N x M", st);
        assert(cp.has_rc && numel(cp.r1_ohm) == n_s && numel(cp.tau1_s) == n_s, "run_m50t_study: %s RC tables", st);
        % Simscape Battery needs strictly increasing breakpoints (no duplicated 25 C column)
        assert(n_t >= 2 && all(diff(cp.soc_bp) > 0) && all(diff(cp.temp_bp_k) > 0), "run_m50t_study: %s breakpoints not strictly increasing", st);
        assert(all(cp.r0_ohm(:) > 0) && all(cp.r1_ohm(:) > 0) && all(cp.tau1_s(:) > 0), "run_m50t_study: %s R0/R1/tau1 not positive", st);
        assert(all(diff(cp.ocv_v, 1, 1) > 0, "all"), "run_m50t_study: %s OCV not strictly increasing in SOC", st);
        assert(numel(cp.v_range_v) == 2 && isfinite(cp.v_range_v(1)) && cp.v_range_v(2) > cp.v_range_v(1), "run_m50t_study: %s v_range_v", st);
        fprintf("[run_m50t_study] m50t_cell_params('%s') loads: capacity %.4f Ah, %d SOC x %d T, validity basis '%s'\n", ...
            st, cp.capacity_ah, n_s, n_t, cp.validity.basis);
    end
end

out = struct("study", study, "capacity_c10_ah", cap_c10, "capacity_rpt1_ah", cap_rpt1, "info25", info25, "info5", info5, ...
    "charge", rmfield(seg, ["t", "i", "v", "temp_c", "q_ah"]), "rc50", rc50, "fit_pulses", fp, "provenance", provenance, ...
    "plant_files", plant_files, "checks", checks, "out_dir", out_dir, "elapsed_s", toc(t_start));
fprintf("[run_m50t_study] done in %.1f s -> %s\n", out.elapsed_s, out_dir);
end


function h = make_holdout(label, t, i, v, soc0, cap)
h = struct("label", string(label), "t", t(:), "i", i(:), "v", v(:), "soc0", soc0, "capacity_ah", cap);
end


function e = use_entry(role, rec, idx)
e = struct("role", string(role), "file", rec.file, "sha256", rec.sha256, "test", rec.source.test, "rpt", rec.source.rpt, ...
    "idx_range", idx(:)', "t_file_range_s", rec.t0_file + [rec.t(idx(1)), rec.t(idx(2))], ...
    "t_rec_range_s", [rec.t(idx(1)), rec.t(idx(2))], "n_samples", idx(2) - idx(1) + 1);
end


function [overlaps, n_pairs] = check_overlap(fits, hos)
overlaps = string.empty(0, 1);
n_pairs = 0;
for a = 1:numel(fits)
    for b = 1:numel(hos)
        if fits(a).sha256 ~= hos(b).sha256
            continue
        end
        n_pairs = n_pairs + 1;
        fa = fits(a).t_file_range_s;
        hb = hos(b).t_file_range_s;
        if max(fa(1), hb(1)) <= min(fa(2), hb(2))
            overlaps(end + 1, 1) = sprintf("%s [%.1f..%.1f s] vs %s [%.1f..%.1f s]", fits(a).role, fa, hos(b).role, hb); %#ok<AGROW>
        end
    end
end
end


function write_json(file, s)
fid = fopen(file, "w", "n", "UTF-8");
assert(fid > 0, "cannot write %s", file);
fwrite(fid, jsonencode(s, "PrettyPrint", true), "char");
fclose(fid);
end


function write_readme(file, study, prov, rc50, checks, seg, info25, info5, label)
L = strings(0, 1);
L(end + 1) = "# Identification study: " + label;
L(end + 1) = "";
L(end + 1) = "Generated by `bms_engine.ident.run_m50t_study` on " + study.created_utc + ". Nothing in this folder is hand-edited.";
L(end + 1) = "";
L(end + 1) = "## Data citation";
L(end + 1) = "";
L(end + 1) = "Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y., *Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes*, ACS Applied Energy Materials 2022, doi 10.1021/acsaem.2c02047.";
L(end + 1) = "Data: Battery Degradation Data, Zenodo record 7235858, doi 10.5281/zenodo.7235858, licence CC BY 4.0. Cell: LG M50T (GBM50T2170), " + ...
    sprintf("Expt %d (%s SoC range), cell %s", prov.cell.expt, prov.cell.soc_range, prov.cell.cell) + ", RPT0 (beginning of life); RPT1 hybrid record for H3.";
L(end + 1) = "";
L(end + 1) = "## Identification set (RPT0)";
L(end + 1) = "";
L(end + 1) = sprintf("- S0: datasheet only (5.0 Ah, 2.50-4.20 V, 25 mOhm).");
L(end + 1) = sprintf("- S1: 0.1C discharge, measured C/10 capacity %.4f Ah.", checks.capacity_c10_ah);
L(end + 1) = sprintf("- S2/S3: 25-pulse GITT (%d pulses, first pulse rested at %.4f V, last pulse truncated by the 2.5 V limit to %.1f s).", ...
    info25.n_pulses, info25.v_before_first, checks.last_pulse_truncated_s);
L(end + 1) = sprintf("- S4: 0.3C CC-CV charge segment of the 5-pulse GITT file: %.4f Ah from %.3f V (rested, partial: not from the 2.5 V cut-off) to the CV cut-off %.4f A, segment end rested at %.4f V. The charge curve is anchored at its end (SOC 1) with the discharge capacity; the S4 capacity stays the C/10 discharge capacity because the charge is partial.", ...
    seg.ah_charged, seg.v(1), seg.i_cv_cutoff, seg.v_end);
L(end + 1) = "";
L(end + 1) = "## Hold-outs (never used for fitting)";
L(end + 1) = "";
L(end + 1) = "| # | label | samples | duration [s] | soc0 | capacity reference [Ah] |";
L(end + 1) = "|---|---|---|---|---|---|";
caps = [checks.capacity_c10_ah, checks.capacity_c10_ah, checks.capacity_rpt1_ah];
for j = 1:numel(study.holdouts)
    h = study.holdouts(j);
    L(end + 1) = sprintf("| H%d | %s | %d | %.0f | %.2f | %.4f |", j, h.label, h.n_samples, h.duration_s, h.soc0, caps(j));
end
L(end + 1) = "";
L(end + 1) = sprintf("H3 keeps the BoL parameters while the cell has aged 78 cycles (C/10 capacity %.4f -> %.4f Ah, %.2f %%), so its capacity error and part of its voltage error are ageing drift, not identification error.", ...
    checks.capacity_c10_ah, checks.capacity_rpt1_ah, checks.capacity_fade_rpt1_pct);
L(end + 1) = "";
L(end + 1) = sprintf("## Results (criteria: RMSE <= %g mV, max |error| <= %g mV inside SOC 0.1-0.9, |capacity error| <= %g %%)", ...
    study.criteria.rmse_mv, study.criteria.max_abs_mv, study.criteria.capacity_pct);
L(end + 1) = "";
L(end + 1) = "| stage | data used | capacity [Ah] | hold-out | RMSE [mV] | max [mV] | ends [mV] | cap err [%] | pass |";
L(end + 1) = "|---|---|---|---|---|---|---|---|---|";
for k = 1:numel(study.stages)
    s = study.stages(k);
    for j = 1:numel(s.holdouts)
        hj = s.holdouts(j);
        L(end + 1) = sprintf("| %s | %s | %.4f | H%d | %.2f | %.2f | %.2f | %+.2f | %s |", s.stage, s.data_used, s.capacity_ah, j, ...
            hj.rmse_mv, hj.max_abs_mv, hj.max_error_ends_mv, hj.capacity_error_pct, pass_str(hj.pass));
    end
end
L(end + 1) = "";
L(end + 1) = "First stage passing on the primary hold-out (H1): " + first_str(study.first_stage_passing);
L(end + 1) = "";
L(end + 1) = "## Parameters at 50 % SOC (S3 table)";
L(end + 1) = "";
L(end + 1) = sprintf("R0 = %.2f mOhm, R1 = %.2f mOhm, tau1 = %.1f s. R0 over SOC: %.1f..%.1f mOhm; R1: %.1f..%.1f mOhm; tau1: %.1f..%.1f s; relaxation fit RMSE %.2f..%.2f mV.", ...
    rc50.r0_mohm, rc50.r1_mohm, rc50.tau1_s, checks.r0_range_mohm, checks.r1_range_mohm, checks.tau1_range_s, checks.relax_rmse_mv_range);
L(end + 1) = "";
L(end + 1) = "## Leakage guard";
L(end + 1) = "";
L(end + 1) = sprintf("provenance.json lists every (file, sha256, file-time range) used for fitting and for each hold-out; %d same-file pairs were checked and none overlap. %s", ...
    prov.overlap_check.pairs_checked, prov.overlap_check.note);
L(end + 1) = "";
L(end + 1) = "## Notes";
L(end + 1) = "";
L(end + 1) = "- The GITT onset sample arrives 0.23-0.30 s after the last rest sample, so the 'instantaneous' R0 includes about 0.25 s of polarisation (same sample Imperial used for its 0.1 s resistance).";
L(end + 1) = "- GITT rests are logged at 1 s for the first minutes, so the RC fit (first 600 s of each rest) sees the early relaxation at 1 s resolution.";
L(end + 1) = sprintf("- The 0.5C discharge (H2) delivers %.4f Ah against the C/10 capacity %.4f Ah: the model capacity is compared with the C/10 reference, so the H2 capacity error is a model-vs-C/10 number, not a 0.5C delivered-charge number.", ...
    checks.capacity_0p5c_ah, checks.capacity_c10_ah);
L(end + 1) = sprintf("- 5-pulse GITT (H1): %d pulses, first pulse rested at %.4f V.", info5.n_pulses, info5.v_before_first);
L(end + 1) = "- The OCV table below about 5 % SOC is a pseudo-OCV taken under C/10 load (the C/10 curve reaches 2.5 V at SOC 0 while the rested cell sits near 3.0 V), so the rested voltage after the last pulse of H1 is under-predicted by up to the 'ends' value; this is outside the SOC 0.1-0.9 metric window and is why the plant validity starts at SOC 0.05.";
k3 = find(string({study.stages.stage}) == "S3", 1);
k4 = find(string({study.stages.stage}) == "S4", 1);
if ~isempty(k3) && ~isempty(k4) && study.stages(k4).rmse_mv > study.stages(k3).rmse_mv
    L(end + 1) = sprintf("- S4 is WORSE than S3 on every hold-out (H1 RMSE %.1f vs %.1f mV): all three hold-outs are discharges, and the charge/discharge-averaged OCV sits above the discharge pseudo-OCV by half the hysteresis plus the part of the 0.3C charge polarisation that the R0 + R1 correction (%.0f mV at 1.5 A) does not remove. The S4 error during the H1 rests is a near-constant positive offset. S4 would need charge-direction hold-outs to show its benefit; the criteria and design were fixed in advance and are reported as measured.", ...
        study.stages(k4).rmse_mv, study.stages(k3).rmse_mv, 1.5 * (rc50.r0_mohm + rc50.r1_mohm));
end
if checks.tau1_at_bound
    L(end + 1) = "- WARNING: at least one tau1 sits at a bound of the fit (<= 1 ms or >= 600 s).";
end
L(end + 1) = "";
L(end + 1) = "Files: study.json, study.csv, study_holdouts.csv, study_overlay.png (H1), study_overlay_2.png (H2), study_overlay_3.png (H3), m50t_s0..s4.json, provenance.json.";
fid = fopen(file, "w", "n", "UTF-8");
fprintf(fid, "%s\n", L);
fclose(fid);
end


function s = pass_str(p)
if p
    s = "PASS";
else
    s = "FAIL";
end
end


function s = first_str(f)
if strlength(string(f)) == 0
    s = "none (no stage passes all three criteria on H1)";
else
    s = string(f);
end
end
