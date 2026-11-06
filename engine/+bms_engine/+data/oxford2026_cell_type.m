function dec = oxford2026_cell_type(opts)
%OXFORD2026_CELL_TYPE Rule-4 decision: do the Oxford Brookes records identify their cells as M50T?
%   dec = bms_engine.data.oxford2026_cell_type()
%   dec = bms_engine.data.oxford2026_cell_type(References = ref, OutFile = "runs/.../oxford_cell_type.json")
%
%   Rule 4 of 2026-11-02: the Oxford Brookes laboratory records (Zenodo 23627601) are COUNTED
%   hold-outs only if the data itself identifies the cell as an LG M50T; the manifest says
%   "LG M50" while the README, the Zenodo text and the article say "LG M50T". The criterion
%   below ("M50T identity v1") was written on 2026-11-02 BEFORE any model was evaluated on
%   these records and before the delivered charges were computed by this code. (Seen at that
%   time: the authors' measured/manifest.csv summary, whose soc_end_pct values imply roughly
%   4.5-4.8 Ah delivered; this is stated so that the order of events is on record.) It uses
%   data only, never a model.
%
%   Evidence per Oxford record (bms_engine.data.oxford2026): q_delivered_ah = net charge from
%   the first sample (rest after the charge to 4.2 V) to the 2.5 V cut-off; v_rest_est.
%   References (computed from the loaders unless opts.References is given):
%     M50T, Imperial (Zenodo 7235858 / 10637534): C/10 capacities of Expt 5 cell D RPT0 and
%       Expt 4 cells D and E RPT0 (c10_ah); net charge delivered by the full WLTP discharges
%       from full to 2.5 V of Expt 4 cells D and E (= hold-outs H11/H12, q_dyn_ah); rested
%       voltage after the CC-CV 4.2 V charge (Expt 5 cell D RPT0 GITT, v_rest_full_v).
%     LG M50, Chen et al. 2020 (Zenodo 4032561, bms_engine.data.chen2020 cells 2-4): C/10
%       capacity (c10_ah) and the rested voltage before that discharge (after CC-CV + 2 h rest).
%   Criterion (per cell, applied to all five records of the cell):
%     Q_c   = max q_delivered_ah over the cell's records that end at the 2.5 V cut-off (the
%             lowest-rate profile; its mean discharge rate is close to the WLTP one), >= 3
%             records must end at the cut-off
%     rho   = mean(M50T q_dyn_ah) / mean(M50T Expt 4 D, E c10_ah)   (dynamic / C/10 ratio)
%     E_T   = mean(M50T q_dyn_ah);  E_M = rho * mean(M50 c10_ah)     (expected Q of each type)
%     d_c   = (Q_c - E_T) / (E_M - E_T)                              (0: M50T, 1: M50)
%     (A) capacity position: M50T-like when d_c <= 0.25, M50-like when d_c >= 0.75, else
%         ambiguous
%     (B) not depleted: Q_c >= E_T - 0.03 * mean(M50T c10_ah) (the 3 % capacity criterion);
%         otherwise the cell delivers less than any BoL M50T and its type is not identifiable
%     (C) start state: v_rest_est of every record within [4.15, 4.20] V (a full, rested cell);
%         otherwise the delivered charge is not a from-full value
%     (D) rested voltage: used only when |V_T - V_M| >= 10 mV between the type references;
%         then V_c (v_rest_est of the record with the smallest |i(1)|) must be closer to V_T
%     The cell is identified as M50T, and its records COUNTED, only when (A) is M50T-like and
%     (B), (C) and (D, when used) hold. Every other cell is flagged cell_type_uncertain and
%     NOT counted (still reported for every stage).
%
%   opts.References  struct with fields m50t (c10_ah, c10_expt4_de_ah, q_dyn_ah, v_rest_full_v,
%                    labels) and m50 (c10_ah, v_rest_full_v, labels); default: computed
%   opts.OutFile     JSON file to write the decision to ("" = do not write)
%   opts.DataRoot    data root (default bms_engine.data.data_root())
%
%   dec: rule, criterion_version, thresholds, references, expected (E_T, E_M, rho), records
%   (one row per Oxford record: profile, cell, q_delivered_ah, ends_at_cutoff, c_rate_mean_dis,
%   v_start, i_start, v_rest_est, temp range, sha256), cells (per cell: q_c_ah, profile_at_q,
%   d, checks A-D with values, decision "M50T" | "uncertain", counted, cell_type_uncertain,
%   reason), counted_cells, created_utc.

arguments
    opts.References struct = struct()
    opts.OutFile (1, 1) string = ""
    opts.DataRoot string = ""
end

THR = struct("d_m50t_max", 0.25, "d_m50_min", 0.75, "depleted_frac", 0.03, "v_rest_lo", 4.15, "v_rest_hi", 4.20, ...
    "v_discriminating_min_v", 0.010, "min_records_at_cutoff", 3);
root = opts.DataRoot;
if strlength(root) == 0
    root = bms_engine.data.data_root();
end

ref = opts.References;
if isempty(fieldnames(ref))
    ref = compute_references(root);
end

% ---- Oxford evidence (data only)
ids = bms_engine.data.oxford2026("list", DataRoot = root);
recs = struct([]);
for k = 1:height(ids)
    r = bms_engine.data.oxford2026(ids.profile_id(k), ids.cell_id(k), DataRoot = root);
    recs = [recs, struct("profile_id", r.profile_id, "family", r.family, "cell_id", r.cell_id, ...
        "q_delivered_ah", r.q_delivered_ah, "q_discharge_ah", r.q_discharge_ah, "q_charge_ah", r.q_charge_ah, ...
        "ends_at_cutoff", r.ends_at_cutoff, "v_end", r.v_end, "c_rate_mean_dis", r.c_rate_mean_dis, ...
        "duration_s", r.duration_s, "v_start", r.v_start, "i_start", r.i_start, "v_rest_est", r.v_rest_est, ...
        "temp_min_c", r.temp_range_c(1), "temp_max_c", r.temp_range_c(2), "file", r.file, "sha256", r.sha256)]; %#ok<AGROW>
end

rho = mean(ref.m50t.q_dyn_ah) / mean(ref.m50t.c10_expt4_de_ah);
E_T = mean(ref.m50t.q_dyn_ah);
E_M = rho * mean(ref.m50.c10_ah);
V_T = mean(ref.m50t.v_rest_full_v);
V_M = mean(ref.m50.v_rest_full_v);
use_v = abs(V_T - V_M) >= THR.v_discriminating_min_v;
q_floor = E_T - THR.depleted_frac * mean(ref.m50t.c10_ah);

cells = struct([]);
for c = unique([recs.cell_id], "stable")
    rc = recs([recs.cell_id] == c);
    atc = rc([rc.ends_at_cutoff]);
    [q_c, kq] = max([atc.q_delivered_ah]);
    if isempty(q_c)
        q_c = NaN;
        prof_q = "";
        crate_q = NaN;
    else
        prof_q = atc(kq).profile_id;
        crate_q = atc(kq).c_rate_mean_dis;
    end
    d = (q_c - E_T) / (E_M - E_T);
    [~, kv] = min(abs([rc.i_start]));
    v_c = rc(kv).v_rest_est;
    okA = d <= THR.d_m50t_max;
    posA = "ambiguous";
    if okA
        posA = "M50T-like";
    elseif d >= THR.d_m50_min
        posA = "M50-like";
    end
    okB = q_c >= q_floor;
    okC = all([rc.v_rest_est] >= THR.v_rest_lo & [rc.v_rest_est] <= THR.v_rest_hi);
    okD = true;
    if use_v
        okD = abs(v_c - V_T) < abs(v_c - V_M);
    end
    okN = numel(atc) >= THR.min_records_at_cutoff;
    is_t = okA && okB && okC && okD && okN;
    why = strings(0, 1);
    if ~okN
        why(end + 1) = sprintf("only %d records end at the 2.5 V cut-off", numel(atc)); %#ok<AGROW>
    end
    if ~okA
        why(end + 1) = sprintf("(A) delivered charge %.4f Ah is %s (d = %.2f; M50T-like needs d <= %.2f: E_T %.4f Ah, E_M %.4f Ah)", ...
            q_c, posA, d, THR.d_m50t_max, E_T, E_M); %#ok<AGROW>
    end
    if ~okB
        why(end + 1) = sprintf("(B) %.4f Ah < %.4f Ah: less than a BoL M50T delivers (aged or another cell)", q_c, q_floor); %#ok<AGROW>
    end
    if ~okC
        why(end + 1) = sprintf("(C) estimated rested start voltage %.4f..%.4f V outside %.2f..%.2f V", min([rc.v_rest_est]), ...
            max([rc.v_rest_est]), THR.v_rest_lo, THR.v_rest_hi); %#ok<AGROW>
    end
    if ~okD
        why(end + 1) = sprintf("(D) rested voltage %.4f V closer to M50 (%.4f V) than to M50T (%.4f V)", v_c, V_M, V_T); %#ok<AGROW>
    end
    if is_t
        reason = sprintf("M50T: delivered %.4f Ah (%s, %.3f C mean discharge), d = %.2f <= %.2f, >= %.4f Ah, rested start %.4f..%.4f V", ...
            q_c, prof_q, crate_q, d, THR.d_m50t_max, q_floor, min([rc.v_rest_est]), max([rc.v_rest_est]));
    else
        reason = "not clearly M50T: " + strjoin(why, "; ");
    end
    cells = [cells, struct("cell_id", c, "n_records", numel(rc), "n_at_cutoff", numel(atc), "q_c_ah", q_c, ...
        "profile_at_q", prof_q, "c_rate_mean_dis_at_q", crate_q, "q_all_ah", [rc.q_delivered_ah], "d", d, ...
        "check_a_position", posA, "check_a_pass", okA, "check_b_pass", okB, "q_floor_ah", q_floor, ...
        "check_c_pass", okC, "v_rest_est_range_v", [min([rc.v_rest_est]), max([rc.v_rest_est])], ...
        "check_d_used", use_v, "check_d_pass", okD, "v_c_v", v_c, "check_n_pass", okN, ...
        "decision", string(ifelse(is_t, "M50T", "uncertain")), "counted", is_t, "cell_type_uncertain", ~is_t, ...
        "reason", string(reason))]; %#ok<AGROW>
end

dec = struct();
dec.criterion_version = "M50T identity v1 (rule 4, fixed 2026-11-02 before any model evaluation on these records)";
dec.rule = "Per cell: Q_c = max net charge delivered to 2.5 V over its records; d = (Q_c - E_T)/(E_M - E_T) with E_T = M50T full-WLTP delivered charge (Imperial H11/H12) and E_M = (E_T / M50T Expt 4 C/10) x Chen 2020 M50 C/10. Counted as M50T only if d <= 0.25 (A), Q_c >= E_T - 3 % of the M50T C/10 (B), every estimated rested start voltage in 4.15..4.20 V (C), the rested voltage is closer to the M50T reference when the references differ by >= 10 mV (D), and >= 3 records end at the cut-off. Otherwise flag cell_type_uncertain, report, do not count.";
dec.thresholds = THR;
dec.references = ref;
dec.expected = struct("rho_dyn_over_c10", rho, "e_m50t_ah", E_T, "e_m50_ah", E_M, "v_rest_m50t_v", V_T, "v_rest_m50_v", V_M, ...
    "v_discriminating", use_v, "q_floor_ah", q_floor);
dec.records = recs;
dec.cells = cells;
dec.counted_cells = [cells([cells.counted]).cell_id];
dec.label_as_given = struct("manifest", "LG M50 (measured/manifest.json 'cell')", "readme_zenodo_article", "LG M50T");
dec.dataset = struct("doi", "10.5281/zenodo.23627601", "authors", "Mori F.S.M., Costa A.G., Morrey D., Collier G.", ...
    "institution", "Oxford Brookes University", "licence", "CC BY 4.0 (data)");
dec.seen_before_criterion = "the authors' measured/manifest.csv summary (n_samples, current/voltage ranges, soc_start_pct, soc_end_pct) and the first rows of the CSVs; no model output";
dec.created_utc = string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'"));
dec.derived_by = "bms_engine.data.oxford2026_cell_type";

if strlength(opts.OutFile) > 0
    folder = fileparts(char(opts.OutFile));
    if ~isempty(folder) && ~isfolder(folder)
        mkdir(folder);
    end
    j = dec;
    j.records = num2cell(j.records);
    j.cells = num2cell(j.cells);
    j.counted_cells = cellstr(j.counted_cells);
    fid = fopen(opts.OutFile, "w", "n", "UTF-8");
    assert(fid > 0, "cannot write %s", opts.OutFile);
    fwrite(fid, jsonencode(j, "PrettyPrint", true), "char");
    fclose(fid);
end
end


function ref = compute_references(root)
% M50T (Imperial) and M50 (Chen 2020) reference values from the repository loaders
m50t = struct();
c5 = bms_engine.data.imperial_rpt("0-100", "D", 0, "0.1C");
[~, ~, cap5] = bms_engine.ident.fit_ocv(c5);
c4d = bms_engine.data.imperial_rpt("expt4", "D", 0, "0.1C");
c4e = bms_engine.data.imperial_rpt("expt4", "E", 0, "0.1C");
[~, ~, cap4d] = bms_engine.ident.fit_ocv(c4d);
[~, ~, cap4e] = bms_engine.ident.fit_ocv(c4e);
fd = bms_engine.data.imperial_expt4_drive("D", Segment = "first_full_discharge");
fe = bms_engine.data.imperial_expt4_drive("E", Segment = "first_full_discharge");
qd = -sum(fd.i(1:end - 1) .* diff(fd.t)) / 3600;
qe = -sum(fe.i(1:end - 1) .* diff(fe.t)) / 3600;
g25 = bms_engine.data.imperial_rpt("0-100", "D", 0, "GITT25");
[~, info25] = bms_engine.data.imperial_gitt_pulses(g25, cap5);
m50t.c10_ah = [cap5, cap4d, cap4e];
m50t.c10_expt4_de_ah = [cap4d, cap4e];
m50t.q_dyn_ah = [qd, qe];
m50t.q_dyn_mean_c_rate = [mean(-fd.i(fd.i < -0.05)), mean(-fe.i(fe.i < -0.05))] / mean([cap4d, cap4e]);
m50t.q_dyn_temp_c = [min(fd.temp_c), max(fd.temp_c); min(fe.temp_c), max(fe.temp_c)];
m50t.v_rest_full_v = info25.v_before_first;
m50t.labels = ["Expt 5 cell D RPT0 0.1C", "Expt 4 cell D RPT0 0.1C", "Expt 4 cell E RPT0 0.1C", ...
    "Expt 4 cell D first_full_discharge (H11)", "Expt 4 cell E first_full_discharge (H12)", ...
    "Expt 5 cell D RPT0 GITT25 rest before the first pulse (after CC-CV 4.2 V)"];
m50t.source = "Kirkaldy et al., Zenodo 7235858 and 10637534 (CC BY 4.0)";

m50 = struct("c10_ah", [], "v_rest_full_v", [], "q_0p5c_ah", [], "q_1c_ah", [], "labels", strings(1, 0));
for cn = [2 3 4]
    r = bms_engine.data.chen2020(cn, DataRoot = root);
    s = r.segments([r.segments.from_full]);
    k10 = find([s.c_rate] < 0.2, 1);
    k05 = find(abs([s.c_rate] - 0.5) < 0.05, 1);
    k1 = find(abs([s.c_rate] - 1.0) < 0.05, 1);
    m50.c10_ah(end + 1) = s(k10).ah_discharged;
    m50.v_rest_full_v(end + 1) = r.v(max(s(k10).idx_start - 1, 1));
    m50.q_0p5c_ah(end + 1) = s(k05).ah_discharged;
    m50.q_1c_ah(end + 1) = s(k1).ah_discharged;
    m50.labels(end + 1) = sprintf("Chen 2020 LG M50 cell %d", cn);
end
m50.source = "Chen et al. 2020, Zenodo 4032561 (CC BY 4.0)";
ref = struct("m50t", m50t, "m50", m50);
end


function y = ifelse(c, a, b)
if c
    y = a;
else
    y = b;
end
end
