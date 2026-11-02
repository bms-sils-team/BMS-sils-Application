function out = run_m50t_study(opts)
%RUN_M50T_STUDY Real-data identification S0..S4 of the LG M50T on one Imperial cell (RPT0).
%   out = bms_engine.ident.run_m50t_study()
%   out = bms_engine.ident.run_m50t_study(Cell = "D", OutDir = "runs/ident_m50t_cellD")
%
%   Data: Kirkaldy et al., Zenodo 7235858 (CC BY 4.0), Expt 5 ("0-100" SoC range), cell D,
%   beginning of life (RPT0); drive-cycle hold-outs from Zenodo 10637534 Expt 4 (CC BY 4.0).
%   Identification set:
%     datasheet  capacity 5.0 Ah, 2.50-4.20 V, AC impedance 25 mOhm (S0 baseline)
%     c10_dis    RPT0 0.1C discharge record (S1 OCV table and capacity)
%     gitt       RPT0 25-pulse GITT, segmented with imperial_gitt_pulses (S2 R0, S3 RC pair)
%     c10_chg    the initial 0.3C CC-CV charge of the RPT0 5-pulse GITT file (S4, rate_c = 0.3)
%   Hold-outs (never used for fitting; H1 is the primary one, fixed in advance). Flags:
%   primary, aged (excluded from the BoL envelope), other_temperature (excluded from the
%   25 degC envelope), direction (from the current sign). Capacity references marked
%   capacity_ref_is_fit are the fitting capacity, so their capacity error is not applicable.
%     H1  GITT 5-pulse (BoL): pulse segment of the RPT0 5-pulse GITT file, soc0 1
%     H2  0.5C discharge (BoL): RPT0 0.5C record, soc0 1
%     H3  hybrid CC-pulse 0.5C, RPT1 after 78 cycles (aged), capacity = RPT1 C/10
%     H4  charge 0.3C partial (BoL, Expt 5): the initial CC-CV charge of the RPT0 25-pulse GITT
%         file (the same file as the S2/S3 fit, disjoint time range), soc0 end-anchored
%     H5  Expt 4 cell D set 1 "first_charge" (0.3C CC to 4.2 V without CV; soc0 forward)
%     H6/H7  Expt 4 cell D / E set 1 "first_discharge" (WLTP, 25 degC), soc0 1
%     H8/H9  Expt 4 cell B (10 degC) / F (40 degC) "first_discharge", other_temperature
%     H10 Expt 4 cell D "first_full_charge" (0.3C CC-CV from the 2.5 V cut-off; end-anchored)
%     H11/H12  Expt 4 cell D / E "first_full_discharge" (WLTP to the 2.5 V cut-off), soc0 1
%   Expt 4 capacity references: the cell's Expt 4 RPT0 C/10 capacity (imperial_rpt("expt4")
%   + fit_ocv), independent of the fitting data.
%
%   Files written to OutDir: everything identification_study writes (study.json/csv,
%   study_holdouts.csv, study_regions.csv, overlays, m50t_s<k>.json), envelope_s3.json /
%   envelope_s4.json (derive_envelope output), provenance.json (every file, sha256 and time
%   range used for fitting, for each hold-out and as a reference; overlap check), README.md.
%   With CopyToPlant, m50t_s3.json and m50t_s4.json are copied to engine/plant/ with the
%   DERIVED validity struct (derive_envelope; never hand-typed) and checked to load.
%
%   opts.PulseFit (fit_pulses options) and CopyToPlant = false are for sensitivity runs.
%
%   out: study, envelopes, capacity_c10_ah, capacity_rpt1_ah, capacity_expt4, info25, info5,
%   charge, rc50, fit_pulses, provenance, plant_files, checks, out_dir, elapsed_s.

arguments
    opts.SocRange (1, 1) string = "0-100"
    opts.Cell (1, 1) string = "D"
    opts.OutDir (1, 1) string = fullfile(bms_engine.repo_root(), "runs", "ident_m50t_cellD")
    opts.PlantDir (1, 1) string = fullfile(bms_engine.repo_root(), "engine", "plant")
    opts.CopyToPlant (1, 1) logical = true
    opts.Criteria struct = struct("rmse_mv", 20, "max_abs_mv", 50, "capacity_pct", 3)
    opts.PulseFit struct = struct()
end

t_start = tic;
out_dir = opts.OutDir;
if ~isfolder(out_dir)
    mkdir(out_dir);
end
cell_id = upper(opts.Cell);
sr = opts.SocRange;

% ---- load the six Expt 5 records (RPT0: 0.1C, GITT25, GITT5, 0.5C; RPT1: HYB0.5C, 0.1C)
fprintf("[run_m50t_study] loading Imperial records for %s cell %s ...\n", sr, cell_id);
c10 = bms_engine.data.imperial_rpt(sr, cell_id, 0, "0.1C");
g25 = bms_engine.data.imperial_rpt(sr, cell_id, 0, "GITT25");
g5 = bms_engine.data.imperial_rpt(sr, cell_id, 0, "GITT5");
c2 = bms_engine.data.imperial_rpt(sr, cell_id, 0, "0.5C");
hyb = bms_engine.data.imperial_rpt(sr, cell_id, 1, "HYB0.5C");
c10_rpt1 = bms_engine.data.imperial_rpt(sr, cell_id, 1, "0.1C");
fprintf("[run_m50t_study] 6 records loaded in %.1f s\n", toc(t_start));

% ---- Expt 4 drive-cycle records (Zenodo 10637534, set 1) and their RPT0 C/10 capacities
e4 = struct();
e4.d_dis = bms_engine.data.imperial_expt4_drive("D", Segment = "first_discharge");
e4.e_dis = bms_engine.data.imperial_expt4_drive("E", Segment = "first_discharge");
e4.b_dis = bms_engine.data.imperial_expt4_drive("B", Segment = "first_discharge");
e4.f_dis = bms_engine.data.imperial_expt4_drive("F", Segment = "first_discharge");
e4.d_chg = bms_engine.data.imperial_expt4_drive("D", Segment = "first_charge");
e4.d_fchg = bms_engine.data.imperial_expt4_drive("D", Segment = "first_full_charge");
e4.d_fdis = bms_engine.data.imperial_expt4_drive("D", Segment = "first_full_discharge");
e4.e_fdis = bms_engine.data.imperial_expt4_drive("E", Segment = "first_full_discharge");
cap4 = struct();
rpt4 = struct();
for x = ["B", "D", "E", "F"]
    rpt4.(x) = bms_engine.data.imperial_rpt("expt4", x, 0, "0.1C");
    [~, ~, cap4.(x)] = bms_engine.ident.fit_ocv(rpt4.(x));
end
fprintf("[run_m50t_study] Expt 4 records loaded, %.1f s so far\n", toc(t_start));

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
data.gitt_capacity_ah = cap_c10;
data.c10_chg = struct("t", seg.t, "i", seg.i, "v", seg.v, "rate_c", 0.3);

% ---- hold-outs
[~, info5] = bms_engine.data.imperial_gitt_pulses(g5, cap_c10);
k1 = info5.idx_range(1);
src_fit = sprintf("Expt 5 cell %s RPT0 0.1C discharge (C/10 %.4f Ah), the S1-S4 fitting capacity", cell_id, cap_c10);
ref4 = @(x) sprintf("Expt 4 cell %s RPT0 0.1C discharge (C/10 %.4f Ah, Zenodo 10637534)", x, cap4.(x));
h = struct([]);
h = add_h(h, "H1", "GITT 5-pulse (BoL, cell " + cell_id + ")", "Expt 5 RPT0 5-pulse GITT, pulse segment", ...
    g5.t(k1:end) - g5.t(k1), g5.i(k1:end), g5.v(k1:end), 1.0, cap_c10, src_fit, true, true, false, false);
h = add_h(h, "H2", "0.5C discharge (BoL, cell " + cell_id + ")", "Expt 5 RPT0 0.5C discharge", ...
    c2.t, c2.i, c2.v, 1.0, cap_c10, src_fit, true, false, false, false);
h = add_h(h, "H3", "Hybrid CC-pulse 0.5C (RPT1, after 78 cycles, cell " + cell_id + ")", "Expt 5 RPT1 hybrid CC-pulse 0.5C", ...
    hyb.t, hyb.i, hyb.v, 1.0, cap_rpt1, sprintf("Expt 5 cell %s RPT1 0.1C discharge (C/10 %.4f Ah after 78 cycles)", cell_id, cap_rpt1), ...
    false, false, true, false);
% H4: initial CC-CV charge of the GITT25 file; ends one sample before the rest sample that
% starts the S2/S3 fitting range (info25.before_idx(1)), so the ranges are disjoint
seg25 = bms_engine.data.imperial_charge_segment(g25);
i4 = seg25.idx_range(1):(info25.before_idx(1) - 1);
t4 = g25.t(i4) - g25.t(i4(1));
ah4 = sum(g25.i(i4(1:end - 1)) .* diff(g25.t(i4))) / 3600;      % forward ZOH, as ecm_simulate counts
soc0_h4 = 1 - ah4 / cap_c10;
h = add_h(h, "H4", "charge 0.3C partial (BoL, Expt 5 cell " + cell_id + ")", "Expt 5 RPT0 25-pulse GITT file, initial CC-CV charge + rest", ...
    t4, g25.i(i4), g25.v(i4), soc0_h4, cap_c10, src_fit, true, false, false, false);
h = add_h(h, "H5", "charge 0.3C CC to 4.2 V, no CV (Expt 4 cell D, set 1)", "Expt 4 set 1 first_charge (" + e4.d_chg.soc0_basis + ")", ...
    e4.d_chg.t, e4.d_chg.i, e4.d_chg.v, e4.d_chg.soc0, cap4.D, ref4("D"), false, false, false, false);
h = add_h(h, "H6", "drive cycle WLTP (Expt 4 cell D, set 1, 25 degC)", "Expt 4 set 1 first_discharge", ...
    e4.d_dis.t, e4.d_dis.i, e4.d_dis.v, 1.0, cap4.D, ref4("D"), false, false, false, false);
h = add_h(h, "H7", "drive cycle WLTP (Expt 4 cell E, set 1, 25 degC)", "Expt 4 set 1 first_discharge", ...
    e4.e_dis.t, e4.e_dis.i, e4.e_dis.v, 1.0, cap4.E, ref4("E"), false, false, false, false);
h = add_h(h, "H8", "drive cycle at 10 degC (Expt 4 cell B)", "Expt 4 set 1 first_discharge, 10 degC chamber", ...
    e4.b_dis.t, e4.b_dis.i, e4.b_dis.v, 1.0, cap4.B, ref4("B"), false, false, false, true);
h = add_h(h, "H9", "drive cycle at 40 degC (Expt 4 cell F)", "Expt 4 set 1 first_discharge, 40 degC chamber", ...
    e4.f_dis.t, e4.f_dis.i, e4.f_dis.v, 1.0, cap4.F, ref4("F"), false, false, false, true);
h = add_h(h, "H10", "charge 0.3C CC-CV full (Expt 4 cell D, set 1)", "Expt 4 set 1 first_full_charge (" + e4.d_fchg.soc0_basis + ")", ...
    e4.d_fchg.t, e4.d_fchg.i, e4.d_fchg.v, e4.d_fchg.soc0, cap4.D, ref4("D"), false, false, false, false);
h = add_h(h, "H11", "drive cycle WLTP to 2.5 V (Expt 4 cell D, set 1, 25 degC)", "Expt 4 set 1 first_full_discharge", ...
    e4.d_fdis.t, e4.d_fdis.i, e4.d_fdis.v, 1.0, cap4.D, ref4("D"), false, false, false, false);
h = add_h(h, "H12", "drive cycle WLTP to 2.5 V (Expt 4 cell E, set 1, 25 degC)", "Expt 4 set 1 first_full_discharge", ...
    e4.e_fdis.t, e4.e_fdis.i, e4.e_fdis.v, 1.0, cap4.E, ref4("E"), false, false, false, false);
holdouts = h;

% ---- provenance and leakage guard (before fitting, so a leak stops the run)
fit_uses = [ ...
    use_entry("fit:c10_dis (S1, S3/S4 OCV)", c10, [1, c10.n]), ...
    use_entry("fit:gitt (S2 R0, S3 RC): rest before the first onset .. record end", g25, [info25.before_idx(1), g25.n]), ...
    use_entry("fit:c10_chg (S4): 0.3C CC-CV charge segment of the GITT5 file", g5, seg.idx_range)];
ho_uses = [ ...
    use_entry("holdout:H1 " + h(1).label + ": pulse segment of the GITT5 file", g5, [k1, g5.n]), ...
    use_entry("holdout:H2 " + h(2).label, c2, [1, c2.n]), ...
    use_entry("holdout:H3 " + h(3).label, hyb, [1, hyb.n]), ...
    use_entry("holdout:H4 " + h(4).label + ": initial charge of the GITT25 file", g25, [i4(1), i4(end)]), ...
    use_entry4("holdout:H5 " + h(5).label, e4.d_chg), ...
    use_entry4("holdout:H6 " + h(6).label, e4.d_dis), ...
    use_entry4("holdout:H7 " + h(7).label, e4.e_dis), ...
    use_entry4("holdout:H8 " + h(8).label, e4.b_dis), ...
    use_entry4("holdout:H9 " + h(9).label, e4.f_dis), ...
    use_entry4("holdout:H10 " + h(10).label, e4.d_fchg), ...
    use_entry4("holdout:H11 " + h(11).label, e4.d_fdis), ...
    use_entry4("holdout:H12 " + h(12).label, e4.e_fdis)];
ref_uses = [use_entry("reference:H3 capacity (RPT1 0.1C discharge, C/10 capacity after 78 cycles)", c10_rpt1, [1, c10_rpt1.n]), ...
    use_entry("reference:H5/H6/H10/H11 capacity (Expt 4 cell D RPT0 0.1C)", rpt4.D, [1, rpt4.D.n]), ...
    use_entry("reference:H7/H12 capacity (Expt 4 cell E RPT0 0.1C)", rpt4.E, [1, rpt4.E.n]), ...
    use_entry("reference:H8 capacity (Expt 4 cell B RPT0 0.1C)", rpt4.B, [1, rpt4.B.n]), ...
    use_entry("reference:H9 capacity (Expt 4 cell F RPT0 0.1C)", rpt4.F, [1, rpt4.F.n])];
[overlaps, pairs_checked, pair_notes] = check_overlap(fit_uses, ho_uses);
assert(isempty(overlaps), "run_m50t_study: hold-out data overlaps fitting data: %s", strjoin(overlaps, "; "));
provenance = struct("dataset", "Kirkaldy et al., Battery Degradation Data, Zenodo 7235858 (CC BY 4.0)", ...
    "doi", "10.5281/zenodo.7235858", "paper_doi", "10.1021/acsaem.2c02047", ...
    "datasets", [struct("doi", "10.5281/zenodo.7235858", "use", "fitting (Expt 5 cell " + cell_id + " RPT0) and hold-outs H1-H4", ...
                        "paper_doi", "10.1021/acsaem.2c02047", "licence", "CC BY 4.0"), ...
                 struct("doi", "10.5281/zenodo.10637534", "use", "hold-outs H5-H12 (Expt 4 set 1) and their RPT0 capacity references", ...
                        "paper_doi", "10.1016/j.jpowsour.2024.234185", "licence", "CC BY 4.0")], ...
    "cell", struct("soc_range", sr, "expt", c10.source.expt, "cell", cell_id, "type", "LG M50T (GBM50T2170)"), ...
    "sign_convention", "current +charge / -discharge (A); file column mA; Expt 5 time ranges are file time (s) = t0_file + rebased t; Expt 4 time ranges are the loader's continuous time over the part files (part 1: file time)", ...
    "fitting", fit_uses, "holdouts", ho_uses, "references", ref_uses, ...
    "overlap_check", struct("pairs_checked", pairs_checked, "overlaps", string.empty(0, 1), "passed", true, ...
        "note", strjoin(pair_notes, " ")), ...
    "created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")));
write_json(fullfile(out_dir, "provenance.json"), provenance);

% ---- run the study
label = sprintf("M50T (Imperial %s cell %s, RPT0)", sr, cell_id);
study = bms_engine.ident.identification_study(data, holdouts, out_dir, Criteria = opts.Criteria, Label = label, ...
    PulseFit = opts.PulseFit);

% ---- validity envelopes, derived from the region metrics (never hand-typed)
env3 = bms_engine.ident.derive_envelope(study, "S3");
env4 = bms_engine.ident.derive_envelope(study, "S4");
write_json(fullfile(out_dir, "envelope_s3.json"), env_json(env3));
write_json(fullfile(out_dir, "envelope_s4.json"), env_json(env4));

% ---- parameters at 50 % SOC from the S3 table and plausibility checks
p3 = jsondecode(fileread(fullfile(out_dir, "m50t_s3.json")));
rc50 = struct();
rc50.r0_mohm = 1e3 * interp1(p3.soc_bp, p3.r0_ohm(:, 1), 0.5);
rc50.r1_mohm = 1e3 * interp1(p3.soc_bp, p3.r1_ohm, 0.5);
rc50.tau1_s = interp1(p3.soc_bp, p3.tau1_s, 0.5);
pf = opts.PulseFit;
pf.FitRC = true;
if ~isfield(pf, "CapacityAh")
    pf.CapacityAh = cap_c10;
end
pf_args = namedargs2cell(pf);
fp = bms_engine.ident.fit_pulses(pulses25, pf_args{:});
[~, ~, ~, s4info] = bms_engine.ident.fit_ocv(data.c10_dis, ChargeRecord = data.c10_chg);
checks = struct();
checks.v_before_first_v = info25.v_before_first;
checks.v_before_first_ok = info25.v_before_first > 4.15 && info25.v_before_first < 4.20;
checks.n_pulses_gitt25 = info25.n_pulses;
checks.n_pulses_gitt5 = info5.n_pulses;
checks.r0_range_mohm = 1e3 * [min(fp.r0_ohm), max(fp.r0_ohm)];
checks.r1_range_mohm = 1e3 * [min(fp.r1_ohm), max(fp.r1_ohm)];
checks.r1_saturated_range_mohm = 1e3 * [min(fp.r1_saturated_ohm), max(fp.r1_saturated_ohm)];
checks.sat_factor_range = [min(fp.sat_factor), max(fp.sat_factor)];
checks.tau1_range_s = [min(fp.tau1_s), max(fp.tau1_s)];
checks.tau1_at_bound = any(fp.tau1_s <= 1.1e-3 | fp.tau1_s >= 600);
checks.relax_rmse_mv_range = [min(fp.rmse_relax_mv), max(fp.rmse_relax_mv)];
checks.soc_rc_range = [min(fp.soc_rc_bp), max(fp.soc_rc_bp)];
checks.last_pulse_truncated_s = info25.duration_s(end);
checks.pulse_duration_median_s = median(info25.duration_s);
checks.charge_partial = ~s4info.charge_full;
checks.charge_fraction = s4info.charge_fraction;
checks.charge_start_v = seg.v(1);
checks.charge_end_v = seg.v_end;
checks.charge_ah = seg.ah_charged;
checks.charge_cv_cutoff_a = seg.i_cv_cutoff;
checks.h4_start_v = g25.v(i4(1));
checks.h4_end_v = g25.v(i4(end));
checks.h4_ah = ah4;
checks.h4_soc0 = soc0_h4;
checks.h4_cv_cutoff_a = seg25.i_cv_cutoff;
checks.h4_rest_s = g25.t(i4(end)) - g25.t(i4(1)) - seg25.t_cv_end_s;
checks.h4_v_rested_before = g25.v(max(i4(1) - 1, 1));       % last rest sample before the charge onset
checks.h4_rest_before_s = g25.t(max(i4(1) - 1, 1)) - g25.t(1);
p4 = jsondecode(fileread(fullfile(out_dir, "m50t_s4.json")));
checks.ocv_s3_at_h4_soc0_v = interp1(p3.soc_bp, p3.ocv_v(:, 1), soc0_h4);
checks.ocv_s4_at_h4_soc0_v = interp1(p4.soc_bp, p4.ocv_v(:, 1), soc0_h4);
checks.h5_v_start = e4.d_chg.v(1);
checks.h5_soc0 = e4.d_chg.soc0;
checks.ocv_s3_at_h5_soc0_v = interp1(p3.soc_bp, p3.ocv_v(:, 1), e4.d_chg.soc0);
checks.ocv_s4_at_h5_soc0_v = interp1(p4.soc_bp, p4.ocv_v(:, 1), e4.d_chg.soc0);
checks.s3_r1_soc0_mohm = 1e3 * p3.r1_ohm(1);
checks.s3_r1_soc005_mohm = 1e3 * p3.r1_ohm(2);
checks.capacity_c10_ah = cap_c10;
checks.capacity_rpt1_ah = cap_rpt1;
checks.capacity_fade_rpt1_pct = 100 * (cap_rpt1 / cap_c10 - 1);
checks.capacity_0p5c_ah = -trapz(c2.t, c2.i) / 3600;
checks.capacity_s4_ah = study.stages(end).capacity_ah;
for x = ["B", "D", "E", "F"]
    checks.("capacity_expt4_" + x + "_ah") = cap4.(x);
end
checks.capacity_expt4_summary_ah = struct("D", e4.d_dis.capacity_ref_ah, "E", e4.e_dis.capacity_ref_ah, ...
    "B", e4.b_dis.capacity_ref_ah, "F", e4.f_dis.capacity_ref_ah);
names4 = fieldnames(e4);
e4sum = struct([]);
for q = 1:numel(names4)
    r = e4.(names4{q});
    s = r.summary;
    e4sum = [e4sum, struct("key", string(names4{q}), "cell", string(r.source.cell), "segment", r.segment, ...
        "end_reason", r.end_reason, "soc0", r.soc0, "soc0_basis", r.soc0_basis, "duration_s", s.duration_s, ...
        "ah_net", s.ah_net, "c_rate_min", s.c_rate_min, "c_rate_max", s.c_rate_max, "v_min", s.v_min, "v_max", s.v_max, ...
        "v_start", s.v_start, "v_end", s.v_end, "temp_min_c", s.temp_min_c, "temp_max_c", s.temp_max_c, ...
        "chamber_temperature_c", r.chamber_temperature_c, "n_wltp", s.n_wltp, "capacity_ref_ah", r.capacity_ref_ah)]; %#ok<AGROW>
end
checks.expt4_records = e4sum;
write_json(fullfile(out_dir, "checks.json"), checks);

% ---- README with the citations and the result tables
write_readme(fullfile(out_dir, "README.md"), study, provenance, rc50, checks, seg, info25, info5, label, env3, env4);

% ---- plant copies of S3 and S4 with the derived validity struct
plant_files = strings(0, 1);
if opts.CopyToPlant
    if ~isfolder(opts.PlantDir)
        mkdir(opts.PlantDir);
    end
    envs = struct("s3", env3, "s4", env4);
    for st = ["s3", "s4"]
        src = fullfile(out_dir, "m50t_" + st + ".json");
        dst = fullfile(opts.PlantDir, "m50t_" + st + ".json");
        c = jsondecode(fileread(src));
        e = envs.(st);
        c.validity = struct("soc", e.soc, "current_c_rate", e.current_c_rate, "temperature_c", e.temperature_c, ...
            "basis", e.basis, "evidence", {num2cell(e.evidence)}, "empty", e.empty, "core_included", e.core_included, ...
            "derived_by", e.derived_by, "rule", e.rule);       % evidence as a cell: always a JSON array
        c.identified_from = struct("study", strrep(string(src), "\", "/"), "created_utc", study.created_utc, ...
            "dataset_doi", provenance.doi, "holdout_dataset_doi", "10.5281/zenodo.10637534", ...
            "first_stage_passing", study.first_stage_passing);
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
        fprintf("[run_m50t_study] m50t_cell_params('%s') loads: capacity %.4f Ah, %d SOC x %d T, validity SOC %.2f..%.2f, C %+.3f..%+.3f\n", ...
            st, cp.capacity_ah, n_s, n_t, cp.validity.soc, cp.validity.current_c_rate);
    end
end

out = struct("study", study, "envelopes", struct("S3", env3, "S4", env4), "capacity_c10_ah", cap_c10, ...
    "capacity_rpt1_ah", cap_rpt1, "capacity_expt4", cap4, "info25", info25, "info5", info5, ...
    "charge", rmfield(seg, ["t", "i", "v", "temp_c", "q_ah"]), "rc50", rc50, "fit_pulses", fp, "provenance", provenance, ...
    "plant_files", plant_files, "checks", checks, "out_dir", out_dir, "elapsed_s", toc(t_start));
fprintf("[run_m50t_study] done in %.1f s -> %s\n", out.elapsed_s, out_dir);
end


function h = add_h(h, id, label, record, t, i, v, soc0, cap, cap_src, cap_is_fit, primary, aged, other_temp)
x = struct("id", string(id), "label", string(label), "record", string(record), "t", t(:), "i", i(:), "v", v(:), ...
    "soc0", soc0, "capacity_ah", cap, "capacity_ref_source", string(cap_src), "capacity_ref_is_fit", cap_is_fit, ...
    "primary", primary, "aged", aged, "other_temperature", other_temp, "direction", direction_of(i));
h = [h, x];
end


function d = direction_of(i)
if all(i <= 0.05)
    d = "discharge";
elseif all(i >= -0.05)
    d = "charge";
else
    d = "mixed";
end
end


function e = use_entry(role, rec, idx)
e = struct("role", string(role), "file", string(rec.file), "sha256", string(rec.sha256), "test", string(rec.source.test), ...
    "rpt", rec.source.rpt, "idx_range", idx(:)', "t_file_range_s", rec.t0_file + [rec.t(idx(1)), rec.t(idx(2))], ...
    "t_rec_range_s", [rec.t(idx(1)), rec.t(idx(2))], "n_samples", idx(2) - idx(1) + 1);
end


function e = use_entry4(role, rec)
% Expt 4 segment: the source .mpr of the part that holds it, its sha256 and the segment range
k = rec.part;
if k > numel(rec.mpr_file)
    k = numel(rec.mpr_file);
end
e = struct("role", string(role), "file", string(rec.mpr_file(k)), "sha256", string(rec.sha256(k)), ...
    "test", "Expt 4 set " + rec.source.set + " " + rec.segment + " (derived CSV " + string(rec.file(k)) + ")", ...
    "rpt", NaN, "idx_range", rec.mpr_rows(:)', "t_file_range_s", rec.t_range(:)', ...
    "t_rec_range_s", [rec.t(1), rec.t(end)], "n_samples", rec.n);
end


function [overlaps, n_pairs, notes] = check_overlap(fits, hos)
overlaps = string.empty(0, 1);
notes = strings(0, 1);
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
        else
            gap = max(hb(1) - fa(2), fa(1) - hb(2));
            notes(end + 1, 1) = sprintf("Same file (%s..., %s): '%s' file time %.1f..%.1f s and '%s' %.1f..%.1f s are disjoint (gap %.3f s).", ...
                extractBefore(fits(a).sha256, 13), fits(a).test, fits(a).role, fa, hos(b).role, hb, gap); %#ok<AGROW>
        end
    end
end
end


function e = env_json(e)
% struct arrays as cells so that jsonencode always writes JSON arrays (also for 0 or 1 element)
for f = ["evidence", "assessed", "excluded"]
    e.(f) = num2cell(e.(f));
end
end


function write_json(file, s)
fid = fopen(file, "w", "n", "UTF-8");
assert(fid > 0, "cannot write %s", file);
fwrite(fid, jsonencode(s, "PrettyPrint", true), "char");
fclose(fid);
end


function write_readme(file, study, prov, rc50, checks, seg, info25, info5, label, env3, env4)
L = strings(0, 1);
L(end + 1) = "# Identification study: " + label;
L(end + 1) = "";
L(end + 1) = "Generated by `bms_engine.ident.run_m50t_study` on " + study.created_utc + ". Nothing in this folder is hand-edited.";
L(end + 1) = "";
L(end + 1) = "## Data citations (CC BY 4.0)";
L(end + 1) = "";
L(end + 1) = "- Fitting data and hold-outs H1-H4: Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022). Data from: ""Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes"" [data set]. Zenodo record 7235858, doi 10.5281/zenodo.7235858, licence CC BY 4.0. Paper: Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y., ""Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes"", ACS Applied Energy Materials 5 (2022) 13367-13376, doi 10.1021/acsaem.2c02047. " + ...
    sprintf("Cell: LG M50T (GBM50T2170), Expt %d (%s SoC range), cell %s, RPT0 (beginning of life); RPT1 hybrid record for H3.", prov.cell.expt, prov.cell.soc_range, prov.cell.cell);
L(end + 1) = "- Drive-cycle and charge hold-outs H5-H12 and their capacity references: Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y., data of ""Lithium-ion battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells"", Zenodo record 10637534, doi 10.5281/zenodo.10637534, licence CC BY 4.0. Paper: Journal of Power Sources 603 (2024) 234185, doi 10.1016/j.jpowsour.2024.234185. Expt 4 (WLTP drive-cycle ageing, control), ageing set 1, raw BioLogic .mpr files converted by tools/convert_mpr.py; RPT0 0.1C discharges for the capacity references.";
L(end + 1) = "";
L(end + 1) = "## Identification set (Expt 5 RPT0)";
L(end + 1) = "";
L(end + 1) = sprintf("- S0: datasheet only (5.0 Ah, 2.50-4.20 V, 25 mOhm).");
L(end + 1) = sprintf("- S1: 0.1C discharge, measured C/10 capacity %.4f Ah.", checks.capacity_c10_ah);
L(end + 1) = sprintf("- S2/S3: 25-pulse GITT (%d pulses, median pulse %.1f s, first pulse rested at %.4f V, last pulse truncated by the 2.5 V limit to %.1f s). R1 = A / (|i| (1 - exp(-Tp / tau1))) with the pulse duration Tp (saturation factor %.3f..%.3f); R1 and tau1 at the relaxation SOC (%.4f..%.4f), R0 at the onset SOC.", ...
    info25.n_pulses, checks.pulse_duration_median_s, info25.v_before_first, checks.last_pulse_truncated_s, checks.sat_factor_range, checks.soc_rc_range);
full_txt = "full";
if checks.charge_partial
    full_txt = "partial";
end
L(end + 1) = sprintf("- S4: 0.3C CC-CV charge segment of the 5-pulse GITT file: %.4f Ah (%.2f %% of the C/10 capacity, so %s by the 98 %% rule) from %.3f V (rested after the discharge to the cut-off) to the CV cut-off %.4f A, segment end rested at %.4f V; S4 capacity %.4f Ah.", ...
    seg.ah_charged, 100 * checks.charge_fraction, full_txt, seg.v(1), seg.i_cv_cutoff, seg.v_end, checks.capacity_s4_ah);
L(end + 1) = "";
L(end + 1) = "## Hold-outs (never used for fitting)";
L(end + 1) = "";
L(end + 1) = "| id | label | record | samples | duration [s] | soc0 | capacity reference | cap. check | flags |";
L(end + 1) = "|---|---|---|---|---|---|---|---|---|";
for j = 1:numel(study.holdouts)
    hh = study.holdouts(j);
    L(end + 1) = sprintf("| %s | %s | %s | %d | %.0f | %.4f | %s | %s | %s |", hh.id, hh.label, hh.record, hh.n_samples, hh.duration_s, hh.soc0, ...
        hh.capacity_ref_source, ternary(hh.capacity_ref_is_fit, "n/a (fitting capacity)", "applies"), flags_str(hh));
end
L(end + 1) = "";
L(end + 1) = sprintf("H3 keeps the BoL parameters while the cell has aged 78 cycles (C/10 capacity %.4f -> %.4f Ah, %.2f %%), so its capacity error and part of its voltage error are ageing drift, not identification error.", ...
    checks.capacity_c10_ah, checks.capacity_rpt1_ah, checks.capacity_fade_rpt1_pct);
L(end + 1) = "";
L(end + 1) = sprintf("## Results, core SOC 0.1-0.9 (criteria: RMSE <= %g mV, max |error| <= %g mV, |capacity error| <= %g %% where applicable)", ...
    study.criteria.rmse_mv, study.criteria.max_abs_mv, study.criteria.capacity_pct);
L(end + 1) = "";
L(end + 1) = "| stage | capacity [Ah] | hold-out | RMSE [mV] | max [mV] | ends [mV] | cap err [%] | pass |";
L(end + 1) = "|---|---|---|---|---|---|---|---|";
for k = 1:numel(study.stages)
    s = study.stages(k);
    for j = 1:numel(s.holdouts)
        hj = s.holdouts(j);
        L(end + 1) = sprintf("| %s | %.4f | %s | %s | %s | %.2f | %s | %s |", s.stage, s.capacity_ah, hj.id, num(hj.rmse_mv), num(hj.max_abs_mv), ...
            hj.max_error_ends_mv, cap_str(hj), pass_str(hj.pass));
    end
end
L(end + 1) = "";
L(end + 1) = "First stage passing on the primary hold-out (H1): " + first_str(study.first_stage_passing);
L(end + 1) = "";
L(end + 1) = "## Region metrics (study_regions.csv; bottom SOC < 0.1, core 0.1-0.9, top > 0.9; same thresholds per region)";
L(end + 1) = "";
L(end + 1) = "| stage | hold-out | region | samples | duration [s] | RMSE [mV] | max [mV] | C-rate min..max | pass |";
L(end + 1) = "|---|---|---|---|---|---|---|---|---|";
for k = 1:numel(study.stages)
    s = study.stages(k);
    if ~ismember(s.stage, ["S3", "S4"])
        continue
    end
    for j = 1:numel(s.holdouts)
        for g = s.holdouts(j).regions
            L(end + 1) = sprintf("| %s | %s | %s | %d | %.0f | %s | %s | %s | %s |", s.stage, s.holdouts(j).id, g.region, g.n_samples, g.duration_s, ...
                num(g.rmse_mv), num(g.max_abs_mv), crate_str(g), ternary(g.n_samples == 0, "-", pass_str(g.pass)));
        end
    end
end
L(end + 1) = "";
L(end + 1) = "## Derived validity envelopes (envelope_s3.json, envelope_s4.json; copied into engine/plant/)";
L(end + 1) = "";
for e = [env3, env4]
    L(end + 1) = sprintf("- %s: SOC %.2f..%.2f, current %+.4f..%+.4f C, %g..%g degC, empty %s, core included %s.", e.stage, e.soc, e.current_c_rate, ...
        e.temperature_c, string(e.empty), string(e.core_included));
    L(end + 1) = "  Basis: " + e.basis;
end
L(end + 1) = "";
L(end + 1) = "## Parameters at 50 % SOC (S3 table)";
L(end + 1) = "";
L(end + 1) = sprintf("R0 = %.2f mOhm, R1 = %.2f mOhm, tau1 = %.1f s. Per pulse: R0 %.1f..%.1f mOhm; R1 %.1f..%.1f mOhm (uncorrected A/|i|: %.1f..%.1f mOhm); tau1 %.1f..%.1f s; relaxation fit RMSE %.2f..%.2f mV.", ...
    rc50.r0_mohm, rc50.r1_mohm, rc50.tau1_s, checks.r0_range_mohm, checks.r1_range_mohm, checks.r1_saturated_range_mohm, checks.tau1_range_s, checks.relax_rmse_mv_range);
L(end + 1) = "";
L(end + 1) = "## Leakage guard";
L(end + 1) = "";
L(end + 1) = sprintf("provenance.json lists every (file, sha256, time range) used for fitting, for each hold-out and as a capacity reference; %d same-file fitting/hold-out pairs were checked and none overlap. %s", ...
    prov.overlap_check.pairs_checked, prov.overlap_check.note);
L(end + 1) = "";
L(end + 1) = "## Notes";
L(end + 1) = "";
L(end + 1) = "- The GITT onset sample arrives 0.23-0.30 s after the last rest sample, so the 'instantaneous' R0 includes about 0.25 s of polarisation (same sample Imperial used for its 0.1 s resistance).";
L(end + 1) = sprintf("- The 0.5C discharge (H2) delivers %.4f Ah against the C/10 capacity %.4f Ah; H1, H2 and H4 use the fitting capacity as reference, so their capacity error is not applicable.", ...
    checks.capacity_0p5c_ah, checks.capacity_c10_ah);
L(end + 1) = sprintf("- 5-pulse GITT (H1): %d pulses, first pulse rested at %.4f V.", info5.n_pulses, info5.v_before_first);
L(end + 1) = sprintf("- H4: GITT25 initial charge %.4f Ah from %.3f V to the CV cut-off %.4f A, %.0f s rest, end %.4f V; soc0 = 1 - %.4f / %.4f = %.4f (end-anchored).", ...
    checks.h4_ah, checks.h4_start_v, checks.h4_cv_cutoff_a, checks.h4_rest_s, checks.h4_end_v, checks.h4_ah, checks.capacity_c10_ah, checks.h4_soc0);
L(end + 1) = "- Expt 4 records (H5-H12): see checks.json expt4_records for duration, Ah, C-rate range, voltage range, surface temperature and end reason of each segment. The model has no thermal or temperature dependence; H8 (10 degC) and H9 (40 degC) are reported but not counted in the 25 degC envelope.";
L(end + 1) = "- The OCV table below about 5 % SOC is a pseudo-OCV taken under C/10 load (the C/10 curve reaches 2.5 V at SOC 0 while the rested cell sits near 3.0 V), which drives the bottom-region errors.";
if checks.tau1_at_bound
    L(end + 1) = "- WARNING: at least one tau1 sits at a bound of the fit (<= 1 ms or >= 600 s).";
end
L(end + 1) = "";
L(end + 1) = "Files: study.json, study.csv, study_holdouts.csv, study_regions.csv, study_overlay.png (H1), study_overlay_<j>.png (H<j>), envelope_s3.json, envelope_s4.json, checks.json, m50t_s0..s4.json, provenance.json.";
fid = fopen(file, "w", "n", "UTF-8");
fprintf(fid, "%s\n", L);
fclose(fid);
end


function s = num(x)
if isnan(x)
    s = "n/a";
else
    s = sprintf("%.2f", x);
end
end


function s = cap_str(hj)
if hj.capacity_applicable
    s = sprintf("%+.2f", hj.capacity_error_pct);
else
    s = "n/a";
end
end


function s = crate_str(g)
if g.n_samples == 0
    s = "-";
else
    s = sprintf("%+.3f..%+.3f", g.c_rate_min, g.c_rate_max);
end
end


function s = flags_str(hh)
f = strings(0, 1);
if hh.primary
    f(end + 1) = "primary";
end
if hh.aged
    f(end + 1) = "aged";
end
if hh.other_temperature
    f(end + 1) = "other_temperature";
end
f(end + 1) = hh.direction;
s = strjoin(f, ", ");
end


function s = ternary(c, a, b)
if c
    s = string(a);
else
    s = string(b);
end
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
    s = "none (no stage passes the criteria on H1)";
else
    s = string(f);
end
end
