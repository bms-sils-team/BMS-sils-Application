% Harness-cache integrity and DUT failure classes of the closed loop (gap G4 of the capability
% check of 2026-11-03, docs/capability_status.md; the error classes serve gap G3).
%
%   matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_harness_cache_integrity.m')"
%
% Team firmware fixtures: the capability check's copies ok, broken_hal and broken_noentry,
% copied into a new temporary folder, from the folder in the environment variable
% BMS_TEAM_FW_FIXTURES, else the K2 work folder of 2026-11-03 on the demo laptop, else
% tests/fixtures/team_fw (the same variants in the repository); where none exists the test
% generates equivalent fixtures from dut/examples/protection_v2. Two more are generated here:
% a bms_dut_v2.h that declares the entry with three float arguments, and one with double scalar
% inputs (the check's "sigmismatch" moved into the header).
%
% Part A, the shared cache engine/harness on the 3S4P demo topology, through bms_engine.run_job
% (coverage off, the 12 s COV job of engine/tests/jobs/smoke_cov_3s4p.json):
%   A1 the shipped example DUT runs (its keyed harness is built if it is not cached yet);
%   A2 the correct team copy "ok" builds its OWN keyed harness and runs; its signals.csv equals
%      the example's (same behaviour), the example's harness files are unchanged;
%   A2b a header of the cached ok copy gets an #error (headers are not in the DUT key): the
%      cached harness is taken, the custom-code build fails during the simulation ->
%      dut_build_failed, the cache entry unchanged; the header is restored for A10;
%   A3 "broken_hal" (includes an STM32 HAL header): engine_status error, error_class
%      dut_build_failed, an English one-line error_reason with the compiler line (C1083,
%      stm32f4xx_hal.h), no hyperlink tag in error / error_report; no model file and no sidecar
%      for its key, no build folder left, no model of that name loaded;
%   A4 "broken_noentry" (the entry only in a comment): dut_interface;
%   A5 the entry name of the descriptor is not declared in bms_dut_v2.h: dut_interface;
%   A6 a bms_dut_v2.h declaring the entry with three float arguments: dut_interface (port layout);
%   A7 a bms_dut_v2.h with double scalar inputs: dut_interface (port layout);
%   A8 a source file that does not exist: dut_missing_source, nothing built;
%   A9 the example again: cached (harness_built false), the same harness file and sidecar
%      bytes as after A1, the same signals.csv as A1;
%   A10 the ok copy again: cached, runs, the same signals.csv as A2;
%   and no keyed model in the cache without its sidecar or smaller than 100 kB (the empty model
%   the old builder left after a failed build was 25,557 bytes; a harness is over 200 kB).
% Part B, a temporary cache folder, 1S1P, bms_engine.build_harness directly: the cache bound
%   (least recently used removed first; never the model in use, one loaded in this session or
%   one used in the last 15 minutes; a keyed model without its sidecar and a sidecar without
%   its model removed; files of the earlier naming never touched) and the DUT key (independent
%   of the path spelling, changed by the source location and by the source content).
% Cleanup: the cache entries created for the temporary team copies are removed from
% engine/harness; the example's entry stays (it is the demo harness).
% Writes runs/harness_cache_integrity/summary.json.

repo = bms_engine.repo_root();
addpath(fullfile(repo, "engine"));
fprintf("MATLAB %s\n", version);
t_all = tic;
cache = fullfile(repo, "engine", "harness");
tmp = string(tempname);
mkdir(tmp);
team_models = strings(1, 0);   % cache entries of the temporary team copies (removed at the end)
part_b_models = strings(1, 0);
try
    % ---- fixtures
    fw_src = string(getenv("BMS_TEAM_FW_FIXTURES"));
    if strlength(fw_src) == 0
        fw_src = "C:/Users/hyuns/AppData/Local/Temp/claude/C--Users-hyuns/cc986323-c597-4128-989b-39f3f76d5ebc/scratchpad/capcheck/k2/team_fw";
        if ~has_variants(fw_src)
            fw_src = fullfile(repo, "tests", "fixtures", "team_fw");   % the same variants kept in the repository
        end
    end
    fw = fullfile(tmp, "team_fw");
    fixtures_origin = make_fixtures(fw, fw_src, repo);
    fprintf("fixtures: %s -> %s\n", fixtures_origin, fw);
    team = @(v, entry) struct("entry", entry, "sources", fullfile(fw, v, "Core", "Src", "team_bms_protect.c"), ...
        "include_dirs", fullfile(fw, v, "Core", "Inc"));
    ex_rel = struct("entry", "bms_dut_step_v2", "sources", "dut/examples/protection_v2/bms_protection_v2.c", ...
        "include_dirs", "dut/interface");
    ex_abs = struct("entry", "bms_dut_step_v2", "sources", fullfile(repo, ex_rel.sources), ...
        "include_dirs", fullfile(repo, ex_rel.include_dirs));
    ok = team("ok", "bms_dut_step_v2");
    base = jsondecode(fileread(fullfile(repo, "engine", "tests", "jobs", "smoke_cov_3s4p.json")));
    base.sim.coverage = false;
    k_ex = bms_engine.build_harness(3, 4, ex_abs, KeyOnly = true);
    k_ok = bms_engine.build_harness(3, 4, ok, KeyOnly = true);
    team_models(end + 1) = k_ok.model;
    assert(k_ex.model ~= k_ok.model, "the team copy and the example share the key %s", k_ex.dut_key);
    fprintf("example harness %s, team copy harness %s\n", k_ex.model, k_ok.model);
    cases = struct("name", {}, "status", {}, "error_class", {}, "error_reason", {}, "harness_status", {}, ...
        "harness_file", {}, "wall_s", {});

    % ---- A1: the shipped example
    [r1, o1] = run_case(tmp, base, "A1_example", ex_rel);
    cases(end + 1) = case_row("A1_example", r1);
    assert(r1.engine_status == "ok", "A1: the example did not run: %s", r1.error_reason);
    assert(r1.harness.file == k_ex.file && r1.model == k_ex.model, "A1: unexpected harness %s", r1.harness.file);
    assert(r1.harness.dut_key == k_ex.dut_key && r1.dut.dut_key == k_ex.dut_key, "A1: DUT key not recorded");
    assert(r1.model_sha256 == r1.harness.file_sha256 && strlength(r1.model_sha256) == 64, "A1: model hash not recorded");
    ex_state = entry_state(k_ex.file, k_ex.sidecar);
    fprintf("A1 example: harness %s (%s), %d ticks, wall %.1f s\n", r1.harness.status, r1.model, r1.ticks, r1.wall_s);

    % ---- A2: the correct team copy builds its own harness
    [r2, o2] = run_case(tmp, base, "A2_team_ok", ok);
    cases(end + 1) = case_row("A2_team_ok", r2);
    assert(r2.engine_status == "ok", "A2: the ok team copy did not run: %s", r2.error_reason);
    assert(r2.harness.status == "built" && r2.harness_built, "A2: the team copy's harness was not built fresh");
    assert(r2.harness.file == k_ok.file, "A2: the team copy used %s", r2.harness.file);
    assert(isequal(entry_state(k_ex.file, k_ex.sidecar), ex_state), "A2: the team build changed the example's harness");
    assert(same_table(fullfile(o1, "signals.csv"), fullfile(o2, "signals.csv")), "A2: the ok copy behaves differently from the example");
    fprintf("A2 team ok: harness built in %.1f s (%s), signals.csv equal to the example's\n", r2.harness.build_s, r2.model);
    ok_state = entry_state(k_ok.file, k_ok.sidecar);

    % ---- A2b: a header of the cached team copy stops compiling (headers are not in the key): the
    % cached harness is taken, Simulink's custom-code build fails during the simulation, and the
    % cache entry stays valid; the header is restored afterwards
    ok_hdr = fullfile(fw, "ok", "Core", "Inc", "bms_dut_v2.h");
    hdr_text = fileread(ok_hdr);
    write_text(ok_hdr, string(hdr_text) + newline + "#error header broken by test_harness_cache_integrity" + newline);
    [rb, ~] = run_case(tmp, base, "A2b_team_header_broken", ok);
    write_text(ok_hdr, hdr_text);
    cases(end + 1) = case_row("A2b_team_header_broken", rb);
    fprintf("A2b_team_header_broken: %s / %s (%.1f s)\n  %s\n", rb.engine_status, rb.error_class, rb.wall_s, rb.error_reason);
    assert(rb.engine_status == "error" && rb.error_class == "dut_build_failed", "A2b: class %s: %s", rb.error_class, rb.error_reason);
    assert(is_english_line(rb.error_reason) && ~contains(rb.error_report, "href="), "A2b: error_reason is not one English line");
    assert(rb.harness.file == k_ok.file && rb.harness.status == "cached", "A2b: the cached harness was not the one taken");
    assert(isequal(entry_state(k_ok.file, k_ok.sidecar), ok_state), "A2b: the failed custom-code build changed the cache entry");

    % ---- A3..A8: DUT build / interface / missing-file failures leave the cache alone
    team_states = @() [entry_state(k_ex.file, k_ex.sidecar), entry_state(k_ok.file, k_ok.sidecar)];
    states_before = team_states();
    fails = struct("name", {}, "dut", {}, "class", {}, "must", {});
    fails(end + 1) = struct("name", "A3_broken_hal", "dut", team("broken_hal", "bms_dut_step_v2"), ...
        "class", "dut_build_failed", "must", {["C1083", "stm32f4xx_hal.h", "team_bms_protect.c("]});
    fails(end + 1) = struct("name", "A4_broken_noentry", "dut", team("broken_noentry", "bms_dut_step_v2"), ...
        "class", "dut_interface", "must", {["bms_dut_step_v2", "CustomCodeUndefinedFcnFilteredOut"]});
    fails(end + 1) = struct("name", "A5_entry_not_declared", "dut", team("broken_noentry", "TeamBms_ProtectionStep"), ...
        "class", "dut_interface", "must", {["TeamBms_ProtectionStep", "InvalidFunctionName"]});
    fails(end + 1) = struct("name", "A6_header_3_args", "dut", team("proto3", "bms_dut_step_v2"), ...
        "class", "dut_interface", "must", {["3 arguments", "v2 interface"]});
    fails(end + 1) = struct("name", "A7_header_double_inputs", "dut", team("dbl", "bms_dut_step_v2"), ...
        "class", "dut_interface", "must", {["double", "v2 interface"]});
    missing = ok;
    missing.sources = fullfile(fw, "ok", "Core", "Src", "team_bms_protekt.c");
    fails(end + 1) = struct("name", "A8_missing_source", "dut", missing, "class", "dut_missing_source", ...
        "must", {["team_bms_protekt.c", "not found"]});
    for f = fails
        [r, ~] = run_case(tmp, base, f.name, f.dut);
        cases(end + 1) = case_row(f.name, r); %#ok<SAGROW>
        fprintf("%s: %s / %s (%.1f s)\n  %s\n", f.name, r.engine_status, r.error_class, r.wall_s, r.error_reason);
        assert(r.engine_status == "error" && r.error_class == f.class, "%s: class %s, expected %s", f.name, r.error_class, f.class);
        for m = f.must
            assert(contains(r.error_reason, m), "%s: the reason does not name '%s': %s", f.name, m, r.error_reason);
        end
        assert(is_english_line(r.error_reason), "%s: error_reason is not one ASCII line: %s", f.name, r.error_reason);
        assert(~contains(r.error, "<a") && ~contains(r.error_report, "href="), "%s: a hyperlink tag is left", f.name);
        if f.class ~= "dut_missing_source"
            kf = bms_engine.build_harness(3, 4, f.dut, KeyOnly = true);
            assert(r.harness.status == "failed" && r.harness.file == kf.file && r.harness.dut_key == kf.dut_key, ...
                "%s: result.json does not name the harness it could not build", f.name);
            assert(~isfile(kf.file) && ~isfile(kf.sidecar), "%s: a failed build left %s or its sidecar", f.name, kf.file);
            assert(~bdIsLoaded(char(kf.model)), "%s: the failed model %s is still loaded", f.name, kf.model);
            left = dir(fullfile(tempdir, "bms_engine_harness_build", kf.model + "_*"));
            assert(isempty(left), "%s: build folder left: %s", f.name, strjoin(string({left.name}), ", "));
            assert(r.dut.dut_key == kf.dut_key, "%s: the DUT key is not recorded", f.name);
        else
            assert(~isfield(r, "harness") && r.wall_s < 30, "%s: a missing source must stop before any build", f.name);
        end
        if f.name == "A3_broken_hal"
            assert(isfield(r, "error_compiler_line") && contains(r.error_compiler_line, "C1083"), "A3: no compiler line");
        end
        assert(isequal(team_states(), states_before), "%s: the failure changed the example's or the ok copy's harness", f.name);
    end

    % ---- A9 / A10: both cached harnesses still run, unchanged
    [r9, o9] = run_case(tmp, base, "A9_example_again", ex_rel);
    cases(end + 1) = case_row("A9_example_again", r9);
    assert(r9.engine_status == "ok" && ~r9.harness_built && r9.harness.status == "cached", "A9: the example's harness was not reused");
    assert(r9.harness.file == k_ex.file && r9.model_sha256 == ex_state.slx_sha256, "A9: the example ran another harness");
    assert(isequal(entry_state(k_ex.file, k_ex.sidecar), ex_state), "A9: the example's harness changed");
    assert(same_table(fullfile(o1, "signals.csv"), fullfile(o9, "signals.csv")), "A9: the example's signals changed");
    [r10, o10] = run_case(tmp, base, "A10_team_ok_again", ok);
    cases(end + 1) = case_row("A10_team_ok_again", r10);
    assert(r10.engine_status == "ok" && ~r10.harness_built && r10.harness.status == "cached", "A10: the ok copy's harness was not reused");
    assert(same_table(fullfile(o2, "signals.csv"), fullfile(o10, "signals.csv")), "A10: the ok copy's signals changed");
    fprintf("A9 / A10: both cached harnesses reused (%.1f s, %.1f s), signals unchanged\n", r9.wall_s, r10.wall_s);
    E = keyed_entries(cache);
    for e = E
        assert(e.has_sidecar, "the cache holds %s without its sidecar", e.name);
        assert(e.bytes > 100e3, "the cache holds a model of %d bytes: %s", e.bytes, e.name);
    end
    fprintf("cache %s: %d keyed harnesses, each with its sidecar and > 100 kB\n", cache, numel(E));

    % ---- Part B: the bound, in a temporary cache folder (1S1P)
    cdir = fullfile(tmp, "cache_b");
    mkdir(cdir);
    fake = @(n) "bms_harness_1s1p_" + n;
    fake_entry(cdir, fake("000000a1"), 3, true);
    fake_entry(cdir, fake("000000a2"), 2, true);
    fake_entry(cdir, fake("000000a3"), 1, true);
    fake_entry(cdir, fake("000000a4"), 0, true);    % used just now: may be in use by another session
    fake_entry(cdir, fake("000000b1"), 2, false);   % a model without its sidecar
    write_text(fullfile(cdir, fake("000000c1") + ".json"), "{}");   % a sidecar without its model
    set_age(fullfile(cdir, fake("000000c1") + ".json"), 2);
    fake_entry(cdir, "bms_harness_1s1p", 5, true);  % the earlier naming
    legacy_state = @() {entry_state(fullfile(cdir, "bms_harness_1s1p.slx"), fullfile(cdir, "bms_harness_1s1p.json")), ...
        file_time(fullfile(cdir, "bms_harness_1s1p.slx")), file_time(fullfile(cdir, "bms_harness_1s1p.json"))};
    legacy = legacy_state();
    hb1 = bms_engine.build_harness(1, 1, ex_abs, Directory = cdir, CacheLimit = 2);
    part_b_models(end + 1) = hb1.model;
    assert(hb1.built && bdIsLoaded(char(hb1.model)), "B1: the example was not built");
    assert(isequal(sort(string(hb1.cache.evicted)), sort(fake(["000000a1", "000000a2", "000000a3", "000000b1", "000000c1"]))), ...
        "B1: evicted %s", strjoin(string(hb1.cache.evicted), ", "));
    kept = keyed_entries(cdir);
    assert(isequal(sort([kept.name]), sort([hb1.model, fake("000000a4")])), "B1: wrong entries kept: %s", strjoin([kept.name], ", "));
    assert(~isfile(fullfile(cdir, fake("000000c1") + ".json")), "B1: the sidecar without a model was kept");
    set_age(fullfile(cdir, fake("000000a4") + ".json"), 1);
    set_age(hb1.sidecar, 2);
    ok_b = bms_engine.build_harness(1, 1, ok, Directory = cdir, CacheLimit = 1);
    part_b_models(end + 1) = ok_b.model;
    assert(ok_b.built, "B2: the ok copy was not built");
    assert(isequal(string(ok_b.cache.evicted), fake("000000a4")), "B2: evicted %s", strjoin(string(ok_b.cache.evicted), ", "));
    assert(isfile(hb1.file) && isfile(hb1.sidecar), "B2: a harness loaded in this session was removed");
    close_system(char(hb1.model), 0);
    set_age(hb1.sidecar, 2);
    ok_b2 = bms_engine.build_harness(1, 1, ok, Directory = cdir, CacheLimit = 1);
    assert(~ok_b2.built && ok_b2.status == "cached", "B3: the ok copy's harness was not reused");
    assert(isequal(string(ok_b2.cache.evicted), hb1.model) && ~isfile(hb1.file) && ~isfile(hb1.sidecar), ...
        "B3: the least recently used harness was not removed");
    assert(same_file(get_param(char(ok_b2.model), "FileName"), ok_b2.file), "B3: the model was not loaded from its cache file");
    assert(isequal(legacy_state(), legacy), "B: a file of the earlier naming was touched");
    % the DUT key: path spelling does not matter; location and content do
    alt = struct("entry", "bms_dut_step_v2", "sources", strrep(ex_abs.sources, "\", "/"), "include_dirs", ex_abs.include_dirs + filesep);
    k_alt = bms_engine.build_harness(1, 1, alt, KeyOnly = true);
    assert(k_alt.model == hb1.model, "B4: the path spelling changed the key");
    kdir = fullfile(tmp, "keycheck");
    mkdir(kdir);
    copyfile(ex_abs.sources, fullfile(kdir, "bms_protection_v2.c"));
    moved = ex_abs;
    moved.sources = fullfile(kdir, "bms_protection_v2.c");
    k_moved = bms_engine.build_harness(1, 1, moved, KeyOnly = true);
    assert(k_moved.model ~= hb1.model && k_moved.source_sha256 == hb1.source_sha256, "B4: same content at another path must get another key");
    write_text(moved.sources, fileread(moved.sources) + newline + "/* edited */" + newline);
    k_edited = bms_engine.build_harness(1, 1, moved, KeyOnly = true);
    assert(k_edited.model ~= k_moved.model, "B4: a source edit must change the key");
    fprintf("B: bound and key checks passed (B1 evicted 5, B2 kept the loaded harness, B3 evicted it once closed)\n");
    close_system(char(ok_b2.model), 0);
catch err
    cleanup(cache, team_models, part_b_models, tmp);
    rethrow(err);
end
cleanup(cache, team_models, part_b_models, tmp);

summary = struct("created_utc", string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'")), ...
    "matlab", string(version), "fixtures", fixtures_origin, ...
    "example_harness", struct("model", k_ex.model, "file", k_ex.file, "slx_sha256", ex_state.slx_sha256, ...
        "sidecar_sha256", ex_state.json_sha256, "status_in_A1", r1.harness.status), ...
    "team_ok_harness", struct("model", k_ok.model, "built_in_A2_s", r2.harness.build_s, "removed_after_test", true), ...
    "cases", cases, "part_b", "passed", "elapsed_s", round(toc(t_all), 1));
out_dir = fullfile(repo, "runs", "harness_cache_integrity");
if ~isfolder(out_dir)
    mkdir(out_dir);
end
write_text(fullfile(out_dir, "summary.json"), jsonencode(summary, "PrettyPrint", true));
fprintf("PASS: harness cache integrity and DUT failure classes (%.1f s) -> %s\n", toc(t_all), fullfile(out_dir, "summary.json"));


function tf = has_variants(src)
tf = all(arrayfun(@(v) isfolder(fullfile(src, v)), ["ok", "broken_hal", "broken_noentry"]));
end


function origin = make_fixtures(fw, src, repo)
% ok / broken_hal / broken_noentry from the capability check, else generated from the example;
% proto3 and dbl (headers that declare the entry with another prototype) always generated.
mkdir(fw);
if has_variants(src)
    for v = ["ok", "broken_hal", "broken_noentry"]
        copyfile(fullfile(src, v), fullfile(fw, v));
    end
    origin = "copied from " + src;
else
    ex_c = string(fileread(fullfile(repo, "dut", "examples", "protection_v2", "bms_protection_v2.c")));
    for v = ["ok", "broken_hal", "broken_noentry"]
        mkdir(fullfile(fw, v, "Core", "Src"));
        mkdir(fullfile(fw, v, "Core", "Inc"));
        copyfile(fullfile(repo, "dut", "interface", "bms_dut_v2.h"), fullfile(fw, v, "Core", "Inc", "bms_dut_v2.h"));
    end
    write_text(fullfile(fw, "ok", "Core", "Src", "team_bms_protect.c"), ...
        "/* team copy of the v2 example DUT (generated by the test) */" + newline + ex_c);
    write_text(fullfile(fw, "broken_hal", "Core", "Src", "team_bms_protect.c"), ...
        "#include ""stm32f4xx_hal.h""   /* team code pulls in the MCU HAL */" + newline + ex_c);
    write_text(fullfile(fw, "broken_noentry", "Core", "Src", "team_bms_protect.c"), ...
        "/* entry renamed: bms_dut_step_v2 is named only in this comment */" + newline + ...
        regexprep(ex_c, "\<bms_dut_step_v2\s*\(", "TeamBms_ProtectionStep("));
    origin = "generated from dut/examples/protection_v2 (" + src + " not found)";
end
ok_c = fileread(fullfile(fw, "ok", "Core", "Src", "team_bms_protect.c"));
mkdir(fullfile(fw, "proto3", "Core", "Src"));
mkdir(fullfile(fw, "proto3", "Core", "Inc"));
write_text(fullfile(fw, "proto3", "Core", "Inc", "bms_dut_v2.h"), strjoin(["#ifndef BMS_DUT_V2_H", "#define BMS_DUT_V2_H", ...
    "int bms_dut_step_v2(float max_group_voltage_v, float min_group_voltage_v, float pack_current_a);", "#endif", ""], newline));
write_text(fullfile(fw, "proto3", "Core", "Src", "team_bms_protect.c"), strjoin(["#include ""bms_dut_v2.h""", ...
    "int bms_dut_step_v2(float max_group_voltage_v, float min_group_voltage_v, float pack_current_a)", ...
    "{", "    return (int)(max_group_voltage_v + min_group_voltage_v + pack_current_a);", "}", ""], newline));
hdr = string(fileread(fullfile(repo, "dut", "interface", "bms_dut_v2.h")));
dbl = regexprep(hdr, "int\s+bms_dut_step_v2\s*\(\s*float\s+max_group_voltage_v\s*,\s*float\s+min_group_voltage_v\s*,\s*" + ...
    "float\s+pack_current_a\s*,\s*float\s+temperature_c", ...
    "int bms_dut_step_v2(double max_group_voltage_v, double min_group_voltage_v, double pack_current_a, double temperature_c");
assert(dbl ~= hdr, "the double-input header could not be generated from dut/interface/bms_dut_v2.h");
mkdir(fullfile(fw, "dbl", "Core", "Src"));
mkdir(fullfile(fw, "dbl", "Core", "Inc"));
write_text(fullfile(fw, "dbl", "Core", "Inc", "bms_dut_v2.h"), dbl);
write_text(fullfile(fw, "dbl", "Core", "Src", "team_bms_protect.c"), ok_c);
end


function [r, od] = run_case(tmp, base, name, dut)
% One run_job call; returns result.json as Python reads it.
job = base;
job.id = "JOB-HARNESS-CACHE-" + upper(name);
job.dut.entry = dut.entry;
job.dut.sources = cellstr(dut.sources);
job.dut.include_dirs = cellstr(dut.include_dirs);
jf = fullfile(tmp, "job_" + name + ".json");
write_text(jf, jsonencode(job, "PrettyPrint", true));
od = fullfile(tmp, "out_" + name);
bms_engine.run_job(jf, od);
r = jsondecode(fileread(fullfile(od, "result.json")));
for f = ["engine_status", "error", "error_class", "error_reason", "error_report", "model", "model_sha256"]
    if isfield(r, f)
        r.(f) = string(r.(f));
    end
end
if isfield(r, "harness")
    for f = ["file", "status", "dut_key", "file_sha256"]
        r.harness.(f) = string(r.harness.(f));
    end
end
if isfield(r, "dut")
    r.dut.dut_key = string(r.dut.dut_key);
end
end


function row = case_row(name, r)
row = struct("name", string(name), "status", r.engine_status, "error_class", r.error_class, ...
    "error_reason", r.error_reason, "harness_status", "", "harness_file", "", "wall_s", r.wall_s);
if isfield(r, "harness")
    row.harness_status = r.harness.status;
    row.harness_file = r.harness.file;
end
end


function s = entry_state(slx, side)
s = struct("slx_sha256", "", "json_sha256", "", "slx_bytes", 0);
if isfile(slx)
    d = dir(slx);
    s.slx_sha256 = bms_engine.sha256_files(slx);
    s.slx_bytes = d.bytes;
end
if isfile(side)
    s.json_sha256 = bms_engine.sha256_files(side);
end
end


function t = file_time(f)
t = struct("file", string(f), "ms", double(java.io.File(char(f)).lastModified()));
end


function E = keyed_entries(dirc)
E = struct("name", {}, "has_sidecar", {}, "bytes", {});
L = dir(fullfile(dirc, "bms_harness_*.slx"));
for k = 1:numel(L)
    nm = string(erase(L(k).name, ".slx"));
    if ~isempty(regexp(nm, "^bms_harness_\d+s\d+p_[0-9a-f]{8}$", "once"))
        E(end + 1) = struct("name", nm, "has_sidecar", isfile(fullfile(dirc, nm + ".json")), "bytes", L(k).bytes); %#ok<AGROW>
    end
end
end


function fake_entry(dirc, name, days_ago, with_sidecar)
% A stand-in cache entry: never loaded, only listed, aged and removed by the bound.
write_text(fullfile(dirc, name + ".slx"), "not a model: test stand-in");
set_age(fullfile(dirc, name + ".slx"), days_ago);
if with_sidecar
    write_text(fullfile(dirc, name + ".json"), "{""model"": """ + name + """}");
    set_age(fullfile(dirc, name + ".json"), days_ago);
end
end


function set_age(f, days_ago)
ok = java.io.File(char(f)).setLastModified(java.lang.System.currentTimeMillis() - round(days_ago * 86400e3));
assert(ok, "cannot set the time of %s", f);
end


function tf = same_table(a, b)
tf = isequaln(readtable(a), readtable(b));
end


function tf = same_file(a, b)
ca = string(char(java.io.File(char(a)).getCanonicalPath()));
cb = string(char(java.io.File(char(b)).getCanonicalPath()));
tf = strcmpi(ca, cb);
end


function tf = is_english_line(s)
c = char(s);
tf = ~isempty(c) && all(c >= 32 & c <= 126);
end


function write_text(f, txt)
fid = fopen(f, "w", "n", "UTF-8");
assert(fid > 0, "cannot write %s", f);
fwrite(fid, char(txt), "char");
fclose(fid);
end


function cleanup(cache, team_models, part_b_models, tmp)
% Removes the cache entries of the temporary team copies (never the example's) and the
% temporary folder; closes the models this test loaded from there.
for m = [team_models, part_b_models]
    if bdIsLoaded(char(m))
        close_system(char(m), 0);
    end
end
for m = team_models
    for f = [fullfile(cache, m + ".json"), fullfile(cache, m + ".slx")]
        if isfile(f)
            delete(f);
        end
    end
    slxc = fullfile(string(Simulink.fileGenControl("get", "CacheFolder")), m + ".slxc");
    if isfile(slxc)
        delete(slxc);
    end
end
if isfolder(tmp)
    try
        rmdir(tmp, "s");
    catch
    end
end
end
