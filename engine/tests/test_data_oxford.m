% Oxford Brookes laboratory data (Zenodo 23627601, Mori, Costa, Morrey, Collier, CC BY 4.0):
% loader contract of bms_engine.data.oxford2026 on all 15 per-cell records, the extraction
% rule (only data/laboratory/lg_m50 data members next to the archive, never code or UI files)
% and the rule-4 cell-type decision (bms_engine.data.oxford2026_cell_type), which must
% reproduce the decision recorded in runs/ident_m50t_cellD/oxford_cell_type.json. Data only:
% no model is evaluated here. ASCII output only (cp949 console).
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_data_oxford.m')"
%
% Rule 4 (fixed 2026-11-02, before any model was evaluated on these records), decision of
% 2026-11-02 ("M50T identity v1"; numbers from the run that wrote oxford_cell_type.json):
%   references  M50T (Imperial): C/10 4.860 / 4.846 / 4.850 Ah, full-WLTP delivered charge
%               4.733 / 4.754 Ah (H11 / H12), rested voltage after CC-CV 4.1844 V;
%               LG M50 (Chen 2020 cells 2-4): C/10 4.998 / 5.002 / 4.993 Ah, rested 4.185 V
%   expected    E_T = 4.743 Ah, E_M = 0.978 x 4.998 = 4.889 Ah; the rested voltages differ by
%               0.5 mV, so check (D) is not discriminating and not used
%   cell 0036   Q_c 4.614 Ah (Panasonic profile), d = -0.88, >= 4.598 Ah floor -> M50T, COUNTED
%   cell 0047   Q_c 4.859 Ah, d = 0.79 (M50-like)  -> cell_type_uncertain, not counted
%   cell 0048   Q_c 4.836 Ah, d = 0.63 (ambiguous) -> cell_type_uncertain, not counted
%   Note: the three cells were tested together and are probably of one type; 0036 passes (A)
%   by delivering about 5 % less than its two siblings and clears the depletion floor (B) by
%   16 mAh. The rule is applied as written; the lead may review it, but it is not changed
%   after the results.

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
root = bms_engine.data.data_root();
ds = fullfile(root, "zenodo_23627601");
assert(isfile(fullfile(ds, "Battery_Digital_Twin.zip")), "archive missing: %s", fullfile(ds, "Battery_Digital_Twin.zip"));

% ---- extraction rule: only data members under data/laboratory/lg_m50, at their archive path
lab = fullfile(ds, "Battery_Digital_Twin");
files = dir(fullfile(lab, "**", "*"));
files = files(~[files.isdir]);
rel = strrep(string(fullfile({files.folder}, {files.name})), "\", "/");
rel = extractAfter(rel, strrep(string(ds), "\", "/") + "/");
assert(all(startsWith(rel, "Battery_Digital_Twin/data/laboratory/lg_m50/")), "only lg_m50 data members may be extracted: %s", ...
    strjoin(rel(~startsWith(rel, "Battery_Digital_Twin/data/laboratory/lg_m50/")), ", "));
[~, ~, ext] = fileparts(rel);
assert(all(ismember(lower(ext), [".csv", ".json", ".txt"])), "only csv/json/txt members may be extracted");
fprintf("extracted members: %d files, all under data/laboratory/lg_m50, extensions %s\n", numel(rel), strjoin(unique(lower(ext)), " "));

% ---- loader contract on every per-cell record (Extract = false: the data root is read-only
% input; a missing member stops the test with a pointer to tools/get_data.py, before the
% rule-4 recomputation below reads the same 15 records)
ids = bms_engine.data.oxford2026("list");
assert(height(ids) == 15, "expected 15 per-cell records, got %d", height(ids));
fprintf("%-40s %-5s %6s %7s %8s %8s %7s %7s %7s %6s\n", "profile", "cell", "n", "dur_s", "i_min", "i_max", "q_Ah", "v_rest", "v_end", "T_max");
for k = 1:height(ids)
    r = bms_engine.data.oxford2026(ids.profile_id(k), ids.cell_id(k), Extract = false);
    assert(r.n > 1000 && numel(r.t) == r.n && numel(r.i) == r.n && numel(r.v) == r.n && numel(r.temp_c) == r.n, "record %d: column lengths", k);
    assert(r.t(1) == 0 && all(diff(r.t) > 0) && abs(median(diff(r.t)) - 1) < 0.01, "record %d: time must start at 0 and increase at about 1 s", k);
    assert(min(r.v) >= 2.45 && max(r.v) <= 4.21, "record %d: voltage %.4f..%.4f V out of range", k, min(r.v), max(r.v));
    assert(min(r.i) > -7.4 && max(r.i) < 2.6, "record %d: current %.3f..%.3f A out of the published -7.28..+2.48 A", k, min(r.i), max(r.i));
    % sign convention: +charge / -discharge; the loader checks dv/dt < 0 under discharge, here
    % also: the record delivers charge (net discharge) and ends at the 2.5 V cut-off
    assert(r.q_delivered_ah > 4 && r.ends_at_cutoff && r.v_end <= 2.505, "record %d: must deliver > 4 Ah and end at the 2.5 V cut-off", k);
    dv = diff(r.v);
    dis = r.i(1:end - 1) < -1;
    chg = r.i(1:end - 1) > 0.2;
    assert(mean(dv(dis)) < 0 && r.v_end < r.v_start, "record %d: voltage must fall under negative (discharge) current", k);
    if nnz(chg) > 20
        assert(mean(dv(chg)) > mean(dv(dis)), "record %d: voltage must rise more under charge than under discharge", k);
    end
    assert(r.soc0 == 1 && r.soc0_method == "full" && contains(r.soc0_basis, "full"), "record %d: default soc0 must be 1 (start from rest after the charge)", k);
    assert(r.v_rest_est > 4.15 && r.v_rest_est < 4.20, "record %d: estimated rested start voltage %.4f V", k, r.v_rest_est);
    assert(strlength(r.sha256) == 64 && r.source.doi == "10.5281/zenodo.23627601" && contains(r.source.licence, "CC BY 4.0"), "record %d: source / sha256", k);
    % full citation: exact Zenodo record title, complete creator list, DOI link, licence
    assert(r.source.title == "Motorsport battery digital twin: physics-informed neural networks solving the Single Particle Model with Electrolyte" && ...
        startsWith(r.source.citation, "Mori F.S.M., Costa A.G., Morrey D., Collier G. (2026). Motorsport battery digital twin: physics-informed " + ...
        "neural networks solving the Single Particle Model with Electrolyte [data set]. Zenodo. https://doi.org/10.5281/zenodo.23627601. Licence CC BY 4.0 ("), ...
        "record %d: full citation of Zenodo 23627601", k);
    assert(r.source.cell_label_manifest == "LG M50" && r.source.cell_label_readme == "LG M50T", "record %d: cell labels as given", k);
    assert(r.chamber_temperature_c == 25 && r.temp_range_c(1) > 20 && r.temp_range_c(2) < 40, "record %d: temperature", k);
    assert(isfield(r.manifest, "source_file") && r.manifest.cell_id == r.cell_id, "record %d: manifest row", k);
    fprintf("%-40s %-5s %6d %7.0f %8.3f %8.3f %7.4f %7.4f %7.4f %6.1f\n", r.profile_id, r.cell_id, r.n, r.duration_s, min(r.i), max(r.i), ...
        r.q_delivered_ah, r.v_rest_est, r.v_end, r.temp_range_c(2));
end
% alternative soc0 from the rested voltage on an OCV table (documented option)
r = bms_engine.data.oxford2026("panasonic", 47, Extract = false, Soc0Method = "ocv", OcvSocBp = [0 0.5 1], OcvV = [3.0 3.7 4.19]);
% a missing member with Extract = false: refused with the pointer to tools/get_data.py, nothing written
threw = "";
try
    bms_engine.data.oxford2026(1, "0036", DataRoot = string(tempname), Extract = false);
catch err
    threw = string(err.message);
end
assert(contains(threw, "tools\get_data.py"), "a missing member with Extract = false must name tools/get_data.py (got: %s)", threw);
assert(r.soc0 > 0.9 && r.soc0 <= 1 && r.soc0_method == "ocv", "Soc0Method ocv: soc0 %.4f", r.soc0);
% bad inputs
threw = false;
try
    bms_engine.data.oxford2026(6, "0047");
catch
    threw = true;
end
assert(threw, "profile 6 must be rejected");

% ---- rule 4: recompute the decision from the data and compare with the recorded one
rec_file = fullfile(repo, "runs", "ident_m50t_cellD", "oxford_cell_type.json");
dec = bms_engine.data.oxford2026_cell_type();
fprintf("rule 4 (%s):\n  E_T %.4f Ah, E_M %.4f Ah, rho %.4f, V_T %.4f V, V_M %.4f V, check D used %d\n", dec.criterion_version, ...
    dec.expected.e_m50t_ah, dec.expected.e_m50_ah, dec.expected.rho_dyn_over_c10, dec.expected.v_rest_m50t_v, dec.expected.v_rest_m50_v, dec.expected.v_discriminating);
for c = dec.cells
    fprintf("  cell %s: Q_c %.4f Ah, d %.3f -> %s (counted %d)\n", c.cell_id, c.q_c_ah, c.d, c.decision, c.counted);
end
assert(isequal(sort(dec.counted_cells), "0036"), "rule-4 decision changed: counted cells %s (recorded: 0036)", strjoin(dec.counted_cells, ","));
assert(all([dec.cells.cell_type_uncertain] == ~[dec.cells.counted]), "cell_type_uncertain must be the complement of counted");
if isfile(rec_file)
    rec = jsondecode(fileread(rec_file));
    rc = rec.cells;
    if iscell(rc)
        rc = [rc{:}];
    end
    for c = dec.cells
        q = rc(string({rc.cell_id}) == c.cell_id);
        assert(~isempty(q) && string(q.decision) == c.decision && abs(q.q_c_ah - c.q_c_ah) < 1e-9 && abs(q.d - c.d) < 1e-9, ...
            "cell %s: recomputed decision differs from %s", c.cell_id, rec_file);
    end
    fprintf("recorded decision reproduced (%s, created %s)\n", rec_file, rec.created_utc);
else
    fprintf("NOTE: %s not found; the decision above was not compared with a recorded one\n", rec_file);
end
fprintf("test_data_oxford PASS\n");
