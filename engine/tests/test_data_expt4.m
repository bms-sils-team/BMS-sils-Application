% Checks of the Imperial Expt 4 data layer (Zenodo 10637534, WLTP drive-cycle ageing, LG M50T)
% against the real files: the derived CSVs of tools/convert_mpr.py, the drive-cycle segments of
% bms_engine.data.imperial_expt4_drive for cells D and E (25 degC), B (10 degC) and F (40 degC),
% the Expt 4 RPT0 0.1C capacity and GITT25 R0 from imperial_rpt("expt4", ...) against the
% Performance Summary, and the Expt 4 cells in imperial_bol_cells. A synthetic two-part data
% set checks the part concatenation, the SOC anchoring and the error messages.
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_data_expt4.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
root = bms_engine.data.data_root();
ds = root + "/zenodo_10637534";
expt_dir = ds + "/Expt 4 - Drive Cycle Aging (Control)";
der_set1 = ds + "/derived/Expt 4 - Drive Cycle Aging (Control)/Raw Data/Degradation Cycling/Set 1";
fprintf("data root: %s\n", root);
assert(isfolder(expt_dir), "Expt 4 folder not found: %s (extract the archive first)", expt_dir);
assert(isfolder(der_set1), "derived Set 1 folder not found: %s (run python tools/convert_mpr.py)", der_set1);

% ---- (a) converter output of cell D part 1: the lead fault at the end of the file is dropped
side = jsondecode(fileread(der_set1 + "/NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell D_CE1.json"));
rules = side.rules;
if ~iscell(rules)
    rules = num2cell(rules);          % jsondecode gives a struct array or a cell array
end
drops = containers.Map(cellfun(@(x) x.rule, rules, "UniformOutput", false), cellfun(@(x) x.n_dropped, rules, "UniformOutput", false));
assert(side.rows_total == 391770 && side.rows_kept == 107261, "(a) cell D part 1 rows %d / kept %d", side.rows_total, side.rows_kept);
assert(drops("v_out_of_range") == 238148 && drops("fault_step") == 46361 && drops("nan") == 0 && drops("time_not_increasing") == 0, ...
    "(a) cell D part 1 drop counts changed");
assert(side.kept.v_min_v > 2.45 && side.kept.v_max_v < 4.25 && side.sign_check.ok, "(a) kept voltage range / sign check");
assert(strlength(string(side.source_sha256)) == 64 && string(side.galvani_version) ~= "", "(a) sidecar provenance");
fprintf("(a) PASS  cell D part 1: %d rows, kept %d; v_out_of_range %d, fault_step %d (lead fault from t = %.1f s); kept v %.3f..%.3f V\n", ...
    side.rows_total, side.rows_kept, drops("v_out_of_range"), drops("fault_step"), side.dropped_spans(1).t_first_s, side.kept.v_min_v, side.kept.v_max_v);

% ---- (b) drive-cycle segments
cells = ["D", "E", "B", "F"];
chamber = [25, 25, 10, 40];
summary_cap = dictionary(["D", "E"], [4.846037031519101, 4.850466220823053]);
res = struct();
for k = 1:numel(cells)
    c = cells(k);
    segs = ["first_discharge", "first_full_discharge"];
    if any(c == ["D", "E"])
        segs = [segs, "first_charge", "first_full_charge"]; %#ok<AGROW>
    end
    for s = segs
        r = bms_engine.data.imperial_expt4_drive(c, Segment = s);
        u = r.summary;
        res.(c + "_" + s) = r;
        % common contract
        assert(r.t(1) == 0 && all(diff(r.t) > 0), "(b) %s %s: time not rebased or not strictly increasing", c, s);
        assert(iscolumn(r.t) && iscolumn(r.i) && iscolumn(r.v) && iscolumn(r.temp_c) && r.n == numel(r.t), "(b) %s %s: columns", c, s);
        assert(~any(isnan([r.t; r.i; r.v; r.temp_c])), "(b) %s %s: NaN in the record", c, s);
        assert(r.chamber_temperature_c == chamber(k) && r.source.doi == "10.5281/zenodo.10637534" && ...
            r.source.paper_doi == "10.1016/j.jpowsour.2024.234185" && r.source.expt == 4, "(b) %s %s: metadata", c, s);
        assert(all(strlength(r.sha256) == 64) && numel(r.sha256) == numel(r.file) && r.part == 1, "(b) %s %s: provenance", c, s);
        assert(r.capacity_ref_ah > 4.8 && r.capacity_ref_ah < 4.95 && r.r0_ref_ohm > 0.02 && r.r0_ref_ohm < 0.03, "(b) %s %s: reference values", c, s);
        if isKey(summary_cap, c)
            assert(abs(r.capacity_ref_ah - summary_cap(c)) < 1e-9, "(b) %s: capacity_ref_ah %.9f", c, r.capacity_ref_ah);
        end
        kinds = [r.blocks.kind];
        if endsWith(s, "discharge")
            % sign: the constant-current pre-discharge has negative current and falling voltage
            bcc = r.blocks(find(kinds == "cc_discharge", 1));
            w = r.t >= bcc.t_start_s & r.t <= bcc.t_end_s;
            assert(all(r.i(w) < 0) && bcc.v_end < bcc.v_start, "(b) %s %s: discharge sign", c, s);
            assert(u.ah_net < 0 && r.soc0 == 1 && any(kinds == "drive"), "(b) %s %s: net discharge from SOC 1", c, s);
            assert(u.c_rate_min < -1.3 && u.c_rate_min > -1.34 && u.c_rate_max > 0.47 && u.c_rate_max < 0.49, ...
                "(b) %s %s: C-rate range %.3f..%.3f", c, s, u.c_rate_min, u.c_rate_max);
        else
            assert(all(r.i > -0.02) && u.ah_net > 0 && kinds(1) == "cc_charge", "(b) %s %s: charge sign", c, s);
            assert(abs(u.i_cc_a - 1.5) < 0.01 && abs(u.v_end - 4.2) < 0.005, "(b) %s %s: CC 1.5 A to 4.2 V", c, s);
            assert(r.v(end) > r.v(1), "(b) %s %s: charge must raise the voltage", c, s);
        end
        switch s
            case "first_discharge"
                % from the rested full state (4 h after CC-CV to 50 mA) through one WLTP pass
                assert(u.v_rest_before > 4.17 && u.v_rest_before < 4.19 && abs(r.v(1) - u.v_rest_before) < 0.002, ...
                    "(b) %s: rested start voltage %.4f V", c, u.v_rest_before);
                assert(abs(r.t_onset_s - 30) < 1.5 && abs(u.n_wltp - 1) < 0.01, "(b) %s: onset %.1f s, WLTP passes %.3f", c, r.t_onset_s, u.n_wltp);
                assert(r.end_reason == "end of drive-cycle step" && u.v_end > 3.9 && u.v_end < 4.0, "(b) %s: end %s at %.3f V", c, r.end_reason, u.v_end);
                assert(abs(-u.ah_net / r.capacity_ref_ah - 0.226) < 0.005, "(b) %s: delivered %.4f Ah", c, -u.ah_net);
            case "first_full_discharge"
                assert(r.end_reason == "cutoff" && u.v_end <= 2.52 && u.v_min >= 2.48, "(b) %s: cut-off end %.4f V", c, u.v_end);
                frac = -u.ah_net / r.capacity_ref_ah;
                if chamber(k) == 10
                    assert(frac > 0.90 && frac < 0.95, "(b) %s: delivered %.3f of capacity_ref", c, frac);
                else
                    assert(frac > 0.96 && frac < 0.99, "(b) %s: delivered %.3f of capacity_ref", c, frac);
                end
                assert(u.n_wltp > 4.9 && u.n_wltp < 5.5, "(b) %s: WLTP passes %.3f", c, u.n_wltp);
            case "first_charge"
                % Set 1 starts with two short loops: the charge after the first WLTP pass is CC only
                assert(~u.has_cv && u.rest_after_s == 0 && startsWith(r.soc0_basis, "forward"), "(b) %s first_charge: expected CC only", c);
                assert(abs(r.soc0 - (1 + res.(c + "_first_discharge").summary.ah_net / r.capacity_ref_ah)) < 1e-3, "(b) %s: forward SOC anchor", c);
            case "first_full_charge"
                assert(u.has_cv && u.i_cv_cutoff_a > 0.045 && u.i_cv_cutoff_a < 0.055 && abs(u.v_cv - 4.2) < 0.002, ...
                    "(b) %s: CV cut-off %.4f A at %.4f V", c, u.i_cv_cutoff_a, u.v_cv);
                assert(startsWith(r.soc0_basis, "end-anchored") && abs(r.soc0 - (1 - u.ah_charged / r.capacity_ref_ah)) < 1e-9, "(b) %s: end anchor", c);
                % coulomb balance: end-anchored and forward-anchored SOC agree within 1 % of capacity
                assert(abs(r.soc0_end_anchored - r.soc0_forward) < 0.01, "(b) %s: SOC anchors differ %.4f vs %.4f", c, r.soc0_end_anchored, r.soc0_forward);
        end
    end
end
fprintf("(b) PASS  segments of cells %s\n", strjoin(cells, " "));
fprintf("    %-4s %-21s %8s %8s %9s %8s %15s %13s %7s %7s %13s %6s\n", "cell", "segment", "dur s", "net Ah", "of capref", "WLTPx", "C-rate", "V range", "v0", "v_end", "T degC", "soc0");
fn = string(fieldnames(res))';
for f = fn
    r = res.(f);
    u = r.summary;
    fprintf("    %-4s %-21s %8.1f %+8.4f %8.1f%% %8.3f %+7.3f..%+6.3f %6.3f..%5.3f %7.4f %7.4f %6.1f..%5.1f %6.4f\n", r.source.cell, r.segment, ...
        u.duration_s, u.ah_net, 100 * abs(u.ah_net) / r.capacity_ref_ah, u.n_wltp, u.c_rate_min, u.c_rate_max, u.v_min, u.v_max, ...
        u.v_start, u.v_end, u.temp_min_c, u.temp_max_c, r.soc0);
    if ~endsWith(r.segment, "discharge")
        fprintf("         charge: %.4f Ah, CC %.4f A, CV cut-off %.4f A at %.4f V, end %.4f V, rest after %.0f s, soc0 end-anchored %.4f / forward %.4f\n", ...
            u.ah_charged, u.i_cc_a, u.i_cv_cutoff_a, u.v_cv, u.v_end, u.rest_after_s, r.soc0_end_anchored, r.soc0_forward);
    end
end

% ---- (c) Expt 4 RPT0 0.1C capacity (imperial_rpt "expt4") vs the Performance Summary
for c = ["D", "E"]
    c10 = bms_engine.data.imperial_rpt("expt4", c, 0, "0.1C");
    assert(c10.source.doi == "10.5281/zenodo.10637534" && c10.source.expt == 4 && all(c10.i < 0), "(c) %s: record contract", c);
    assert(contains(c10.file, "Processed Timeseries Data/0.1C Voltage Curves/cell " + c), "(c) %s: path %s", c, c10.file);
    [~, ~, cap] = bms_engine.ident.fit_ocv(c10);
    ref = res.(c + "_first_discharge").capacity_ref_ah;
    assert(abs(cap / ref - 1) < 0.005, "(c) %s: C/10 capacity %.5f Ah vs summary %.5f Ah", c, cap, ref);
    fprintf("(c) PASS  cell %s RPT0 C/10 capacity %.5f Ah (fit_ocv), file charge %.5f Ah, Performance Summary %.5f Ah (%+.3f %%), T %.1f..%.1f degC\n", ...
        c, cap, c10.q_ah(end), ref, 100 * (cap / ref - 1), min(c10.temp_c), max(c10.temp_c));
    res.(c + "_cap_c10") = cap;
end

% ---- (d) GITT25 R0 near SOC 0.5 vs the 0.1 s resistance of the Performance Summary
for c = ["D", "E"]
    g25 = bms_engine.data.imperial_rpt("expt4", c, 0, "GITT25");
    [p25, info25] = bms_engine.data.imperial_gitt_pulses(g25, res.(c + "_cap_c10"));
    assert(info25.n_pulses == 25, "(d) %s: %d GITT25 pulses", c, info25.n_pulses);
    fit25 = bms_engine.ident.fit_pulses(p25, FitRC = false);
    [~, k50] = min(abs(fit25.soc_bp - 0.5));
    r0 = fit25.r0_ohm(k50);
    ref = res.(c + "_first_discharge").r0_ref_ohm;
    assert(abs(r0 / ref - 1) < 0.02, "(d) %s: R0 %.5f Ohm at SOC %.3f vs summary %.6f Ohm", c, r0, fit25.soc_bp(k50), ref);
    fprintf("(d) PASS  cell %s GITT25 R0 at SOC %.3f = %.5f Ohm vs Performance Summary 0.1 s resistance %.6f Ohm (%+.2f %%)\n", ...
        c, fit25.soc_bp(k50), r0, ref, 100 * (r0 / ref - 1));
end

% ---- (e) BoL inventory with the Expt 4 cells
bol = bms_engine.data.imperial_bol_cells();
bol4 = bms_engine.data.imperial_bol_cells(IncludeExpt4 = true);
e4 = bol4([bol4.soc_range] == "expt4");
assert(numel(bol) == 17 && numel(bol4) == 25 && numel(e4) == 8, "(e) cell counts %d / %d / %d", numel(bol), numel(bol4), numel(e4));
assert(isequal([e4.ageing_temperature_c], [10 10 10 25 25 40 40 40]) && all([e4.expt] == 4) && strjoin([e4.cell_id], "") == "ABCDEFGH", "(e) Expt 4 cells");
assert(all([e4.has_gitt25]) && all([e4.has_gitt5]) && all([e4.has_0p5c]), "(e) Expt 4 RPT0 files");
assert(isequal([bol([bol.soc_range] == "0-100").ageing_temperature_c], [10 10 10 25 25 40 40 40]), "(e) Expt 5 temperatures");
fprintf("(e) PASS  imperial_bol_cells: %d default, %d with IncludeExpt4 (expt4 cells %s at %s degC)\n", numel(bol), numel(bol4), ...
    strjoin([e4.cell_id], ""), mat2str([e4.ageing_temperature_c]));

% ---- (f) synthetic two-part set: concatenation, SOC anchors, error messages
syn = string(tempname);
rel = "Expt 4 - Drive Cycle Aging (Control)/Raw Data/Degradation Cycling/Set 1";
sdir = syn + "/derived/" + rel;
mkdir(sdir);
mkdir(syn + "/" + rel);
psum = syn + "/Expt 4 - Drive Cycle Aging (Control)/Summary Data/Performance Summary";
mkdir(psum);
fid = fopen(psum + "/Expt 4 - cell Z (25degC) - Processed Data.csv", "w", "n", "UTF-8");
fprintf(fid, "Ageing Sets,Age set start date,C/10 Capacity [mA h],0.1s Resistance [Ohms]\n0,,5000,0.025\n1,2020-01-01,4900,0.026\n");
fclose(fid);
% part 1: rest, CC charge, CV (no discharge); part 2 starts 3600 s later
t1 = (0:299)';
i1 = [zeros(100, 1); 1.5 * ones(100, 1); linspace(1.5, 0.04, 100)'];
v1 = [3.6 * ones(100, 1); linspace(3.7, 4.2, 100)'; 4.2 * ones(100, 1)];
ns1 = [zeros(100, 1); ones(100, 1); 2 * ones(100, 1)];
t2 = (0:1649)';
i2 = [1.5 * ones(100, 1); linspace(1.5, 0.04, 100)'; zeros(800, 1); -5 * ones(50, 1); repmat([-2; 1], 150, 1); ...
    1.5 * ones(100, 1); linspace(1.5, 0.04, 100)'; zeros(100, 1)];
v2 = [linspace(4.0, 4.2, 100)'; 4.2 * ones(100, 1); 4.18 * ones(800, 1); linspace(4.0, 3.9, 50)'; linspace(3.88, 3.5, 300)'; ...
    linspace(3.6, 4.2, 100)'; 4.2 * ones(100, 1); 4.17 * ones(100, 1)];
ns2 = [1 * ones(100, 1); 2 * ones(100, 1); 3 * ones(800, 1); 4 * ones(50, 1); 5 * ones(300, 1); 6 * ones(100, 1); 7 * ones(100, 1); 8 * ones(100, 1)];
base1 = "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell Z_CZ1";
base2 = "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell Z  (part 2)_CZ1";
write_part(sdir + "/" + base1, t1, i1, v1, ns1, "2020-01-01T00:00:00");
write_part(sdir + "/" + base2, t2, i2, v2, ns2, "2020-01-01T01:00:00");
rd = bms_engine.data.imperial_expt4_drive("z", Root = syn);
assert(rd.part == 2 && numel(rd.file) == 2 && rd.idx_range(1) == 300 + 971 && abs(rd.t_range(1) - (3600 + 970)) < 1e-9, ...
    "(f) concatenation: part %d, idx %s, t %s", rd.part, mat2str(rd.idx_range), mat2str(rd.t_range));
assert(rd.t_onset_s == 30 && rd.soc0 == 1 && rd.end_reason == "end of drive-cycle step" && rd.capacity_ref_ah == 5 && rd.r0_ref_ohm == 0.025, "(f) discharge record");
% forward ZOH over the record: the current of its last sample (+1 A) holds beyond the record
ah_rec = (50 * 5 + 150 * 1 + 1) / 3600;
ah_dis = (50 * 5 + 150 * 1) / 3600;          % discharge onset to charge onset
assert(abs(-rd.summary.ah_net - ah_rec) < 1e-12, "(f) ZOH integral %.6f vs %.6f", -rd.summary.ah_net, ah_rec);
rc = bms_engine.data.imperial_expt4_drive("Z", Root = syn, Segment = "first_charge");
assert(rc.summary.has_cv && rc.summary.rest_after_s == 99 && startsWith(rc.soc0_basis, "end-anchored"), "(f) charge record");
assert(abs(rc.soc0 - (1 - rc.summary.ah_charged / 5)) < 1e-12 && abs(rc.soc0_forward - (1 - ah_dis / 5)) < 1e-12, "(f) SOC anchors");
try
    bms_engine.data.imperial_expt4_drive("Y", Root = syn);
    error("test:unreachable", "missing cell did not raise");
catch err
    assert(err.identifier == "bms_engine:data:missingFile", "(f) missing cell: %s", err.message);
end
fid = fopen(syn + "/" + rel + "/NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell Z (part 3)_CZ1.mpr", "w");
fclose(fid);
try
    bms_engine.data.imperial_expt4_drive("Z", Root = syn);
    error("test:unreachable", "unconverted part did not raise");
catch err
    assert(err.identifier == "bms_engine:data:notConverted" && contains(err.message, "tools/convert_mpr.py"), "(f) unconverted part: %s", err.message);
end
rmdir(syn, "s");
fprintf("(f) PASS  synthetic two-part set: segment in part 2 at t = %.0f s, ZOH charge, SOC anchors, missingFile / notConverted errors\n", rd.t_range(1));

fprintf("test_data_expt4: ALL PASS\n");


function write_part(base, t, i, v, ns, start)
fid = fopen(base + ".csv", "w", "n", "UTF-8");
fprintf(fid, "t_s,i_a,v_v,temp_c,ns,half_cycle,flags,row\n");
fprintf(fid, "%.4f,%.7f,%.6f,%.3f,%d,%d,%d,%d\n", [t, i, v, 25 * ones(size(t)), ns, zeros(size(t)), zeros(size(t)), (0:numel(t) - 1)']');
fclose(fid);
side = struct("rows_kept", numel(t), "source_sha256", repmat('0', 1, 64), "start_datetime", start);
fid = fopen(base + ".json", "w", "n", "UTF-8");
fprintf(fid, "%s", jsonencode(side));
fclose(fid);
end
