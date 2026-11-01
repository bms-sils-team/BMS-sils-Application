% Cross-check loaders on the public reference data (not the M50T): one Chen et al. 2020 LG M50
% cell (Zenodo 4032561) and the two experimental CTU Prague LG M50LT files (Zenodo 17348838).
% Checks monotone time, a plausible voltage window, the +charge/-discharge sign convention and
% prints the constant-current discharge segments found. ASCII output only (cp949 console).
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_data_crosscheck.m')"

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
data_root = bms_engine.data.data_root();
assert(isfolder(fullfile(data_root, "zenodo_4032561")), "data folder missing: %s", fullfile(data_root, "zenodo_4032561"));

v_lo = 2.4;
v_hi = 4.3;

% ---------------------------------------------------------------- Chen et al. 2020, cell 2
rec = bms_engine.data.chen2020(2, DataRoot=data_root);
fprintf("chen2020 cell 2: %s\n  n=%d rows (%d duplicate timestamps dropped), t %.0f..%.0f s, sha256 %s\n", ...
    rec.file, rec.n, rec.n_dropped, rec.t(1), rec.t(end), rec.sha256);
fprintf("  columns: time='%s' [%s], current='%s' [%s], voltage='%s' [%s], mode='%s', step='%s', cycle='%s'\n", ...
    rec.columns.time, rec.columns.units.time, rec.columns.current, rec.columns.units.current, ...
    rec.columns.voltage, rec.columns.units.voltage, rec.columns.mode, rec.columns.step, rec.columns.cycle);
assert(rec.t(1) == 0 && all(diff(rec.t) > 0), "chen: time not strictly increasing");
assert(min(rec.v) >= v_lo && max(rec.v) <= v_hi, "chen: voltage out of %.1f..%.1f V (%.3f..%.3f)", v_lo, v_hi, min(rec.v), max(rec.v));
assert(all(isfinite(rec.i)) && all(isfinite(rec.v)), "chen: non-finite samples");
assert(any(rec.i < -0.4) && any(rec.i > 0.4), "chen: expected both charge and discharge current");
assert(all(rec.i(rec.mode == "D") <= 0) && all(rec.i(rec.mode == "C") >= 0), "chen: sign does not follow the Md column");
assert(mean(rec.temp_c, "omitnan") > 15 && mean(rec.temp_c, "omitnan") < 40, "chen: implausible cell temperature");
fprintf("  i %.3f..%.3f A, v %.4f..%.4f V, temp_c mean %.1f degC, steps %d..%d\n", ...
    min(rec.i), max(rec.i), min(rec.v), max(rec.v), mean(rec.temp_c, "omitnan"), min(rec.step), max(rec.step));

% every discharge segment must show falling voltage and a believable capacity
seg = rec.segments;
assert(numel(seg) >= 4, "chen: expected at least 4 CC discharge segments, found %d", numel(seg));
fprintf("  %d constant-current discharge segments:\n", numel(seg));
fprintf("   %4s %6s %9s %8s %7s %7s %7s %5s\n", "step", "C-rate", "i_mean_A", "dur_s", "v_start", "v_end", "Ah", "full");
for k = 1:numel(seg)
    s = seg(k);
    fprintf("   %4d %6.2f %9.3f %8.0f %7.3f %7.3f %7.3f %5d\n", s.step, s.c_rate, s.i_mean_a, s.duration_s, s.v_start, s.v_end, s.ah_discharged, s.from_full);
    assert(s.v_end < s.v_start, "chen: discharge segment %d does not lower the voltage", k);
    assert(s.i_mean_a < 0, "chen: discharge segment %d has positive current", k);
end
full = seg([seg.from_full]);
rates = sort([full.c_rate]);
assert(numel(full) == 4, "chen: expected 4 full discharges (0.1C, 0.5C, 1C, 1.5C), found %d", numel(full));
assert(all(abs(rates - [0.1, 0.5, 1.0, 1.5]) < 0.02), "chen: full-discharge C-rates are %s", mat2str(rates, 3));
c10 = full([full.c_rate] < 0.2);
assert(c10.ah_discharged > 4.8 && c10.ah_discharged < 5.2, "chen: C/10 capacity %.3f Ah implausible", c10.ah_discharged);
fprintf("  C/10 discharge capacity %.3f Ah (cycle %d), 1.5C capacity %.3f Ah\n", c10.ah_discharged, rec.cycle(c10.idx_start), full(end).ah_discharged);

% ---------------------------------------------------------------- CTU 2025, files 1 and 2
kinds = strings(1, 2);
for f = 1:2
    rec = bms_engine.data.ctu2025(f, DataRoot=data_root);
    kinds(f) = rec.kind;
    fprintf("ctu2025 file %d: %s\n  kind=%s (%s), n=%d, t %.1f..%.1f s (raw clock starts at %.1f s), sha256 %s\n", ...
        f, rec.file, rec.kind, rec.source.description, rec.n, rec.t(1), rec.t(end), rec.t0_raw_s, rec.sha256);
    assert(rec.source.readme_found, "ctu: file %d not described in the ReadMe", f);
    assert(rec.is_experimental, "ctu: file %d should be experimental", f);
    assert(rec.t(1) == 0 && all(diff(rec.t) > 0), "ctu: time not strictly increasing in file %d", f);
    assert(min(rec.v) >= v_lo && max(rec.v) <= v_hi, "ctu: voltage out of %.1f..%.1f V in file %d", v_lo, v_hi, f);
    assert(all(isfinite(rec.i)) && all(isfinite(rec.v)), "ctu: non-finite samples in file %d", f);
    ah = trapz(rec.t, rec.i) / 3600;
    fprintf("  i %.3f..%.3f A, v %.4f..%.4f V, net %.3f Ah, median dt %.1f s\n", min(rec.i), max(rec.i), min(rec.v), max(rec.v), ah, median(diff(rec.t)));
    if rec.kind == "cc_charge"
        assert(ah > 0 && rec.v(end) > rec.v(1) && max(rec.i) > 1.5, "ctu: charge file has wrong sign or shape");
        assert(min(rec.i) >= 0, "ctu: charge file carries discharge current");
    else
        assert(rec.kind == "wltc_discharge", "ctu: file 2 should be the WLTC discharge, got %s", rec.kind);
        assert(ah < -3 && rec.v(end) < rec.v(1), "ctu: WLTC discharge has wrong sign (net %.3f Ah)", ah);
        assert(max(rec.i) > 1, "ctu: WLTC should contain regenerative (positive) current");
        assert(rec.t0_raw_s > 0, "ctu: file 2 is expected to start at a non-zero clock time");
    end
end
assert(isequal(kinds, ["cc_charge", "wltc_discharge"]), "ctu: kinds %s", strjoin(kinds, ","));

% the remaining files classify without error (profile and simulations)
for f = 3:9
    r = bms_engine.data.ctu2025(f, DataRoot=data_root, Hash=false);
    fprintf("ctu2025 file %d: kind=%s model=%s n=%d (%s)\n", f, r.kind, r.model, r.n, r.source.description);
    assert(~r.is_experimental && r.kind ~= "unknown", "ctu: file %d classified as %s", f, r.kind);
end

fprintf("test_data_crosscheck: PASS\n");
