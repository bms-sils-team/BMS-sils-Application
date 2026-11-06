function rec = imperial_expt4_drive(cell_id, opts)
%IMPERIAL_EXPT4_DRIVE One drive-cycle (WLTP) segment of the Imperial Expt 4 ageing data.
%   rec = bms_engine.data.imperial_expt4_drive("D")
%   rec = bms_engine.data.imperial_expt4_drive("E", Segment = "first_charge", Set = 1)
%
%   Data (full citation: bms_engine.data.citation("10637534")): Kirkaldy N., Samieian M.A.,
%   Offer G., Marinescu M., Patel Y. (2024). Data from: "Lithium-ion battery degradation:
%   comprehensive cycle ageing data and analysis for commercial 21700 cells" [data set].
%   Zenodo. https://doi.org/10.5281/zenodo.10637534. Licence CC BY 4.0. Paper: J. Power
%   Sources 603 (2024) 234185, doi 10.1016/j.jpowsour.2024.234185. LG M50T. Expt 4 = WLTP
%   class 3 drive-cycle ageing, cells A B C at 10 degC, D E at 25 degC, F G H at 40 degC.
%
%   Input files: the derived CSV + JSON sidecar written by tools/convert_mpr.py for every .mpr
%   of the cell in "Raw Data/Degradation Cycling/Set <k>/" (part 1, "(part 2)", "(part 3...)").
%   Parts are concatenated in order on a continuous time axis: part k is shifted by the
%   difference of the .mpr start times (sidecar start_datetime; if that is missing or does not
%   advance, by the end of the previous part + 1 s, warning bms_engine:data:partOffset). Parts
%   are read only until the requested segment is found (segments never span two parts).
%
%   cell_id        cell letter "A".."H"
%   opts.Segment   "first_discharge" (default): the first drive-cycle discharge that starts
%                  from the rested full state, i.e. after a CV step whose last current is at
%                  most FullCutoffC*capacity (C/100 programmed) followed by a rest of at least
%                  MinRestS. It runs over the contiguous discharge steps (constant-current
%                  pre-discharge and WLTP "urban profile" steps) up to the next charge or rest
%                  step: the 2.5 V cut-off or the end of the drive-cycle step.
%                  "first_charge": the charge that follows first_discharge: its constant-current
%                  step(s), CV step(s) if any and the rest step(s) after them.
%                  "first_full_discharge": the first drive-cycle discharge that ends at the
%                  cut-off (v_end <= CutoffV + 0.02 V) and starts right after a full CV
%                  cut-off (a rest in between is allowed, not required).
%                  "first_full_charge": the charge that follows first_full_discharge.
%   opts.Set       ageing set (folder "Set <k>"), default 1
%   opts.PreRestS  seconds of the rest before a discharge onset kept at the start of a
%                  discharge record (default 30; 0 starts at the onset)
%   opts.CutoffV   discharge cut-off voltage (default 2.5 V)
%   opts.FullCutoffC  a CV step ends a full charge when its last current <= this C-rate
%                  relative to capacity_ref_ah (default 0.02 C; the program uses 50 mA)
%   opts.MinRestS  minimum rest before first_discharge (default 600 s; the program rests 4 h)
%   opts.Root      dataset folder (default data_root()/zenodo_10637534)
%
%   rec.t, rec.i, rec.v, rec.temp_c  columns: time [s] rebased to t(1) = 0, current [A]
%                  (+charge/-discharge), voltage [V], surface temperature [degC]
%   rec.n          number of samples
%   rec.t_onset_s  time of the first non-rest sample in rec.t (PreRestS for discharges)
%   rec.soc0       SOC at rec.t(1). Discharges: 1 (they start from a full CV cut-off).
%                  Charges: end-anchored, soc0 = 1 - charged Ah / capacity_ref_ah, when the
%                  charge ends with a full CV cut-off; otherwise (constant-current charge to
%                  4.2 V without CV, as after the first Set 1 discharge) forward-anchored,
%                  soc0 = 1 - Ah discharged since the preceding full state / capacity_ref_ah.
%                  rec.soc0_end_anchored and rec.soc0_forward hold both values (NaN for
%                  discharges), rec.soc0_basis says which one soc0 is.
%   rec.capacity_ref_ah  C/10 capacity of the cell at RPT0 ("Summary Data/Performance
%                  Summary/Expt 4 - cell <X> (<T>degC) - Processed Data.csv", mA h / 1000)
%   rec.r0_ref_ohm 0.1 s resistance of the cell at RPT0 from the same file [Ohm]
%   rec.chamber_temperature_c  10 | 25 | 40, from the .mpr file name
%   rec.segment, rec.end_reason ("cutoff" | "end of drive-cycle step" | "end of part")
%   rec.summary    duration_s, active_s, ah_net (ZOH integral of i, +charge), ah_discharged,
%                  ah_charged, i_min_a, i_max_a, c_rate_min, c_rate_max, v_min, v_max,
%                  v_start, v_end, v_rest_before (last rest sample before the onset, NaN if
%                  none), temp_min_c, temp_max_c, n_wltp (drive-step time / 3600 s),
%                  i_cc_a (median current of the constant-current charge steps), i_cv_cutoff_a
%                  (last current of the CV step, NaN without CV), v_cv (median CV voltage),
%                  has_cv, rest_after_s
%   rec.blocks     struct array of the step blocks inside the record: part, ns, kind
%                  ("rest" | "cc_charge" | "cv_charge" | "cc_discharge" | "drive" | "other"),
%                  t_start_s, t_end_s (record time), i_median_a, v_start, v_end
%   rec.file, rec.mpr_file, rec.sha256  derived CSV, source .mpr and its SHA-256 (from the
%                  sidecar) of every part read, in part order (string columns)
%   rec.part       part number that holds the segment
%   rec.idx_range  [first last] row of the segment in the concatenated derived data (1-based)
%   rec.t_range    [first last] time of the segment on the concatenated time axis [s]
%   rec.mpr_rows   [first last] 0-based row in the .mpr data block of that part
%   rec.source     struct: doi, record, paper_doi, licence, expt, cell, set, segment
%
%   Charge integrals use a forward zero-order hold, sum(i(k) * (t(k+1) - t(k))), which matches
%   the cycler's own (Q-Qo) counter to 1e-5 Ah on cell D (trapezoid differs by 0.07 %).
%   Error ids: missingFile, notConverted, badDerived, noSegment.

arguments
    cell_id (1, 1) string
    opts.Segment (1, 1) string {mustBeMember(opts.Segment, ["first_discharge", "first_charge", "first_full_discharge", "first_full_charge"])} = "first_discharge"
    opts.Set (1, 1) double {mustBeInteger, mustBePositive} = 1
    opts.PreRestS (1, 1) double {mustBeNonnegative} = 30
    opts.CutoffV (1, 1) double = 2.5
    opts.FullCutoffC (1, 1) double {mustBePositive} = 0.02
    opts.MinRestS (1, 1) double {mustBeNonnegative} = 600
    opts.Root (1, 1) string = ""
end

cell_id = upper(strtrim(cell_id));
root = opts.Root;
if root == ""
    root = fullfile(bms_engine.data.data_root(), "zenodo_10637534");
end
root = string(strrep(char(root), "\", "/"));
expt_name = "Expt 4 - Drive Cycle Aging (Control)";
rel_set = expt_name + "/Raw Data/Degradation Cycling/Set " + opts.Set;
raw_dir = root + "/" + rel_set;
der_dir = root + "/derived/" + rel_set;
parts = find_parts(cell_id, raw_dir, der_dir, opts.Set);

[cap_ah, r0_ref, summary_temp] = performance_summary(root + "/" + expt_name, cell_id);
assert(summary_temp == parts(1).temp_c, "bms_engine:data:badDerived", ...
    "cell %s: chamber temperature %g degC in the .mpr name, %g degC in the Performance Summary name", ...
    cell_id, parts(1).temp_c, summary_temp);

% ---- read parts until the segment is found
T = zeros(0, 1); I = T; V = T; TEMP = T; NS = T; ROW = T; PART = T;
blocks = empty_blocks();
offset = 0;
t_end_prev = -Inf;
start1 = NaT;
seg = [];
for p = 1:numel(parts)
    d = read_part(parts(p));
    if p == 1
        start1 = d.start;
    else
        offset = seconds(d.start - start1);
        if isnan(offset) || offset + d.t(1) <= t_end_prev
            offset = t_end_prev + 1 - d.t(1);
            warning("bms_engine:data:partOffset", "%s: start time missing or not after part %d; appended 1 s after it", ...
                parts(p).csv, p - 1);
        end
    end
    n0 = numel(T);
    T = [T; d.t + offset]; %#ok<AGROW>
    I = [I; d.i]; V = [V; d.v]; TEMP = [TEMP; d.temp]; NS = [NS; d.ns]; ROW = [ROW; d.row]; %#ok<AGROW>
    PART = [PART; p * ones(numel(d.t), 1)]; %#ok<AGROW>
    t_end_prev = T(end);
    parts(p).sha256 = d.sha256;
    parts(p).n = numel(d.t);
    blocks = [blocks; part_blocks(T, I, V, NS, n0 + 1, numel(T), p)]; %#ok<AGROW>
    seg = find_segment(blocks, opts, cap_ah, T);
    if ~isempty(seg)
        break
    end
end
if isempty(seg)
    error("bms_engine:data:noSegment", "cell %s Set %d: no %s segment found in %d part(s) (%s)", ...
        cell_id, opts.Set, opts.Segment, numel(parts), strjoin([parts.csv], "; "));
end
loaded = parts(1:p);

% ---- cut the record
ia = seg.idx(1);
ib = seg.idx(2);
rec = struct();
rec.t = T(ia:ib) - T(ia);
rec.i = I(ia:ib);
rec.v = V(ia:ib);
rec.temp_c = TEMP(ia:ib);
rec.n = numel(rec.t);
rec.t_onset_s = T(seg.onset) - T(ia);
is_dis = endsWith(opts.Segment, "discharge");
ah = @(a, b) sum(I(a:b - 1) .* diff(T(a:b))) / 3600;     % forward ZOH integral from row a to row b
rec.soc0_end_anchored = NaN;
rec.soc0_forward = NaN;
if is_dis
    rec.soc0 = 1;
    rec.soc0_basis = "full: discharge starts after a CV cut-off at <= " + opts.FullCutoffC + " C";
else
    ah_chg = ah(ia, ib);
    rec.soc0_end_anchored = 1 - ah_chg / cap_ah;
    rec.soc0_forward = 1 + ah(seg.full_idx, ia) / cap_ah;     % I < 0 while discharging
    if seg.full_end
        rec.soc0 = rec.soc0_end_anchored;
        rec.soc0_basis = "end-anchored: charge ends with a CV cut-off at <= " + opts.FullCutoffC + " C";
    else
        rec.soc0 = rec.soc0_forward;
        rec.soc0_basis = "forward: charge has no full CV cut-off; 1 - Ah discharged since the preceding full state / capacity_ref_ah";
    end
end
rec.capacity_ref_ah = cap_ah;
rec.r0_ref_ohm = r0_ref;
rec.chamber_temperature_c = parts(1).temp_c;
rec.segment = opts.Segment;
rec.end_reason = seg.end_reason;

sb = blocks(seg.blocks);
for k = 1:numel(sb)
    sb(k).ia = max(sb(k).ia, ia);          % the rest block before a discharge is kept in part
    sb(k).ib = min(sb(k).ib, ib);
    sb(k).v_start = V(sb(k).ia);
    sb(k).t_start_s = T(sb(k).ia) - T(ia);
    sb(k).t_end_s = T(sb(k).ib) - T(ia);
end
s = struct();
s.duration_s = rec.t(end);
s.active_s = T(seg.active_end) - T(seg.onset);
s.ah_net = ah(ia, ib);
ipos = max(I(ia:ib - 1), 0);
ineg = min(I(ia:ib - 1), 0);
s.ah_charged = sum(ipos .* diff(T(ia:ib))) / 3600;
s.ah_discharged = -sum(ineg .* diff(T(ia:ib))) / 3600;
s.i_min_a = min(rec.i);
s.i_max_a = max(rec.i);
s.c_rate_min = s.i_min_a / cap_ah;
s.c_rate_max = s.i_max_a / cap_ah;
s.v_min = min(rec.v);
s.v_max = max(rec.v);
s.v_start = rec.v(1);
s.v_end = rec.v(end);
if seg.onset > ia
    s.v_rest_before = V(seg.onset - 1);
else
    s.v_rest_before = NaN;
end
s.temp_min_c = min(rec.temp_c);
s.temp_max_c = max(rec.temp_c);
kinds = [sb.kind];
s.n_wltp = sum([sb(kinds == "drive").t_end_s] - [sb(kinds == "drive").t_start_s]) / 3600;
cc = sb(kinds == "cc_charge");
if isempty(cc)
    s.i_cc_a = NaN;
else
    s.i_cc_a = median(I(cc(1).ia:cc(end).ib));
end
cv = sb(kinds == "cv_charge");
s.has_cv = ~isempty(cv);
if s.has_cv
    s.i_cv_cutoff_a = I(cv(end).ib);
    s.v_cv = median(V(cv(1).ia:cv(end).ib));
else
    s.i_cv_cutoff_a = NaN;
    s.v_cv = NaN;
end
rests = sb(kinds == "rest");
s.rest_after_s = 0;
if ~isempty(rests) && ~is_dis
    s.rest_after_s = sum(arrayfun(@(b) T(b.ib) - T(b.ia), rests));
end
rec.summary = s;
rec.blocks = rmfield(sb, ["ia", "ib"]);
rec.file = [loaded.csv]';
rec.mpr_file = [loaded.mpr]';
rec.sha256 = [loaded.sha256]';
rec.part = parts(PART(ia)).part;
rec.idx_range = [ia, ib];
rec.t_range = [T(ia), T(ib)];
rec.mpr_rows = [ROW(ia), ROW(ib)];
rec.source = struct("doi", "10.5281/zenodo.10637534", "record", "Zenodo 10637534", ...
    "paper_doi", "10.1016/j.jpowsour.2024.234185", "licence", "CC BY 4.0", "expt", 4, ...
    "cell", cell_id, "set", opts.Set, "segment", opts.Segment, ...
    "chamber_temperature_c", parts(1).temp_c);
end


% ======================================================================= helpers
function parts = find_parts(cell_id, raw_dir, der_dir, set_k)
% .mpr files of the cell (raw folder) and their derived CSVs, sorted by part number
% MATLAB returns no tokens for nested groups: capture "(part 2)" / "(part 3, after fix)" whole
pat = "^NDK - LG M50 deg - exp 4 - rig (\d+) - (\d+)degC - cell ([A-Za-z])\s*(\(part \d+[^)]*\))?_([A-Za-z0-9]+)$";
names = strings(0, 1);
for spec = [raw_dir + "/*.mpr", der_dir + "/*.csv"]
    d = dir(spec);
    for k = 1:numel(d)
        [~, b] = fileparts(string(d(k).name));
        names(end + 1, 1) = b; %#ok<AGROW>
    end
end
names = unique(names);
parts = struct("part", {}, "base", {}, "temp_c", {}, "mpr", {}, "csv", {}, "json", {}, "sha256", {}, "n", {});
for k = 1:numel(names)
    tok = regexp(names(k), pat, "tokens", "once");
    if isempty(tok) || upper(tok(3)) ~= cell_id
        continue
    end
    pnum = 1;
    if strlength(tok(4)) > 0
        pnum = str2double(regexp(tok(4), "\d+", "match", "once"));
    end
    p = struct("part", pnum, "base", names(k), "temp_c", str2double(tok(2)), ...
        "mpr", raw_dir + "/" + names(k) + ".mpr", "csv", der_dir + "/" + names(k) + ".csv", ...
        "json", der_dir + "/" + names(k) + ".json", "sha256", "", "n", 0);
    parts(end + 1) = p; %#ok<AGROW>
end
if isempty(parts)
    error("bms_engine:data:missingFile", ...
        "no Set %d files of Expt 4 cell %s: expected '%s/NDK - LG M50 deg - exp 4 - ... - cell %s*.mpr' " + ...
        "(extract them from 'Expt 4 - Drive Cycle Aging (Control).zip' to their in-archive path) and their " + ...
        "derived CSVs from python tools/convert_mpr.py under %s", set_k, cell_id, raw_dir, cell_id, der_dir);
end
[~, order] = sort([parts.part]);
parts = parts(order);
assert(numel(unique([parts.part])) == numel(parts), "bms_engine:data:badDerived", ...
    "cell %s Set %d: two files claim the same part number: %s", cell_id, set_k, strjoin([parts.base], "; "));
for k = 1:numel(parts)
    if ~isfile(parts(k).csv) || ~isfile(parts(k).json)
        error("bms_engine:data:notConverted", ...
            "derived CSV/JSON missing for %s. Convert it first: python tools/convert_mpr.py ""%s""", ...
            parts(k).base, parts(k).mpr);
    end
end
end


function d = read_part(p)
fid = fopen(p.csv, "r", "n", "UTF-8");
assert(fid > 0, "bms_engine:data:badDerived", "cannot open %s", p.csv);
header = string(fgetl(fid));
fclose(fid);
cols = split(strtrim(header), ",");
need = ["t_s", "i_a", "v_v", "temp_c", "ns", "row"];
c = zeros(1, numel(need));
for k = 1:numel(need)
    j = find(cols == need(k), 1);
    assert(~isempty(j), "bms_engine:data:badDerived", "column %s missing in %s (re-run tools/convert_mpr.py)", need(k), p.csv);
    c(k) = j;
end
m = readmatrix(p.csv, "NumHeaderLines", 1, "Delimiter", ",", "OutputType", "double");
side = jsondecode(fileread(p.json));
assert(size(m, 1) == side.rows_kept, "bms_engine:data:badDerived", "%s holds %d rows, its sidecar says %d", ...
    p.csv, size(m, 1), side.rows_kept);
d = struct();
d.t = m(:, c(1));
d.i = m(:, c(2));
d.v = m(:, c(3));
d.temp = m(:, c(4));
d.ns = m(:, c(5));
d.row = m(:, c(6));
assert(all(diff(d.t) > 0), "bms_engine:data:badDerived", "%s: time not strictly increasing", p.csv);
d.sha256 = string(side.source_sha256);
d.start = NaT;
if isfield(side, "start_datetime") && ~isempty(side.start_datetime)
    s = string(side.start_datetime);
    fmt = "yyyy-MM-dd'T'HH:mm:ss";
    if contains(s, ".")
        fmt = fmt + ".SSSSSS";
    end
    d.start = datetime(s, "InputFormat", fmt);
end
end


function b = empty_blocks()
b = struct("part", {}, "ns", {}, "kind", {}, "ia", {}, "ib", {}, "i_median_a", {}, "v_start", {}, "v_end", {}, ...
    "i_last_a", {}, "t_start_s", {}, "t_end_s", {});
b = b(:);
end


function b = part_blocks(T, I, V, NS, a, z, p)
% step blocks (runs of equal Ns) of rows a..z of one part, classified by behaviour
ns = NS(a:z);
chg = find(diff(ns) ~= 0);
starts = a - 1 + [1; chg + 1];
ends = a - 1 + [chg; numel(ns)];
b = repmat(empty_blocks(), 0, 1);
for k = 1:numel(starts)
    ia = starts(k);
    ib = ends(k);
    x = struct();
    x.part = p;
    x.ns = NS(ia);
    x.kind = classify(I(ia:ib), V(ia:ib));
    x.ia = ia;
    x.ib = ib;
    x.i_median_a = median(I(ia:ib));
    x.v_start = V(ia);
    x.v_end = V(ib);
    x.i_last_a = I(ib);
    x.t_start_s = T(ia);
    x.t_end_s = T(ib);
    b(end + 1, 1) = x; %#ok<AGROW>
end
end


function kind = classify(i, v)
% rest: |i| <= 20 mA; drive: both signs beyond 0.2 A; cv_charge: charging at constant voltage
% (range < 10 mV) with the current falling below half its peak; cc_charge / cc_discharge: one sign
tol = 0.02;
if max(abs(i)) <= tol
    kind = "rest";
elseif min(i) < -0.2 && max(i) > 0.2
    kind = "drive";
elseif min(i) >= -tol
    if numel(v) >= 3 && max(v) - min(v) < 0.01 && i(end) < 0.5 * max(i)
        kind = "cv_charge";
    else
        kind = "cc_charge";
    end
elseif max(i) <= tol
    kind = "cc_discharge";
else
    kind = "other";
end
end


function seg = find_segment(b, opts, cap_ah, T)
% locate the requested segment in the block list; [] if not (yet) present
seg = [];
nb = numel(b);
kinds = [b.kind];
full_cv = kinds == "cv_charge" & [b.i_last_a] <= opts.FullCutoffC * cap_ah;
want_full = startsWith(opts.Segment, "first_full");
for k = find(full_cv)
    % rest blocks after the CV step (same part)
    r = k + 1;
    rest_s = 0;
    while r <= nb && kinds(r) == "rest" && b(r).part == b(k).part
        rest_s = rest_s + (b(r).t_end_s - b(r).t_start_s);
        r = r + 1;
    end
    if ~want_full && rest_s < opts.MinRestS
        continue
    end
    % contiguous discharge chain
    c = r;
    while c <= nb && any(kinds(c) == ["cc_discharge", "drive"]) && b(c).part == b(k).part
        c = c + 1;
    end
    chain = r:(c - 1);
    if isempty(chain) || ~any(kinds(chain) == "drive")
        continue
    end
    v_end = b(chain(end)).v_end;
    at_cutoff = v_end <= opts.CutoffV + 0.02;
    if want_full && ~at_cutoff
        continue
    end
    if at_cutoff
        end_reason = "cutoff";
    elseif c <= nb && b(c).part == b(k).part
        end_reason = "end of drive-cycle step";
    else
        end_reason = "end of part";
    end
    onset = b(chain(1)).ia;
    if endsWith(opts.Segment, "discharge")
        ia = onset;
        if opts.PreRestS > 0 && r > k + 1
            % keep up to PreRestS of the rest blocks before the onset
            rows = (b(k + 1).ia:onset - 1)';
            j = find(T(rows) >= T(onset) - opts.PreRestS, 1);
            if ~isempty(j)
                ia = rows(j);
            end
        end
        seg = struct("idx", [ia, b(chain(end)).ib], "onset", onset, "active_end", b(chain(end)).ib, ...
            "blocks", block_range(b, ia, b(chain(end)).ib), "end_reason", end_reason, ...
            "full_idx", onset, "full_end", true);
        return
    end
    % charge after the chain: skip short rests (< 60 s), then cc_charge+ cv_charge* rest*
    q = c;
    while q <= nb && kinds(q) == "rest" && b(q).part == b(k).part && (b(q).t_end_s - b(q).t_start_s) < 60
        q = q + 1;
    end
    if q > nb || kinds(q) ~= "cc_charge" || b(q).part ~= b(k).part
        error("bms_engine:data:noSegment", "no constant-current charge directly after the %s discharge (block %d is %s)", ...
            ternary(want_full, "first full", "first"), q, ternary(q <= nb, kinds(min(q, nb)), "end of data"));
    end
    e = q;
    while e + 1 <= nb && kinds(e + 1) == "cc_charge" && b(e + 1).part == b(q).part
        e = e + 1;
    end
    while e + 1 <= nb && kinds(e + 1) == "cv_charge" && b(e + 1).part == b(q).part
        e = e + 1;
    end
    active_end = b(e).ib;
    full_end = kinds(e) == "cv_charge" && b(e).i_last_a <= opts.FullCutoffC * cap_ah;
    while e + 1 <= nb && kinds(e + 1) == "rest" && b(e + 1).part == b(q).part
        e = e + 1;
    end
    if e == nb && kinds(e) == "rest"
        reason = "end of part";
    else
        reason = "end of charge" + ternary(kinds(e) == "rest", " and rest", "");
    end
    seg = struct("idx", [b(q).ia, b(e).ib], "onset", b(q).ia, "active_end", active_end, ...
        "blocks", (q:e)', "end_reason", reason, "full_idx", onset, "full_end", full_end);
    return
end
end


function idx = block_range(b, ia, ib)
idx = find([b.ib] >= ia & [b.ia] <= ib);
idx = idx(:);
end


function out = ternary(c, a, b)
if c
    out = a;
else
    out = b;
end
end


function [cap_ah, r0_ohm, temp_c] = performance_summary(expt_dir, cell_id)
sdir = expt_dir + "/Summary Data/Performance Summary";
d = dir(sdir + "/Expt 4 - cell " + cell_id + " (*degC) - Processed Data.csv");
if isempty(d)
    error("bms_engine:data:missingFile", "Performance Summary of Expt 4 cell %s not found in %s " + ...
        "(extract 'Summary Data' from the Expt 4 archive)", cell_id, sdir);
end
file = sdir + "/" + d(1).name;
tok = regexp(string(d(1).name), "\((\d+)degC\)", "tokens", "once");
temp_c = str2double(tok(1));
fid = fopen(file, "r", "n", "UTF-8");
header = string(fgetl(fid));
fclose(fid);
header = strrep(header, string(char(65279)), "");
cols = strtrim(split(header, ","));
jset = find(cols == "Ageing Sets", 1);
jcap = find(cols == "C/10 Capacity [mA h]", 1);
jr0 = find(cols == "0.1s Resistance [Ohms]", 1);
assert(~isempty(jset) && ~isempty(jcap) && ~isempty(jr0), "bms_engine:data:badDerived", ...
    "%s: columns 'Ageing Sets', 'C/10 Capacity [mA h]' or '0.1s Resistance [Ohms]' missing", file);
m = readmatrix(file, "NumHeaderLines", 1, "Delimiter", ",", "OutputType", "double");
row = find(m(:, jset) == 0, 1);
assert(~isempty(row), "bms_engine:data:badDerived", "%s: no row with Ageing Sets = 0 (RPT0)", file);
cap_ah = m(row, jcap) / 1000;
r0_ohm = m(row, jr0);
end
