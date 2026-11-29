function out = run_m50t_study(opts)
%RUN_M50T_STUDY Real-data identification S0..S7 of the LG M50T on one Imperial cell (RPT0).
%   out = bms_engine.ident.run_m50t_study()
%   out = bms_engine.ident.run_m50t_study(Cell = "D", OutDir = "runs/ident_m50t_cellD")
%
%   Data (full citations: bms_engine.data.citation): Kirkaldy et al., Zenodo 7235858 (CC BY
%   4.0), Expt 5 ("0-100" SoC range), cell D, beginning of life (RPT0); drive-cycle hold-outs
%   from Zenodo 10637534 Expt 4 (CC BY 4.0); Oxford Brookes hold-outs from Zenodo 23627601;
%   the rule-4 LG M50 reference from Zenodo 4032561.
%   Identification set:
%     datasheet  18.2 Wh at 3.63 V (5.0 Ah nominal; the spec gives no Ah value), 2.50-4.20 V,
%                AC impedance 25 mOhm (S0 baseline)
%     c10_dis    RPT0 0.1C discharge record (S1 OCV table and capacity)
%     gitt       RPT0 25-pulse GITT, segmented with imperial_gitt_pulses (S2 R0, S3 RC pair)
%     c10_chg    the initial 0.3C CC-CV charge of the RPT0 5-pulse GITT file (S4, rate_c = 0.3)
%   S5 (second RC pair from the whole rest of each GITT pulse) uses the same gitt record.
%   S6 (S5 + one-state OCV hysteresis, fit_hysteresis) uses c10_dis (h0 = +1: it starts at
%   SOC 1 after the CC-CV charge) and c10_chg (h0 = -1: it starts rested at 2.94 V after a
%   discharge to the cut-off) only. Every hold-out carries h0, its hysteresis state at t(1)
%   from its history, fixed here before any S6 result: +1 for records that start after a
%   charge (every discharge, H1, the Oxford profiles, and H4, whose rest before the charge
%   drifts DOWN, i.e. relaxes after a charge), -1 for the charges H5 and H10 (after a
%   discharge). checks.hysteresis_sensitivity refits S6 with the GITT25 pulse train (fitting
%   data) as a third record, for the robustness of the rate only (not shipped).
%   S7 (added 2026-11-30: the structure of S5 by the RC rule "tau_pulse" and the OCV rule
%   "rest", see identification_study) uses the records of S5 and no other: c10_dis and gitt,
%   of gitt also the rested voltage at the end of every rest and the last rest sample before
%   the first pulse (the first sample of the fitting range of that file; the rest before it
%   is hold-out H4). It has no hysteresis, so the h0 of a hold-out does not act on it.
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
%     H13..H27 Oxford Brookes laboratory records (Zenodo 23627601, bms_engine.data.oxford2026):
%         5 dynamic profiles x cells 0036, 0047, 0048 in the order of
%         bms_engine.data.oxford2026("list"), cell by cell: H13-H17 cell 0036 profiles 1-5,
%         H18-H22 cell 0047, H23-H27 cell 0048; 25 degC chamber, soc0 1 (start from rest after
%         the charge to 4.2 V), no independent capacity reference. Counted only for the cells
%         that the recorded rule-4 decision (opts.Rule4File, oxford_cell_type.json, written by
%         bms_engine.data.oxford2026_cell_type BEFORE any model was evaluated on them)
%         identifies as M50T; the others carry cell_type_uncertain and are reported only.
%   Expt 4 capacity references: the cell's Expt 4 RPT0 C/10 capacity (imperial_rpt("expt4")
%   + fit_ocv), independent of the fitting data.
%
%   Files written to OutDir: everything identification_study writes (study.json/csv,
%   study_holdouts.csv, study_regions.csv, study_bins.csv, overlays, m50t_s<k>.json),
%   envelope_s<k>.json (derive_envelope: the legacy union box, kept for reference),
%   validity_maps.json (a JSON object {maps: [derive_validity_map of every stage, rule
%   "strict-per-bin v2"], rule4_sensitivity}), shipped_stage.json (select_shipped_stage,
%   rule 3, plus rule4_sensitivity), oxford_cell_type.json (a byte copy of the recorded rule-4
%   decision opts.Rule4File, never rewritten), provenance.json (every file, sha256 and time
%   range used for fitting, for each hold-out and as a reference; overlap check), checks.json,
%   README.md.
%   opts.Rule4File: the recorded rule-4 decision, default
%   runs/ident_m50t_cellD/oxford_cell_type.json whatever OutDir is. It is read, never
%   rewritten; only when it does not exist is the decision computed from the data (no model
%   involved, bms_engine.data.oxford2026_cell_type) and written there.
%   rule4_sensitivity: the maps and the rule-3 decision recomputed with the same
%   derive_validity_map / select_shipped_stage for three counted sets that differ only in the
%   Oxford Brookes cells ("as_decided" = the recorded decision, "no_oxford_counted",
%   "all_oxford_counted"); everything else unchanged. It is reported next to the decision and
%   never changes it (the counted flags and the shipped stage come from the recorded decision).
%   With CopyToPlant, every identified stage S1..S7 is written to <PlantDir>/m50t_<stage>.json
%   (plant file contract v2) with the DERIVED validity map (never hand-typed) and
%   validity.legacy_union_box, <PlantDir>/shipped_stage.json (a byte copy of the one in OutDir)
%   is written, and every plant file is checked to load.
%   What the files of S1..S6 keep from before S7 existed, so that adding S7 did not change one
%   byte of them (run records name a plant file by its SHA-256): identified_from.shipped_stage
%   of m50t_s1..s6.json is the rule-3 decision AMONG S1..S6 (computed here by
%   select_shipped_stage on those six maps); the decision among all stages is the one of
%   shipped_stage.json and of identified_from.shipped_stage of m50t_s7.json, whose
%   identified_from.note says so. In the same way identified_from.first_stage_passing of
%   m50t_s1..s6.json is the first stage that meets the criteria on H1 among S0..S6, and that
%   of m50t_s7.json is study.first_stage_passing (the first among all stages). The two differ
%   only when no stage of S0..S6 meets the criteria on H1 and S7 does; then the files of
%   S1..S6 name "" and the file of S7 names "S7" (its note speaks of shipped_stage only).
%   When S7 is not built (identification_study skips it with a reason when a check of
%   rule_params stops on the data), the stages S1..S6 are all the plant stages: rule 3 is
%   decided among them and their files are written as before S7 existed; a file m50t_s7.json
%   of an earlier run in PlantDir is not removed. The role texts of the data ("fitting data
%   of S1-S6" in source, "fit:gitt (S2 R0, S3 RC, S5 two RC)" in identified_from.inputs) are
%   left as they were for the same reason; S7 uses the same records, as its own source text
%   says.
%   Plant files are deterministic: they
%   hold no wall-clock time and no machine-dependent path (identified_from names the generator,
%   its options, the default study folder runs/ident_m50t_cellD, the SHA-256 of every input
%   data file and the content of the rule-4 decision: criterion version, counted and
%   uncertain cells), so a regeneration from unchanged code and data gives byte-identical
%   plant files whatever OutDir / PlantDir are; the creation time stays in the OutDir files
%   (study.json, provenance.json, README.md).
%
%   opts.PulseFit (fit_pulses options), IncludeOxford = false and CopyToPlant = false are for
%   sensitivity runs.
%   opts.DataOnly = true (default false) returns the identification set and the hold-outs
%   WITHOUT running the study: out = struct with data and holdouts (exactly what
%   identification_study is called with), fitting / holdout_records / references (the
%   provenance entries: role, file, SHA-256, sample and time range of every record), cell,
%   soc_range, capacity_c10_ah and elapsed_s. The records are loaded and the leakage guard is
%   run as in a full run; nothing is written (OutDir is not created and gets no copy of the
%   rule-4 decision; only a MISSING rule-4 decision is computed and recorded at Rule4File, as a
%   full run does). For evaluations that build parameters from the same fitting records and
%   score them on the same hold-outs (bms_engine.ident.run_rule_candidates).
%
%   out: study, envelopes, maps, shipped, oxford_cell_type, capacity_c10_ah, capacity_rpt1_ah,
%   capacity_expt4, info25, info5, charge, rc50, fit_pulses, provenance, plant_files, checks,
%   out_dir, elapsed_s.

arguments
    opts.SocRange (1, 1) string = "0-100"
    opts.Cell (1, 1) string = "D"
    opts.OutDir (1, 1) string = fullfile(bms_engine.repo_root(), "runs", "ident_m50t_cellD")
    opts.PlantDir (1, 1) string = fullfile(bms_engine.repo_root(), "engine", "plant")
    opts.CopyToPlant (1, 1) logical = true
    opts.Criteria struct = struct("rmse_mv", 20, "max_abs_mv", 50, "capacity_pct", 3)
    opts.PulseFit struct = struct()
    opts.IncludeOxford (1, 1) logical = true
    opts.Rule4File (1, 1) string = fullfile(bms_engine.repo_root(), "runs", "ident_m50t_cellD", "oxford_cell_type.json")
    opts.DataOnly (1, 1) logical = false
end

t_start = tic;
out_dir = opts.OutDir;
if ~opts.DataOnly && ~isfolder(out_dir)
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
data.c10_dis = struct("t", c10.t, "i", c10.i, "v", c10.v, "h0", 1, ...
    "h0_basis", sprintf("+1: the C/10 discharge starts at SOC 1 right after the CC-CV charge (first sample %.4f V at %.3f A)", c10.v(1), c10.i(1)));
data.gitt = pulses25;
data.gitt_capacity_ah = cap_c10;
k_pre5 = seg.idx_range(1) - 1;
data.c10_chg = struct("t", seg.t, "i", seg.i, "v", seg.v, "rate_c", 0.3, "h0", -1, ...
    "h0_basis", sprintf("-1: the charge starts rested at %.4f V after a discharge to the cut-off", g5.v(max(k_pre5, 1))));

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
% ---- Oxford Brookes hold-outs H13.. (rule 4): the cell-type decision was taken from the data
% BEFORE any model was evaluated on these records and is read from its record (opts.Rule4File,
% never rewritten); it is computed only when the record does not exist. OutDir gets a byte
% copy of the decision it used.
ox = struct("recs", struct([]), "decision", struct());
if opts.IncludeOxford
    ox_rec = opts.Rule4File;
    if isfile(ox_rec)
        ox.decision = jsondecode(fileread(ox_rec));
        fprintf("[run_m50t_study] rule-4 decision read from %s (created %s)\n", ox_rec, ox.decision.created_utc);
    else
        fprintf("[run_m50t_study] rule-4 decision missing: computing it from the data (no model involved) -> %s\n", ox_rec);
        % the decision reads the same 15 records: a missing member stops here (Extract = false,
        % with the pointer to tools/get_data.py), so the data root (read-only input) is never written
        ids0 = bms_engine.data.oxford2026("list");
        for q = 1:height(ids0)
            bms_engine.data.oxford2026(ids0.profile_id(q), ids0.cell_id(q), Extract = false, Hash = false);
        end
        bms_engine.data.oxford2026_cell_type(OutFile = ox_rec);
        ox.decision = jsondecode(fileread(ox_rec));
    end
    ox_file = fullfile(out_dir, "oxford_cell_type.json");
    if ~opts.DataOnly && ~same_path(ox_rec, ox_file)
        copyfile(ox_rec, ox_file);
    end
    dcells = ox.decision.cells;
    if iscell(dcells)
        dcells = [dcells{:}];
    end
    ids = bms_engine.data.oxford2026("list");
    for q = 1:height(ids)
        % Extract = false: the data root is read-only input; tools/get_data.py extracts the members
        r = bms_engine.data.oxford2026(ids.profile_id(q), ids.cell_id(q), Extract = false);
        kc = find(string({dcells.cell_id}) == r.cell_id, 1);
        assert(~isempty(kc), "run_m50t_study: cell %s missing in the rule-4 decision", r.cell_id);
        uncertain = logical(dcells(kc).cell_type_uncertain);
        hid = sprintf("H%d", 12 + q);
        lbl = sprintf("Oxford %s (cell %s, 25 degC)", r.experiment_label, r.cell_id);
        if uncertain
            lbl = lbl + " [cell_type_uncertain]";
        end
        h = add_h(h, hid, lbl, "Zenodo 23627601 " + r.member, r.t, r.i, r.v, r.soc0, NaN, ...
            "none: no C/10 capacity is published for these cells", false, false, false, false);
        h(end).cell_type_uncertain = uncertain;
        ox.recs = [ox.recs, struct("id", string(hid), "profile_id", r.profile_id, "cell_id", r.cell_id, "file", r.file, ...
            "member", r.member, "sha256", r.sha256, "n", r.n, "duration_s", r.duration_s, "soc0", r.soc0, "soc0_basis", r.soc0_basis, ...
            "q_delivered_ah", r.q_delivered_ah, "cell_type_uncertain", uncertain)]; %#ok<AGROW>
    end
    fprintf("[run_m50t_study] %d Oxford hold-outs added (H13..H%d), counted cells by rule 4: %s\n", numel(ox.recs), 12 + numel(ox.recs), ...
        strjoin(string(ox.decision.counted_cells), ", "));
end
% ---- hysteresis start state of every hold-out (history; fixed before any S6 result)
k_pre4 = i4(1) - 1;
drift4_mv = 1e3 * (g25.v(max(k_pre4, 1)) - g25.v(1));
for j = 1:numel(h)
    if h(j).direction == "charge"
        h(j).h0 = -1;
        h(j).h0_basis = "-1: a charge that follows a discharge";
    else
        h(j).h0 = 1;
        h(j).h0_basis = "+1: starts after the CC-CV charge to 4.2 V (full, rested)";
    end
end
h(4).h0 = 1;
h(4).h0_basis = sprintf("+1: the GITT25 file starts resting at %.4f V and the voltage drifts %+.2f mV over the %.0f s before the charge onset (relaxing DOWN, so the previous step was a charge)", ...
    g25.v(1), drift4_mv, g25.t(max(k_pre4, 1)) - g25.t(1));
holdouts = h;

% ---- provenance and leakage guard (before fitting, so a leak stops the run)
% The role texts below are part of the bytes of every plant file (identified_from.inputs), so
% they stay as they were when the stages ended at S6. S7 uses c10_dis (the curve of its OCV
% table) and gitt (two RC pairs; the rested voltage at the end of every rest and the last
% rest sample before the first onset, which is the first sample of the range named here).
fit_uses = [ ...
    use_entry("fit:c10_dis (S1, S3/S4/S5 OCV, S6 OCV + hysteresis)", c10, [1, c10.n]), ...
    use_entry("fit:gitt (S2 R0, S3 RC, S5 two RC): rest before the first onset .. record end", g25, [info25.before_idx(1), g25.n]), ...
    use_entry("fit:c10_chg (S4, S6 hysteresis): 0.3C CC-CV charge segment of the GITT5 file", g5, seg.idx_range)];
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
for q = 1:numel(ox.recs)
    o = ox.recs(q);
    ho_uses = [ho_uses, struct("role", "holdout:" + o.id + " " + h(12 + q).label, "file", o.file, "sha256", o.sha256, ...
        "test", "Oxford Brookes " + o.profile_id + " cell " + o.cell_id + " (" + o.member + ")", "rpt", NaN, ...
        "idx_range", [1, o.n], "t_file_range_s", [0, o.duration_s], "t_rec_range_s", [0, o.duration_s], "n_samples", o.n)]; %#ok<AGROW>
end
ref_uses = [use_entry("reference:H3 capacity (RPT1 0.1C discharge, C/10 capacity after 78 cycles)", c10_rpt1, [1, c10_rpt1.n]), ...
    use_entry("reference:H5/H6/H10/H11 capacity (Expt 4 cell D RPT0 0.1C)", rpt4.D, [1, rpt4.D.n]), ...
    use_entry("reference:H7/H12 capacity (Expt 4 cell E RPT0 0.1C)", rpt4.E, [1, rpt4.E.n]), ...
    use_entry("reference:H8 capacity (Expt 4 cell B RPT0 0.1C)", rpt4.B, [1, rpt4.B.n]), ...
    use_entry("reference:H9 capacity (Expt 4 cell F RPT0 0.1C)", rpt4.F, [1, rpt4.F.n])];
[overlaps, pairs_checked, pair_notes] = check_overlap(fit_uses, ho_uses);
assert(isempty(overlaps), "run_m50t_study: hold-out data overlaps fitting data: %s", strjoin(overlaps, "; "));
if opts.DataOnly
    % the identification set and the hold-outs as identification_study gets them; nothing written
    out = struct("data", data, "holdouts", holdouts, "fitting", fit_uses, "holdout_records", ho_uses, "references", ref_uses, ...
        "cell", cell_id, "soc_range", sr, "capacity_c10_ah", cap_c10, "elapsed_s", toc(t_start));
    fprintf("[run_m50t_study] DataOnly: identification set and %d hold-outs returned, the study was not run (%.1f s)\n", numel(holdouts), out.elapsed_s);
    return
end
n_ox_expected = numel(ox.recs);
roles = dataset_roles(cell_id, n_ox_expected);
datasets = [struct("doi", "10.5281/zenodo.7235858", "use", "fitting (Expt 5 cell " + cell_id + " RPT0) and hold-outs H1-H4", ...
                   "paper_doi", "10.1021/acsaem.2c02047", "licence", "CC BY 4.0", ...
                   "citation", bms_engine.data.citation("7235858", roles.r7235858)), ...
            struct("doi", "10.5281/zenodo.10637534", "use", "hold-outs H5-H12 (Expt 4 set 1) and their RPT0 capacity references; rule-4 M50T references", ...
                   "paper_doi", "10.1016/j.jpowsour.2024.234185", "licence", "CC BY 4.0", ...
                   "citation", bms_engine.data.citation("10637534", roles.r10637534))];
if opts.IncludeOxford
    datasets = [datasets, struct("doi", "10.5281/zenodo.23627601", "use", sprintf("hold-outs H13-H%d (Oxford Brookes laboratory profiles, 3 cells x 5 profiles)", 12 + numel(ox.recs)), ...
                   "paper_doi", "", "licence", "CC BY 4.0", "citation", bms_engine.data.citation("23627601", roles.r23627601)), ...
                struct("doi", "10.5281/zenodo.4032561", "use", "rule-4 LG M50 reference (C/10 capacity, rested voltage) for the Oxford cell-type decision only", ...
                   "paper_doi", "10.1149/1945-7111/ab9050", "licence", "CC BY 4.0", "citation", bms_engine.data.citation("4032561", roles.r4032561))];
end
provenance = struct("dataset", bms_engine.data.citation("7235858"), ...
    "doi", "10.5281/zenodo.7235858", "paper_doi", "10.1021/acsaem.2c02047", ...
    "datasets", datasets, "citation", citation_text(opts.IncludeOxford, cell_id, n_ox_expected), ...
    "cell", struct("soc_range", sr, "expt", c10.source.expt, "cell", cell_id, "type", "LG M50T (GBM50T2170)"), ...
    "sign_convention", "current +charge / -discharge (A); file column mA; Expt 5 time ranges are file time (s) = t0_file + rebased t; Expt 4 time ranges are the loader's continuous time over the part files (part 1: file time); Oxford: profile time from 0 s, current as published (negative = discharge, the same convention)", ...
    "fitting", fit_uses, "holdouts", ho_uses, "references", ref_uses, ...
    "overlap_check", struct("pairs_checked", pairs_checked, "overlaps", string.empty(0, 1), "passed", true, ...
        "note", strjoin(pair_notes, " ")), ...
    "created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")));
write_json(fullfile(out_dir, "provenance.json"), provenance);

% ---- run the study
label = sprintf("M50T (Imperial %s cell %s, RPT0)", sr, cell_id);
source = citation_text(opts.IncludeOxford, cell_id, n_ox_expected);
study = bms_engine.ident.identification_study(data, holdouts, out_dir, Criteria = opts.Criteria, Label = label, ...
    PulseFit = opts.PulseFit, Source = source);
stage_names = string({study.stages.stage});

% ---- validity: strict per-bin maps (rule 2) of every stage, legacy union boxes, shipped stage (rule 3)
maps = struct([]);
envs = struct();
for st = stage_names
    vm = bms_engine.ident.derive_validity_map(study, st);
    maps = [maps, vm]; %#ok<AGROW>
    envs.(st) = bms_engine.ident.derive_envelope(study, st);
    write_json(fullfile(out_dir, "envelope_" + lower(st) + ".json"), env_json(envs.(st)));
end
h1_pass = stage_names([study.stages.pass]);
plant_stages = stage_names(stage_names ~= "S0");          % S0 is built by m50t_cell_params (no envelope)
shipped = bms_engine.ident.select_shipped_stage(maps(ismember(stage_names, plant_stages)), h1_pass(ismember(h1_pass, plant_stages)));
fprintf("[run_m50t_study] shipped stage (rule 3): %s (%s)\n", shipped.stage, shipped.basis);
% the rule-3 decision among S1..S6 only: what identified_from.shipped_stage of those six plant
% files names, so that a later stage does not change their bytes (see the help text). It is
% the decision itself as long as no later stage exists. Likewise the first stage that meets
% the criteria on H1 among S0..S6: identified_from.first_stage_passing of those files.
base_stages = plant_stages(ismember(plant_stages, "S" + (1:6)));
shipped_base = shipped;
first_pass_base = study.first_stage_passing;
if ~isempty(base_stages) && numel(base_stages) < numel(plant_stages)
    shipped_base = bms_engine.ident.select_shipped_stage(maps(ismember(stage_names, base_stages)), h1_pass(ismember(h1_pass, base_stages)));
    fprintf("[run_m50t_study] rule 3 among %s..%s only (recorded in the plant files of these stages): %s\n", base_stages(1), base_stages(end), shipped_base.stage);
    pass_base = h1_pass(ismember(h1_pass, ["S0", base_stages]));      % in the order of the stages
    first_pass_base = "";
    if ~isempty(pass_base)
        first_pass_base = pass_base(1);
    end
end
% rule-4 sensitivity: reported next to the recorded decision, never used for it
sens = rule4_sensitivity(study, ox, stage_names, plant_stages, h1_pass, maps, shipped);
for q = 1:numel(sens.cases)
    cq = sens.cases{q};
    fprintf("[run_m50t_study] rule-4 sensitivity %-18s Oxford counted [%s]: shipped %s (empty %d), coverage %s\n", cq.("case"), ...
        strjoin(string(cq.oxford_counted), " "), cq.shipped_stage, cq.empty, cov_text(cq.coverage));
end
write_json(fullfile(out_dir, "validity_maps.json"), struct("maps", {arrayfun(@map_json, maps, "UniformOutput", false)}, "rule4_sensitivity", sens));
write_shipped(fullfile(out_dir, "shipped_stage.json"), shipped, sens);

% ---- parameters at 50 % SOC from the S3 / S5 tables and plausibility checks
p3 = jsondecode(fileread(fullfile(out_dir, "m50t_s3.json")));
rc50 = struct();
rc50.r0_mohm = 1e3 * interp1(p3.soc_bp, p3.r0_ohm(:, 1), 0.5);
rc50.r1_mohm = 1e3 * interp1(p3.soc_bp, p3.r1_ohm, 0.5);
rc50.tau1_s = interp1(p3.soc_bp, p3.tau1_s, 0.5);
has_s5 = isfile(fullfile(out_dir, "m50t_s5.json")) && any(stage_names == "S5");
if has_s5
    p5 = jsondecode(fileread(fullfile(out_dir, "m50t_s5.json")));
    rc50.s5_r1_mohm = 1e3 * interp1(p5.soc_bp, p5.r_rc_ohm(1, :), 0.5);
    rc50.s5_r2_mohm = 1e3 * interp1(p5.soc_bp, p5.r_rc_ohm(2, :), 0.5);
    rc50.s5_tau1_s = interp1(p5.soc_bp, p5.tau_rc_s(1, :), 0.5);
    rc50.s5_tau2_s = interp1(p5.soc_bp, p5.tau_rc_s(2, :), 0.5);
end
pf = opts.PulseFit;
pf.FitRC = true;
if ~isfield(pf, "CapacityAh")
    pf.CapacityAh = cap_c10;
end
pf_args = namedargs2cell(pf);
fp = bms_engine.ident.fit_pulses(pulses25, pf_args{:});
u = fp.rc_used;
[~, ~, ~, s4info] = bms_engine.ident.fit_ocv(data.c10_dis, ChargeRecord = data.c10_chg);
checks = struct();
checks.v_before_first_v = info25.v_before_first;
checks.v_before_first_ok = info25.v_before_first > 4.15 && info25.v_before_first < 4.20;
checks.n_pulses_gitt25 = info25.n_pulses;
checks.n_pulses_gitt5 = info5.n_pulses;
checks.n_pulses_rc_excluded = fp.n_rc_excluded;
checks.pulse_duration_nominal_s = fp.nominal_duration_s;
checks.soc_rc_lowest_used = fp.soc_rc_lowest_used;
checks.r0_range_mohm = 1e3 * [min(fp.r0_ohm), max(fp.r0_ohm)];
checks.r1_range_mohm = 1e3 * [min(fp.r1_ohm(u)), max(fp.r1_ohm(u))];
checks.r1_saturated_range_mohm = 1e3 * [min(fp.r1_saturated_ohm(u)), max(fp.r1_saturated_ohm(u))];
checks.sat_factor_range = [min(fp.sat_factor(u)), max(fp.sat_factor(u))];
checks.tau1_range_s = [min(fp.tau1_s(u)), max(fp.tau1_s(u))];
checks.tau1_at_bound = any(fp.tau1_s(u) <= 1.1e-3 | fp.tau1_s(u) >= 600);
checks.relax_rmse_mv_range = [min(fp.rmse_relax_mv(u)), max(fp.rmse_relax_mv(u))];
checks.soc_rc_range = [min(fp.soc_rc_bp(u)), max(fp.soc_rc_bp(u))];
if fp.two_rc.fitted
    tw = fp.two_rc;
    checks.two_rc_r1_range_mohm = 1e3 * [min(tw.r_ohm(1, u)), max(tw.r_ohm(1, u))];
    checks.two_rc_r2_range_mohm = 1e3 * [min(tw.r_ohm(2, u)), max(tw.r_ohm(2, u))];
    checks.two_rc_tau1_range_s = [min(tw.tau_s(1, u)), max(tw.tau_s(1, u))];
    checks.two_rc_tau2_range_s = [min(tw.tau_s(2, u)), max(tw.tau_s(2, u))];
    checks.two_rc_sat_factor2_range = [min(tw.sat_factor(2, u)), max(tw.sat_factor(2, u))];
    checks.two_rc_relax_rmse_mv_range = [min(tw.rmse_relax_mv(u)), max(tw.rmse_relax_mv(u))];
    checks.two_rc_tau2_at_window = any(tw.tau_s(2, u) >= 0.5 * tw.relax_window_s);
end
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
checks.s3_r1_soc005_mohm = 1e3 * interp1(p3.soc_bp, p3.r1_ohm, 0.05);
checks.capacity_c10_ah = cap_c10;
checks.capacity_rpt1_ah = cap_rpt1;
checks.capacity_fade_rpt1_pct = 100 * (cap_rpt1 / cap_c10 - 1);
checks.capacity_0p5c_ah = -trapz(c2.t, c2.i) / 3600;
checks.capacity_s4_ah = study.stages(stage_names == "S4").capacity_ah;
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
if ~isempty(ox.recs)
    checks.oxford_records = ox.recs;
    checks.oxford_counted_cells = string(ox.decision.counted_cells);
end
if isfield(study, "hysteresis") && isfield(study.hysteresis, "rate")
    hs = study.hysteresis;
    checks.hysteresis_rate = hs.rate;
    checks.hysteresis_transition_soc_95 = hs.transition_soc_95;
    checks.hysteresis_max_knots_soc = hs.max_knots_soc;
    checks.hysteresis_max_knots_mv = 1e3 * hs.max_knots_v;
    checks.hysteresis_max_at_050_mv = 1e3 * interp1(hs.max_knots_soc, hs.max_knots_v, 0.5);
    checks.hysteresis_fit_records = hs.records;
    checks.hysteresis_ocv_increasing = hs.ocv_increasing;
    checks.h4_rest_drift_mv = drift4_mv;
    % sensitivity (not shipped): the same fit with the GITT25 pulse train (fitting data, h0 = +1
    % after the initial CC-CV charge) as a third record
    p5s = jsondecode(fileread(fullfile(out_dir, "m50t_s5.json")));
    p5s = struct("capacity_ah", p5s.capacity_ah, "soc_bp", p5s.soc_bp(:)', "r0_ohm", p5s.r0_ohm(:, 1)', "ocv_v", p5s.ocv_v(:, 1)', ...
        "n_rc", p5s.n_rc, "r_rc_ohm", reshape(p5s.r_rc_ohm, [], numel(p5s.soc_bp)), "tau_rc_s", reshape(p5s.tau_rc_s, [], numel(p5s.soc_bp)));
    ah_s = sum(seg.i(1:end - 1) .* diff(seg.t)) / 3600;
    kg = info25.before_idx(1):g25.n;
    rs = struct("t", {c10.t, seg.t, g25.t(kg) - g25.t(kg(1))}, "i", {c10.i, seg.i, g25.i(kg)}, "v", {c10.v, seg.v, g25.v(kg)}, ...
        "soc0", {1, 1 - ah_s / p5s.capacity_ah, 1}, "h0", {1, -1, 1}, "label", {"C/10 discharge", "0.3C CC-CV charge", "GITT25 pulse train"});
    hsens = bms_engine.ident.fit_hysteresis(p5s, rs);
    checks.hysteresis_sensitivity = struct("records", "C/10 discharge + 0.3C CC-CV charge + GITT25 pulse train (all fitting data)", ...
        "rate", hsens.rate, "transition_soc_95", hsens.transition_soc_95, "max_knots_mv", 1e3 * hsens.max_knots_v, ...
        "records_fit", hsens.records, "note", "robustness of the rate only; the shipped S6 uses the C/10 discharge and the 0.3C charge");
end
% ---- S7: what it was built from (study.s7) and its tables at 50 % SOC
has_s7 = any(stage_names == "S7") && isfield(study, "s7") && isfield(study.s7, "stage") && isfile(fullfile(out_dir, "m50t_s7.json"));
if has_s7
    q7 = study.s7;
    u7 = logical(q7.used);
    p7 = jsondecode(fileread(fullfile(out_dir, "m50t_s7.json")));
    rc50.s7_r1_mohm = 1e3 * interp1(p7.soc_bp, p7.r_rc_ohm(1, :), 0.5);
    rc50.s7_r2_mohm = 1e3 * interp1(p7.soc_bp, p7.r_rc_ohm(2, :), 0.5);
    rc50.s7_tau1_s = interp1(p7.soc_bp, p7.tau_rc_s(1, :), 0.5);
    rc50.s7_tau2_s = interp1(p7.soc_bp, p7.tau_rc_s(2, :), 0.5);
    checks.s7_rc_rule = q7.rc_rule;
    checks.s7_ocv_rule = q7.ocv_rule;
    checks.s7_n_pulses_used = q7.n_used;
    checks.s7_pulse_duration_range_s = [min(q7.duration_s(u7)), max(q7.duration_s(u7))];
    checks.s7_n_tau2_at_pulse = q7.n_tau2_at_pulse;
    checks.s7_tau2_within_pulse = all(q7.tau_s(2, u7) <= q7.duration_s(u7) * (1 + 1e-12));
    checks.s7_r1_range_mohm = 1e3 * q7.r1_range_ohm;
    checks.s7_r2_range_mohm = 1e3 * q7.r2_range_ohm;
    checks.s7_tau1_range_s = q7.tau1_range_s;
    checks.s7_tau2_range_s = q7.tau2_range_s;
    checks.s7_sat_factor2_range = q7.sat_factor2_range;
    checks.s7_relax_rmse_mv_range = q7.relax_rmse_range_mv;
    checks.s7_n_anchors = q7.n_anchors;
    checks.s7_anchor_at_soc1 = any(startsWith(string(q7.anchors.kind), "last rest sample before the first pulse"));
    checks.s7_anchor_soc_range = [min(q7.anchors.soc), max(q7.anchors.soc)];
    checks.s7_d_range_mv = 1e3 * q7.d_range_v;
    checks.s7_d_at_highest_anchor_mv = 1e3 * q7.anchors.d_v(end);
    checks.s7_d_at_lowest_anchor_mv = 1e3 * q7.anchors.d_v(1);
    checks.s7_ocv_monotone = logical(q7.ocv_monotone);
    checks.s7_ocv_soc0_v = p7.ocv_v(1, 1);
    checks.s7_ocv_soc1_v = p7.ocv_v(end, 1);
    checks.s7_tables = q7.tables;
    if has_s5
        % the OCV table of S7 against the one of S5 (the same curve, another correction)
        d75 = 1e3 * (p7.ocv_v(:, 1) - p5.ocv_v(:, 1));
        checks.s7_ocv_minus_s5_mv_range = [min(d75), max(d75)];
        checks.s7_ocv_minus_s5_at_soc1_mv = d75(end);
    end
end
checks.shipped_stage = shipped.stage;
checks.shipped_stage_among_s1_s6 = shipped_base.stage;
checks.coverage_by_stage = shipped.coverage_by_stage;
write_json(fullfile(out_dir, "checks.json"), checks);

% ---- README with the citations and the result tables
write_readme(fullfile(out_dir, "README.md"), study, provenance, rc50, checks, seg, info25, info5, label, envs, maps, shipped, ox, sens);

% ---- plant files v2 of every identified stage with the derived validity map
plant_files = strings(0, 1);
if opts.CopyToPlant
    if ~isfolder(opts.PlantDir)
        mkdir(opts.PlantDir);
    end
    idf = plant_identity(opts, cell_id, provenance, datasets, study, shipped, ox);
    for st = plant_stages
        src = fullfile(out_dir, "m50t_" + lower(st) + ".json");
        dst = fullfile(opts.PlantDir, "m50t_" + lower(st) + ".json");
        c = jsondecode(fileread(src));
        c = restore_rc_shape(c);
        vm = maps(stage_names == st);
        e = envs.(st);
        c.validity = validity_struct(vm, e);
        idf.study_file = "m50t_" + lower(st) + ".json";
        idf_st = idf;
        if ismember(st, base_stages)
            % the files of S1..S6 name the rule-3 decision among S1..S6 and the first stage
            % passing H1 among S0..S6, as before S7 existed
            idf_st.shipped_stage = shipped_base.stage;
            idf_st.first_stage_passing = first_pass_base;
        elseif ~isempty(base_stages)
            idf_st.note = idf.note + " shipped_stage in this file is the rule-3 decision among all stages (" + plant_stages(1) + ".." + plant_stages(end) + ...
                "), the one of shipped_stage.json; the files of " + base_stages(1) + ".." + base_stages(end) + ...
                " name the rule-3 decision among those stages only (" + shipped_base.stage + "), as before " + st + " was added, so that adding it did not change their bytes.";
        end
        c.identified_from = idf_st;   % deterministic: no creation time, no OutDir / machine path
        write_json(dst, c);
        plant_files(end + 1, 1) = string(strrep(char(dst), "\", "/")); %#ok<AGROW>
    end
    copyfile(fullfile(out_dir, "shipped_stage.json"), fullfile(opts.PlantDir, "shipped_stage.json"));
    plant_files(end + 1, 1) = string(strrep(char(fullfile(opts.PlantDir, "shipped_stage.json")), "\", "/"));
    for st = plant_stages
        c = jsondecode(fileread(fullfile(opts.PlantDir, "m50t_" + lower(st) + ".json")));
        for f = ["stage", "source", "capacity_ah", "soc_bp", "temp_bp_k", "ocv_v", "r0_ohm", "n_rc", "r_rc_ohm", "tau_rc_s", "has_rc", "v_range_v", "notes", "identified_from", "validity"]
            assert(isfield(c, f), "run_m50t_study: plant file %s lacks field %s", st, f);
        end
        for f = ["map", "rule", "basis", "empty", "legacy_union_box"]
            assert(isfield(c.validity, f), "run_m50t_study: plant file %s validity lacks %s", st, f);
        end
        assert(startsWith(string(c.validity.rule), "strict-per-bin"), "run_m50t_study: %s validity rule", st);
        n_s = numel(c.soc_bp);
        n_t = numel(c.temp_bp_k);
        assert(isequal(size(c.ocv_v), [n_s, n_t]) && isequal(size(c.r0_ohm), [n_s, n_t]), "run_m50t_study: %s tables are not N x M", st);
        % Simscape Battery needs strictly increasing breakpoints (no duplicated 25 C column)
        assert(n_t >= 2 && all(diff(c.soc_bp) > 0) && all(diff(c.temp_bp_k) > 0), "run_m50t_study: %s breakpoints not strictly increasing", st);
        assert(all(c.r0_ohm(:) > 0), "run_m50t_study: %s R0 not positive", st);
        assert(all(diff(c.ocv_v, 1, 1) > 0, "all"), "run_m50t_study: %s OCV not strictly increasing in SOC", st);
        assert(numel(c.v_range_v) == 2 && isfinite(c.v_range_v(1)), "run_m50t_study: %s v_range_v", st);
        if c.n_rc >= 1
            R = reshape(c.r_rc_ohm, [], n_s);
            T = reshape(c.tau_rc_s, [], n_s);
            assert(size(R, 1) == c.n_rc && isequal(size(T), size(R)), "run_m50t_study: %s RC tables are not n_rc x N", st);
            assert(all(R(:) >= 0) && all(R(1, :) > 0) && all(T(:) > 0), "run_m50t_study: %s RC values not positive", st);
            assert(c.has_rc && numel(c.r1_ohm) == n_s && numel(c.tau1_s) == n_s, "run_m50t_study: %s r1_ohm / tau1_s missing", st);
        end
        if isfield(c, "hysteresis")
            hy = c.hysteresis;
            assert(string(hy.model) == "oneStateModel" && all(hy.max_v(:) >= 0) && all(hy.instantaneous_v(:) == 0) && all(hy.rate(:) > 0) && abs(hy.initial_state) <= 1, ...
                "run_m50t_study: %s hysteresis (oneStateModel, max_v >= 0, instantaneous_v 0, rate > 0, |initial_state| <= 1)", st);
        end
        [v_chk, ~] = bms_engine.ident.ecm_simulate(c, [0; 1; 2], [0; -1; -1], 0.5);
        assert(all(isfinite(v_chk)), "run_m50t_study: %s does not simulate", st);
        try
            cp = bms_engine.m50t_cell_params(st, File = fullfile(opts.PlantDir, "m50t_" + lower(st) + ".json"));
            load_note = sprintf("m50t_cell_params loads (capacity %.4f Ah)", cp.capacity_ah);
        catch err
            load_note = "m50t_cell_params does not load it yet: " + string(err.message);
        end
        fprintf("[run_m50t_study] plant %s: %d SOC x %d T, n_rc %d, map %d bins (coverage %.4f, empty %d); %s\n", ...
            st, n_s, n_t, c.n_rc, numel(maps(stage_names == st).map), maps(stage_names == st).coverage, c.validity.empty, load_note);
    end
end

out = struct("study", study, "envelopes", envs, "maps", maps, "shipped", shipped, "oxford_cell_type", ox.decision, ...
    "capacity_c10_ah", cap_c10, ...
    "capacity_rpt1_ah", cap_rpt1, "capacity_expt4", cap4, "info25", info25, "info5", info5, ...
    "charge", rmfield(seg, ["t", "i", "v", "temp_c", "q_ah"]), "rc50", rc50, "fit_pulses", fp, "provenance", provenance, ...
    "plant_files", plant_files, "checks", checks, "out_dir", out_dir, "elapsed_s", toc(t_start));
fprintf("[run_m50t_study] done in %.1f s -> %s\n", out.elapsed_s, out_dir);
end


function h = add_h(h, id, label, record, t, i, v, soc0, cap, cap_src, cap_is_fit, primary, aged, other_temp)
x = struct("id", string(id), "label", string(label), "record", string(record), "t", t(:), "i", i(:), "v", v(:), ...
    "soc0", soc0, "capacity_ah", cap, "capacity_ref_source", string(cap_src), "capacity_ref_is_fit", cap_is_fit, ...
    "primary", primary, "aged", aged, "other_temperature", other_temp, "cell_type_uncertain", false, "direction", direction_of(i), ...
    "h0", 1, "h0_basis", "");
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


function j = map_json(vm)
% derive_validity_map output with every struct array as a cell (always a JSON array)
j = vm;
j.map = map_cells(vm.map);
b = vm.bins;
for k = 1:numel(b)
    b(k).holdouts = cellstr(string(b(k).holdouts));
    b(k).failing = cellstr(string(b(k).failing));
end
j.bins = num2cell(b);
j.assessed = num2cell(vm.assessed);
j.excluded = num2cell(vm.excluded);
end


function m = map_cells(map)
m = cell(1, numel(map));
for k = 1:numel(map)
    e = map(k);
    e.holdouts = cellstr(e.holdouts);
    m{k} = e;
end
end


function v = validity_struct(vm, e)
% plant file validity (contract v2): the strict per-bin map plus the legacy union box
legacy = struct("soc", e.soc, "current_c_rate", e.current_c_rate, "temperature_c", e.temperature_c, ...
    "empty", e.empty, "core_included", e.core_included, "rule", e.rule, "basis", e.basis, ...
    "derived_by", e.derived_by, "note", "legacy LENIENT union box (v1 rule), for reference only; the gate uses map");
bins = struct("soc_lo", {vm.bins.soc_lo}, "soc_hi", {vm.bins.soc_hi}, "validated", {vm.bins.validated}, ...
    "n_assessed", {vm.bins.n_assessed}, "reason", {vm.bins.reason});
v = struct("rule", vm.rule, "rule_text", vm.rule_text, "map", {map_cells(vm.map)}, "empty", vm.empty, ...
    "coverage", vm.coverage, "temperature_c", vm.temperature_c, "basis", vm.basis, "bins", {num2cell(bins)}, ...
    "legacy_union_box", legacy, "derived_by", vm.derived_by);
end


function c = restore_rc_shape(c)
% jsondecode returns n_rc x N; store the rows as cells again so that jsonencode writes nested
% arrays (a 1 x N matrix would otherwise be written flat)
for f = ["r_rc_ohm", "tau_rc_s"]
    if isfield(c, f)
        x = c.(f);
        if isempty(x)
            c.(f) = {};
        else
            n = numel(c.soc_bp);
            c.(f) = num2cell(reshape(x, [], n), 2);
        end
    end
end
end


function r = dataset_roles(cell_id, n_ox)
% role of every data set in this study: the text in brackets after the licence of its citation.
% "S1-S6" in the first role is part of the bytes of the plant files of those stages (source),
% so it stays; S7 is fitted on the same records, as its own source text says.
r = struct();
r.r7235858 = sprintf("fitting data of S1-S6 and hold-outs H1-H4: Expt 5 cell %s, RPT0, and RPT1 for H3; paper doi 10.1021/acsaem.2c02047", cell_id);
r.r10637534 = "hold-outs H5-H12 (Expt 4 set 1), their RPT0 C/10 capacity references and the M50T references of the rule-4 decision; paper doi 10.1016/j.jpowsour.2024.234185";
r.r23627601 = sprintf("Oxford Brookes laboratory hold-outs H13-H%d, 3 cells x 5 dynamic profiles at 25 degC; only the measured data of data/laboratory/lg_m50 is used", 12 + n_ox);
r.r4032561 = "LG M50 reference of the rule-4 Oxford cell-type decision only, never fitted; paper doi 10.1149/1945-7111/ab9050";
end


function s = citation_text(include_oxford, cell_id, n_ox)
% full citations (bms_engine.data.citation) of every data set of the study, with its role
r = dataset_roles(cell_id, n_ox);
s = bms_engine.data.citation("7235858", r.r7235858) + " " + bms_engine.data.citation("10637534", r.r10637534);
if include_oxford
    s = s + " " + bms_engine.data.citation("23627601", r.r23627601) + " " + bms_engine.data.citation("4032561", r.r4032561);
end
end


function sens = rule4_sensitivity(study, ox, stage_names, plant_stages, h1_pass, maps, shipped)
% Rule-4 sensitivity: the strict per-bin maps (rule 2) and the rule-3 decision recomputed with
% the same derive_validity_map / select_shipped_stage for three counted sets that differ only
% in the Oxford Brookes cells. Everything else (criteria, 60 s, aged / other temperature /
% capacity flags) is unchanged. Reported next to the recorded decision; it never changes it.
% Every list is a cell array, so that jsonencode writes a JSON array also for 0 or 1 element.
if isempty(ox.recs)
    ox_ids = strings(1, 0);
    ox_cells = strings(1, 0);
    decided = strings(1, 0);
else
    ox_ids = [ox.recs.id];
    ox_cells = string({ox.recs.cell_id});
    decided = reshape(string(ox.decision.counted_cells), 1, []);
end
all_cells = unique(ox_cells, "stable");
case_names = ["as_decided", "no_oxford_counted", "all_oxford_counted"];
case_sets = {decided, strings(1, 0), all_cells};
hid = string({study.holdouts.id});
cases = cell(1, numel(case_names));
for q = 1:numel(case_names)
    counted = case_sets{q};
    sq = study;
    for j = 1:numel(ox_ids)
        k = find(hid == ox_ids(j), 1);
        sq.holdouts(k).cell_type_uncertain = ~ismember(ox_cells(j), counted);
    end
    mq = struct([]);
    for st = stage_names
        mq = [mq, bms_engine.ident.derive_validity_map(sq, st)]; %#ok<AGROW>
    end
    dq = bms_engine.ident.select_shipped_stage(mq(ismember(stage_names, plant_stages)), h1_pass(ismember(h1_pass, plant_stages)));
    cov = struct();
    vb = struct();
    for k = 1:numel(stage_names)
        cov.(stage_names(k)) = mq(k).coverage;
        bins = cell(1, numel(mq(k).map));
        for b = 1:numel(mq(k).map)
            m = mq(k).map(b);
            bins{b} = struct("soc_lo", m.soc_lo, "soc_hi", m.soc_hi, "c_rate_lo", m.c_rate_lo, "c_rate_hi", m.c_rate_hi);
        end
        vb.(stage_names(k)) = bins;
    end
    if q == 1
        % the recorded decision must reproduce the maps and the shipped stage of the study
        same = dq.stage == shipped.stage && isequal([mq.coverage], [maps.coverage]) && isequal([mq.empty], [maps.empty]);
        assert(same, "run_m50t_study: rule4_sensitivity case as_decided does not reproduce the recorded maps / shipped stage");
    end
    cases{q} = struct("case", case_names(q), "oxford_counted", {cellstr(counted)}, "shipped_stage", dq.stage, ...
        "empty", logical(dq.validity_empty), "coverage", cov, "validated_bins", vb);
end
sens = struct("basis", sensitivity_basis(study.criteria, maps(1).min_duration_s, decided, all_cells, shipped.stage), "cases", {cases});
end


function s = sensitivity_basis(c, min_s, decided, all_cells, shipped_stage)
s = "Rule-4 sensitivity (2026-11-02): the strict per-bin maps (rule 2, bms_engine.ident.derive_validity_map) and the " + ...
    "rule-3 decision (bms_engine.ident.select_shipped_stage) recomputed for three counted sets that differ only in the " + ...
    "Oxford Brookes cells: as_decided = the recorded decision of oxford_cell_type.json (counted: " + list_or_none(decided) + ...
    "), no_oxford_counted (none of " + list_or_none(all_cells) + "), all_oxford_counted (" + list_or_none(all_cells) + "). " + ...
    sprintf("Everything else is unchanged: criteria RMSE <= %g mV, max |error| <= %g mV, |capacity error| <= %g %% where the ", c.rmse_mv, c.max_abs_mv, c.capacity_pct) + ...
    sprintf("reference is independent; >= %g s of a counted hold-out in a bin; the aged, other-temperature and capacity flags. ", min_s) + ...
    "Reported next to the recorded decision: it never changes the counted flags, the maps or the shipped stage (" + shipped_stage + ").";
end


function s = list_or_none(x)
if isempty(x)
    s = "none";
else
    s = strjoin(string(x), ", ");
end
end


function s = cov_text(cov)
% "S0 0.0000, S1 0.0000, ..." from a struct with one coverage per stage
f = string(fieldnames(cov))';
p = strings(1, numel(f));
for k = 1:numel(f)
    p(k) = sprintf("%s %.4f", f(k), cov.(f(k)));
end
s = strjoin(p, ", ");
end


function s = bins_text(vb)
% "S5 [0.3, 0.4) -1.498..+0.509 C; ..." from validated_bins (one cell array per stage)
p = strings(1, 0);
for f = string(fieldnames(vb))'
    for b = 1:numel(vb.(f))
        m = vb.(f){b};
        p(end + 1) = sprintf("%s [%.1f, %.1f) %+.3f..%+.3f C", f, m.soc_lo, m.soc_hi, m.c_rate_lo, m.c_rate_hi); %#ok<AGROW>
    end
end
if isempty(p)
    s = "none";
else
    s = strjoin(p, "; ");
end
end


function s = case_sentence(cq)
% one README sentence per rule4_sensitivity case, generated from its fields
counted = list_or_none(string(cq.oxford_counted));
st = string(cq.shipped_stage);
if strlength(st) == 0
    what = "rule 3 ships no stage";
elseif cq.empty
    what = "no stage validates any SOC bin, so rule 3 falls back to " + st + " (the first stage that meets the criteria on H1) with an empty map";
else
    vb = cq.validated_bins.(st);
    what = sprintf("rule 3 ships %s with %d validated SOC bin(s), coverage %.4f: %s", st, numel(vb), cq.coverage.(st), ...
        bins_text(struct(st, {vb})));
end
others = strings(0, 1);
for f = string(fieldnames(cq.coverage))'
    if f ~= st && cq.coverage.(f) > 0
        others(end + 1) = sprintf("%s %.4f", f, cq.coverage.(f)); %#ok<AGROW>
    end
end
s = sprintf("Case %s (Oxford cells counted: %s): %s", cq.("case"), counted, what);
if ~isempty(others)
    s = s + "; other stages with a validated bin: " + strjoin(others, ", ");
end
s = s + ".";
end


function write_shipped(file, dec, sens)
% shipped_stage.json: the rule-3 decision plus rule4_sensitivity. No creation time, so the bytes
% depend on code and data only; the copy in PlantDir is a byte copy of this file.
j = dec;
j.h1_pass_stages = cellstr(j.h1_pass_stages);
j.rule4_sensitivity = sens;
write_json(file, j);
end


function idf = plant_identity(opts, cell_id, provenance, datasets, study, shipped, ox)
% identified_from of the plant files: deterministic (no creation time, no OutDir or other
% machine-dependent path). The study is named by its generator, options and default folder;
% the data by the SHA-256 of every fitting, hold-out and reference file (provenance.json
% roles); the rule-4 decision by its content (criterion version, counted and uncertain
% cells), not by the bytes of its record, which carry the time it was taken.
uses = [provenance.fitting, provenance.holdouts, provenance.references];
inputs = cell(1, numel(uses));
for k = 1:numel(uses)
    inputs{k} = struct("role", string(uses(k).role), "sha256", string(uses(k).sha256));
end
dec4 = struct("record", repo_relative(opts.Rule4File), "criterion_version", "", "counted_cells", {{}}, ...
    "cell_type_uncertain_cells", {{}}, "derived_by", "bms_engine.data.oxford2026_cell_type");
if ~opts.IncludeOxford
    dec4.record = "";
    dec4.derived_by = "";
elseif ~isempty(ox.recs)
    dec4.criterion_version = string(ox.decision.criterion_version);
    dec4.counted_cells = cellstr(reshape(string(ox.decision.counted_cells), 1, []));
    unc = unique(string({ox.recs([ox.recs.cell_type_uncertain]).cell_id}), "stable");
    dec4.cell_type_uncertain_cells = cellstr(reshape(unc, 1, []));
end
options = struct("SocRange", opts.SocRange, "Cell", cell_id, "IncludeOxford", opts.IncludeOxford, ...
    "Criteria", opts.Criteria, "PulseFit", opts.PulseFit);
note = "Deterministic: this file holds no creation time and no machine-dependent path. study_folder is the default OutDir of " + ...
    "run_m50t_study (repo-relative), where the canonical regeneration keeps study.json (with its created_utc) and provenance.json " + ...
    "(every input file with its SHA-256 and time range); a regeneration from unchanged code and data gives the same bytes " + ...
    "whatever OutDir and PlantDir are.";
% data sets other than the fitting one (dataset_doi, which also holds H1-H4): those that provide hold-outs, and those
% used only as references (the rule-4 LG M50 reference); the role of each is in provenance.json datasets[].use
doi = string({datasets.doi});
gives_holdouts = arrayfun(@(d) contains(string(d.use), "hold-out"), datasets);
others = doi ~= string(provenance.doi);
idf = struct("generator", "bms_engine.ident.run_m50t_study", "study_folder", "runs/ident_m50t_cellD", "study_file", "", ...
    "options", options, "dataset_doi", provenance.doi, "holdout_dataset_dois", {cellstr(doi(others & gives_holdouts))}, ...
    "reference_dataset_dois", {cellstr(doi(others & ~gives_holdouts))}, ...
    "rule4_decision", dec4, "inputs", {inputs}, ...
    "first_stage_passing", study.first_stage_passing, "shipped_stage", shipped.stage, "note", note);
end


function tf = same_path(a, b)
% true when a and b name the same file (canonical paths; case-insensitive on Windows)
ca = string(java.io.File(char(a)).getCanonicalPath());
cb = string(java.io.File(char(b)).getCanonicalPath());
if ispc
    tf = strcmpi(ca, cb);
else
    tf = ca == cb;
end
end


function r = repo_relative(p)
% path relative to the repository root with "/" separators; the file name alone when p is
% outside the repository (so that no machine-dependent path enters a plant file)
root = strrep(string(java.io.File(char(bms_engine.repo_root())).getCanonicalPath()), "\", "/");
full = strrep(string(java.io.File(char(p)).getCanonicalPath()), "\", "/");
if startsWith(lower(full), lower(root) + "/")
    r = extractAfter(full, strlength(root) + 1);
else
    [~, nm, ext] = fileparts(full);
    r = nm + ext;
end
end

function write_json(file, s)
fid = fopen(file, "w", "n", "UTF-8");
assert(fid > 0, "cannot write %s", file);
fwrite(fid, jsonencode(s, "PrettyPrint", true), "char");
fclose(fid);
end


function write_readme(file, study, prov, rc50, checks, seg, info25, info5, label, envs, maps, shipped, ox, sens)
L = strings(0, 1);
L(end + 1) = "# Identification study: " + label;
L(end + 1) = "";
L(end + 1) = "Generated by `bms_engine.ident.run_m50t_study` on " + study.created_utc + ". Nothing in this folder is hand-edited.";
L(end + 1) = "";
L(end + 1) = "## Data citations (CC BY 4.0)";
L(end + 1) = "";
for d = prov.datasets(:)'
    L(end + 1) = "- " + d.citation;
end
L(end + 1) = "";
L(end + 1) = sprintf("Cell: LG M50T (GBM50T2170), Expt %d (%s SoC range), cell %s, RPT0 (beginning of life); RPT1 hybrid record for H3. ", prov.cell.expt, prov.cell.soc_range, prov.cell.cell) + ...
    "Expt 4 (WLTP drive-cycle ageing, control), ageing set 1, raw BioLogic .mpr files converted by tools/convert_mpr.py; RPT0 0.1C discharges for the capacity references.";
L(end + 1) = "";
L(end + 1) = "Papers: Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y., ""Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes"", ACS Applied Energy Materials 5 (2022) 13367-13376, doi 10.1021/acsaem.2c02047. " + ...
    "Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y., ""Lithium-ion battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells"", Journal of Power Sources 603 (2024) 234185, doi 10.1016/j.jpowsour.2024.234185.";
if ~isempty(ox.recs)
    L(end) = L(end) + " Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E., ""Development of experimental techniques for parameterization of multi-scale lithium-ion battery models"", J. Electrochem. Soc. 167 (2020) 080534, doi 10.1149/1945-7111/ab9050.";
    L(end + 1) = "";
    L(end + 1) = "Oxford Brookes archive Battery_Digital_Twin.zip, data/laboratory/lg_m50/measured: 3 cells x 5 dynamic profiles, 25 degC chamber, cell label as given: ""LG M50"" (manifest) / ""LG M50T"" (README, article). Zenodo lists record 23627601 as resource type Software (code and data); the archive README licenses its code under MIT; only the measured data is used.";
end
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
L(end + 1) = sprintf("- Low-SOC handling (all stages): SOC breakpoints refined below 0.2; %d pulse(s) shorter than 90 %% of the nominal %.1f s do not enter the RC fits (R0 kept); RC values held flat below the lowest used relaxation SOC %.4f.", ...
    checks.n_pulses_rc_excluded, checks.pulse_duration_nominal_s, checks.soc_rc_lowest_used);
if isfield(checks, "two_rc_r2_range_mohm")
    L(end + 1) = sprintf("- S5: two exponentials over the whole rest (<= 3600 s), tau2 > 3 tau1, saturation factor per pair: R1 %.1f..%.1f mOhm, tau1 %.1f..%.1f s, R2 %.1f..%.1f mOhm, tau2 %.0f..%.0f s (pair-2 saturation factor %.2f..%.2f), relaxation fit RMSE %.2f..%.2f mV; OCV corrected with mean(R0 + R1 + R2) at C/10.", ...
        checks.two_rc_r1_range_mohm, checks.two_rc_tau1_range_s, checks.two_rc_r2_range_mohm, checks.two_rc_tau2_range_s, checks.two_rc_sat_factor2_range, checks.two_rc_relax_rmse_mv_range);
end
if isfield(checks, "hysteresis_rate")
    L(end + 1) = sprintf("- S6: S5 dynamics + one-state OCV hysteresis (Simscape oneStateModel, instantaneous term 0) fitted on the C/10 discharge (h0 = +1) and the 0.3C CC-CV charge (h0 = -1) after subtracting the simulated S5 R0/RC voltages: rate %.2f (h moves 95 %% between the branches over %.4f of SOC), Mmax %.1f mV at SOC 0.5, Mmax knots %s mV at SOC %s; centre OCV increasing: %s. Sensitivity with the GITT25 pulse train added: rate %.2f.", ...
        checks.hysteresis_rate, checks.hysteresis_transition_soc_95, checks.hysteresis_max_at_050_mv, mat2str(checks.hysteresis_max_knots_mv, 3), ...
        mat2str(checks.hysteresis_max_knots_soc, 3), string(checks.hysteresis_ocv_increasing), checks.hysteresis_sensitivity.rate);
end
if isfield(checks, "s7_tau2_range_s")
    soc1_txt = "";
    if checks.s7_anchor_at_soc1
        soc1_txt = ", and the last rest sample before the first pulse at SOC 1";
    end
    L(end + 1) = sprintf("- S7 (added 2026-11-30; the records of S5 and no other, by the pair of rules that a rule fixed in advance selected from eight candidates on cell-level data, bms_engine.ident.run_rule_candidates). RC rule tau_pulse: two exponentials over the whole rest, tau2 > 3 tau1 and tau2 <= the duration of the pulse before the rest (%.1f..%.1f s): R1 %.1f..%.1f mOhm, tau1 %.1f..%.1f s, R2 %.1f..%.1f mOhm, tau2 %.0f..%.0f s (%d of %d used pulses at 99 %% of the pulse duration or above; pair-2 saturation factor %.2f..%.2f), relaxation fit RMSE %.2f..%.2f mV.", ...
        checks.s7_pulse_duration_range_s, checks.s7_r1_range_mohm, checks.s7_tau1_range_s, checks.s7_r2_range_mohm, checks.s7_tau2_range_s, ...
        checks.s7_n_tau2_at_pulse, checks.s7_n_pulses_used, checks.s7_sat_factor2_range, checks.s7_relax_rmse_mv_range) + ...
        sprintf(" OCV rule rest: the C/10 curve shifted by D(SOC) onto %d rested voltages (the mean of the last 60 s of the rest after every used pulse, at its relaxation SOC%s; anchors over SOC %.4f..%.4f), D linear in SOC between them and held beyond: D %+.1f..%+.1f mV (%+.1f mV at the lowest anchor, %+.1f mV at the highest), OCV(0) %.4f V, OCV(1) %.4f V, table increasing: %s.", ...
        checks.s7_n_anchors, soc1_txt, checks.s7_anchor_soc_range, checks.s7_d_range_mv, checks.s7_d_at_lowest_anchor_mv, checks.s7_d_at_highest_anchor_mv, ...
        checks.s7_ocv_soc0_v, checks.s7_ocv_soc1_v, string(checks.s7_ocv_monotone)) + ...
        " Capacity, SOC grid and R0 of S5; no hysteresis (S7 does not build on S6).";
    if isfield(checks, "s7_ocv_minus_s5_mv_range")
        L(end) = L(end) + sprintf(" Its OCV table minus the one of S5: %+.1f..%+.1f mV (%+.1f mV at SOC 1).", checks.s7_ocv_minus_s5_mv_range, checks.s7_ocv_minus_s5_at_soc1_mv);
    end
end
L(end + 1) = sprintf("- S4: 0.3C CC-CV charge segment of the 5-pulse GITT file: %.4f Ah (%.2f %% of the C/10 capacity, so %s by the 98 %% rule) from %.3f V (rested after the discharge to the cut-off) to the CV cut-off %.4f A, segment end rested at %.4f V; S4 capacity %.4f Ah.", ...
    seg.ah_charged, 100 * checks.charge_fraction, full_txt, seg.v(1), seg.i_cv_cutoff, seg.v_end, checks.capacity_s4_ah);
L(end + 1) = "";
L(end + 1) = "## Hold-outs (never used for fitting)";
L(end + 1) = "";
L(end + 1) = "| id | label | record | samples | duration [s] | soc0 | h0 | capacity reference | cap. check | flags |";
L(end + 1) = "|---|---|---|---|---|---|---|---|---|---|";
for j = 1:numel(study.holdouts)
    hh = study.holdouts(j);
    L(end + 1) = sprintf("| %s | %s | %s | %d | %.0f | %.4f | %+d | %s | %s | %s |", hh.id, hh.label, hh.record, hh.n_samples, hh.duration_s, hh.soc0, hh.h0, ...
        hh.capacity_ref_source, cap_check_str(hh), flags_str(hh));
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
    if ~ismember(s.stage, ["S3", "S4", "S5", "S6", "S7"])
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
L(end + 1) = "## Validity maps (rule ""strict-per-bin v2"", validity_maps.json; copied into engine/plant/)";
L(end + 1) = "";
L(end + 1) = "Per-bin metrics: study_bins.csv. A bin is validated when every counted hold-out with >= 60 s in it passes there (RMSE <= 20 mV, max <= 50 mV).";
L(end + 1) = "";
for vm = maps
    L(end + 1) = "- " + vm.basis;
end
L(end + 1) = "";
L(end + 1) = "Shipped stage (rule 3, shipped_stage.json): **" + shipped.stage + "**. " + shipped.basis + ".";
L(end + 1) = "";
if isfield(checks, "s7_rc_rule") && isfield(checks, "shipped_stage_among_s1_s6")
    L(end + 1) = "Plant files of S1..S6: their identified_from.shipped_stage names the rule-3 decision among S1..S6 only (" + string(checks.shipped_stage_among_s1_s6) + ...
        "), as before S7 was added on 2026-11-30, so that adding S7 did not change one byte of m50t_s1..s6.json (run records name a plant file by its SHA-256). " + ...
        "The decision among all stages is the one above; shipped_stage.json and identified_from.shipped_stage of m50t_s7.json name it.";
    L(end + 1) = "";
end
L(end + 1) = "### Rule-4 sensitivity (rule4_sensitivity in validity_maps.json and shipped_stage.json)";
L(end + 1) = "";
L(end + 1) = sens.basis;
L(end + 1) = "";
L(end + 1) = "| case | Oxford cells counted | shipped stage | shipped map empty | coverage by stage | validated bins (stage, SOC bin, C-rate range) |";
L(end + 1) = "|---|---|---|---|---|---|";
for q = 1:numel(sens.cases)
    cq = sens.cases{q};
    L(end + 1) = sprintf("| %s | %s | %s | %s | %s | %s |", cq.("case"), list_or_none(string(cq.oxford_counted)), cq.shipped_stage, ...
        string(cq.empty), cov_text(cq.coverage), bins_text(cq.validated_bins));
end
L(end + 1) = "";
for q = 1:numel(sens.cases)
    L(end + 1) = "- " + case_sentence(sens.cases{q});
end
L(end + 1) = "";
L(end + 1) = "The recorded rule-4 decision (oxford_cell_type.json, counted: " + list_or_none(string(sens.cases{1}.oxford_counted)) + ...
    ") and the shipped stage " + shipped.stage + " are not changed by this table.";
L(end + 1) = "";
L(end + 1) = "Legacy union boxes (derive_envelope, kept for reference only as validity.legacy_union_box):";
for st = string(fieldnames(envs))'
    e = envs.(st);
    L(end + 1) = sprintf("- %s: SOC %.2f..%.2f, current %+.4f..%+.4f C, empty %s, core included %s.", e.stage, e.soc, e.current_c_rate, ...
        string(e.empty), string(e.core_included));
end
L(end + 1) = "";
if ~isempty(ox.recs)
    L(end + 1) = "## Oxford Brookes cell type (rule 4, oxford_cell_type.json, decided before any model evaluation)";
    L(end + 1) = "";
    L(end + 1) = string(ox.decision.rule);
    L(end + 1) = "";
    dc = ox.decision.cells;
    if iscell(dc)
        dc = [dc{:}];
    end
    for c = dc(:)'
        L(end + 1) = sprintf("- cell %s: %s (counted %s). %s", c.cell_id, c.decision, string(logical(c.counted)), c.reason);
    end
    L(end + 1) = "";
end
L(end + 1) = "## Parameters at 50 % SOC (S3 table)";
L(end + 1) = "";
L(end + 1) = sprintf("R0 = %.2f mOhm, R1 = %.2f mOhm, tau1 = %.1f s. Per pulse: R0 %.1f..%.1f mOhm; R1 %.1f..%.1f mOhm (uncorrected A/|i|: %.1f..%.1f mOhm); tau1 %.1f..%.1f s; relaxation fit RMSE %.2f..%.2f mV.", ...
    rc50.r0_mohm, rc50.r1_mohm, rc50.tau1_s, checks.r0_range_mohm, checks.r1_range_mohm, checks.r1_saturated_range_mohm, checks.tau1_range_s, checks.relax_rmse_mv_range);
if isfield(rc50, "s5_r2_mohm")
    L(end + 1) = sprintf("S5 table at 50 %% SOC: R1 = %.2f mOhm, tau1 = %.1f s, R2 = %.2f mOhm, tau2 = %.0f s.", rc50.s5_r1_mohm, rc50.s5_tau1_s, rc50.s5_r2_mohm, rc50.s5_tau2_s);
end
if isfield(rc50, "s7_r2_mohm")
    L(end + 1) = sprintf("S7 table at 50 %% SOC: R1 = %.2f mOhm, tau1 = %.1f s, R2 = %.2f mOhm, tau2 = %.0f s.", rc50.s7_r1_mohm, rc50.s7_tau1_s, rc50.s7_r2_mohm, rc50.s7_tau2_s);
end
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
L(end + 1) = "Files: study.json, study.csv, study_holdouts.csv, study_regions.csv, study_bins.csv, study_overlay.png (H1), study_overlay_<j>.png (H<j>), validity_maps.json, shipped_stage.json, envelope_s<k>.json (legacy union boxes), oxford_cell_type.json, checks.json, m50t_s<k>.json (one per stage: " + strjoin(lower(string({study.stages.stage})), ", ") + "), provenance.json.";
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
if isfield(hh, "cell_type_uncertain") && hh.cell_type_uncertain
    f(end + 1) = "cell_type_uncertain";
end
f(end + 1) = hh.direction;
s = strjoin(f, ", ");
end


function s = cap_check_str(hh)
if hh.capacity_ref_is_fit
    s = "n/a (fitting capacity)";
elseif isempty(hh.capacity_ref_ah) || isnan(hh.capacity_ref_ah)
    s = "n/a (no reference)";
else
    s = "applies";
end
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
