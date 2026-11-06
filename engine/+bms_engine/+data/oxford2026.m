function rec = oxford2026(profile_id, cell_id, opts)
%OXFORD2026 Load one Oxford Brookes laboratory record (Zenodo 23627601, LG M50(T), 25 degC).
%   rec = bms_engine.data.oxford2026(profile_id, cell_id)
%   rec = bms_engine.data.oxford2026("lg_m50_lab_03_panasonic_18650pf_480min", "0047")
%   rec = bms_engine.data.oxford2026(3, 47, Soc0Method = "ocv", OcvSocBp = s, OcvV = v)
%   ids = bms_engine.data.oxford2026("list")      % table of the 15 measured per-cell records
%
%   Data (full citation: bms_engine.data.citation("23627601")): Mori F.S.M., Costa A.G.,
%   Morrey D., Collier G. (2026). Motorsport battery digital twin: physics-informed neural
%   networks solving the Single Particle Model with Electrolyte [data set]. Zenodo.
%   https://doi.org/10.5281/zenodo.23627601. Licence CC BY 4.0 (Oxford Brookes University;
%   Zenodo lists the record as resource type Software; the archive README licenses its code
%   under MIT; only the measured data is used here). Archive Battery_Digital_Twin.zip, members
%   data/laboratory/lg_m50/measured/: three
%   cells (0036, 0047, 0048) tested simultaneously on an Arbin cycler in a Binder chamber at
%   25 degC, five current profiles each (protocol "charge -> rest -> current profile", the
%   profile step only is published), 1 s sampling, from about 99 % SOC to the 2.5 V cut-off,
%   measured 2026-07-21..26. Cell label AS GIVEN: the measured/manifest.json "cell" field says
%   "LG M50"; the archive README, the Zenodo text and the article say "LG M50T". Which one the
%   data supports is decided by bms_engine.data.oxford2026_cell_type (rule 4 of 2026-11-02),
%   never by this loader.
%
%   profile_id  1..5, the full id (e.g. "lg_m50_lab_01_a123_150min") or the family name
%               ("a123", "lg_hg2", "panasonic", "tu_berlin", "uniform")
%   cell_id     "0036" | "0047" | "0048" (or the number 36, 47, 48)
%   opts.DataRoot   folder that holds zenodo_23627601/ (default bms_engine.data.data_root())
%   opts.Extract    extract the data/laboratory/lg_m50 members next to the archive when the
%                   CSV is missing (default true; bms_engine.data.oxford2026_extract). The
%                   identification study, the rule-4 decision and the tests pass false: they
%                   never write into the data root, and a missing member stops them with a
%                   pointer to tools/get_data.py, which extracts the same members
%   opts.Hash       SHA-256 of the CSV (default true)
%   opts.Soc0Method "full" (default) or "ocv", see below
%   opts.OcvSocBp, opts.OcvV  OCV table for Soc0Method "ocv" (e.g. the S1 table)
%   opts.RRestOhm   resistance used to estimate the rested start voltage (default 0.026 Ohm)
%
%   The CSV columns are time_s, current_a (NEGATIVE = discharge: the cycler convention; the
%   loader checks that the voltage falls under discharge), voltage_v, temperature_c (auxiliary
%   thermocouple 1), soc_pct (the authors' Coulomb counting from 99.25 %, fitted to their rest
%   voltage with the Chen 2020 OCV and Qn = 5 Ah: NOT used here), cell_id, temperature_1..3_c.
%
%   rec (standard record shape, column vectors of length rec.n):
%     t [s] from 0, i [A] +charge / -discharge, v [V], temp_c [degC] (thermocouple 1),
%     temp_tc_c (n x 3, the three thermocouples), soc_pct_file (authors' SOC, reference only)
%     soc0, soc0_basis    initial SOC by the repository convention (SOC 1 at the end of a
%                         CC-CV 4.2 V charge plus rest). Soc0Method "full": the profile
%                         starts from rest right after the authors' charge to the 4.2 V limit
%                         ("charge -> rest -> current profile"), so soc0 = 1. The published
%                         CSV holds no rest sample and the CV termination current is not
%                         documented, so the rested start voltage is ESTIMATED as
%                         v_rest_est = v(1) - RRestOhm * i(1) (first sample, about 1 s after
%                         the step; the polarisation built in that time is neglected).
%                         Soc0Method "ocv": soc0 = OCV^-1(v_rest_est) on the given table
%                         (clipped to 0..1).
%     v_start, i_start, v_rest_est, v_end, ends_at_cutoff (v_end <= 2.505 V and discharging),
%     q_delivered_ah (net charge delivered from the first to the last sample, forward ZOH as
%     ecm_simulate integrates), q_discharge_ah / q_charge_ah (throughput of each sign),
%     c_rate_mean_dis (mean discharge current / 5 Ah while discharging), duration_s,
%     chamber_temperature_c (25), profile_id, profile_no, experiment_label, cell_id, file,
%     member (in-archive path), archive, sha256, n, n_dropped (non-increasing time rows),
%     manifest (the measured/manifest.csv row: source_file, channel_sheet, soc_start_pct,
%     soc_end_pct, ...), source (doi, authors, title, licence, cell_label_manifest,
%     cell_label_readme, institution, cycler, chamber, citation)

arguments
    profile_id = 1
    cell_id = "0047"
    opts.DataRoot string = ""
    opts.Extract (1, 1) logical = true
    opts.Hash (1, 1) logical = true
    opts.Soc0Method (1, 1) string {mustBeMember(opts.Soc0Method, ["full", "ocv"])} = "full"
    opts.OcvSocBp double = []
    opts.OcvV double = []
    opts.RRestOhm (1, 1) double = 0.026
end

profiles = ["lg_m50_lab_01_a123_150min", "lg_m50_lab_02_lg_hg2_240min", "lg_m50_lab_03_panasonic_18650pf_480min", ...
    "lg_m50_lab_04_tu_berlin_240min", "lg_m50_lab_05_uniform_rw_150min"];
families = ["a123", "lg_hg2", "panasonic", "tu_berlin", "uniform"];
cells = ["0036", "0047", "0048"];

root = opts.DataRoot;
if strlength(root) == 0
    root = bms_engine.data.data_root();
end
ds = fullfile(root, "zenodo_23627601");
archive = fullfile(ds, "Battery_Digital_Twin.zip");
lab = fullfile(ds, "Battery_Digital_Twin", "data", "laboratory", "lg_m50", "measured");

if (isstring(profile_id) || ischar(profile_id)) && string(profile_id) == "list"
    [p, c] = ndgrid(1:numel(profiles), 1:numel(cells));
    rec = table((1:numel(p))', profiles(p(:))', families(p(:))', cells(c(:))', ...
        'VariableNames', {'k', 'profile_id', 'family', 'cell_id'});
    return
end

% ---- resolve the profile and the cell
if isnumeric(profile_id)
    assert(isscalar(profile_id) && any(profile_id == 1:5), "bms_engine:data:badProfile", "oxford2026: profile number must be 1..5");
    pno = profile_id;
else
    s = lower(string(profile_id));
    pno = find(profiles == s | families == s, 1);
    assert(~isempty(pno), "bms_engine:data:badProfile", "oxford2026: unknown profile '%s'", s);
end
if isnumeric(cell_id)
    cid = sprintf("%04d", cell_id);
else
    cid = string(cell_id);
    if strlength(cid) < 4
        cid = sprintf("%04d", str2double(cid));
    end
end
assert(ismember(cid, cells), "bms_engine:data:badCell", "oxford2026: cell must be 0036, 0047 or 0048 (got %s)", cid);
pid = profiles(pno);
fname = pid + "_measured_cell_" + cid + ".csv";
file = fullfile(lab, fname);
member = "Battery_Digital_Twin/data/laboratory/lg_m50/measured/" + fname;

if ~isfile(file)
    assert(opts.Extract, "bms_engine:data:missing", ...
        "oxford2026: %s missing (Extract = false, so the data root is not written). Extract the lg_m50 members of " + ...
        "the archive with  py -3.12 tools\\get_data.py  (it checks and extracts them next to the archive), or call " + ...
        "with Extract = true", file);
    assert(isfile(archive), "bms_engine:data:noArchive", "oxford2026: neither %s nor the archive %s exists", file, archive);
    bms_engine.data.oxford2026_extract(archive);
    assert(isfile(file), "bms_engine:data:missing", "oxford2026: %s not found in the archive", member);
end

% ---- read the CSV (header names located, not assumed by position)
hdr = split(strtrim(readlines(file, "EmptyLineRule", "skip")), ",");
hdr = hdr(1, :);
need = ["time_s", "current_a", "voltage_v", "temperature_c", "soc_pct"];
for f = need
    assert(any(hdr == f), "bms_engine:data:column", "oxford2026: column %s missing in %s", f, file);
end
M = readmatrix(file, "NumHeaderLines", 1, "Delimiter", ",");
col = @(name) M(:, find(hdr == name, 1));
t = col("time_s");
i = col("current_a");
v = col("voltage_v");
temp = col("temperature_c");
soc_file = col("soc_pct");
tc = nan(numel(t), 3);
for q = 1:3
    nm = sprintf("temperature_%d_c", q);
    if any(hdr == nm)
        tc(:, q) = col(nm);
    end
end
ok = all(isfinite([t, i, v]), 2);
keep = ok & [true; diff(t) > 0];
n_dropped = nnz(~keep);
t = t(keep) - t(find(keep, 1));
i = i(keep);
v = v(keep);
temp = temp(keep);
soc_file = soc_file(keep);
tc = tc(keep, :);
n = numel(t);
assert(n > 100 && all(diff(t) > 0), "bms_engine:data:badRecord", "oxford2026: time must increase (%s)", file);

% sign check on the data: discharge (negative here) must lower the voltage on average
di = i(1:end - 1);
dv = diff(v);
dis = di < -1;
assert(any(dis) && mean(dv(dis)) < 0, "bms_engine:data:sign", "oxford2026: voltage does not fall under negative current in %s", file);

% ---- summary quantities
dt = diff(t);
q_steps = i(1:end - 1) .* dt / 3600;                % forward ZOH, the way ecm_simulate integrates
q_delivered = -sum(q_steps);
q_dis = -sum(q_steps(q_steps < 0));
q_chg = sum(q_steps(q_steps > 0));
mean_dis = mean(i(i < -0.05));
v_rest_est = v(1) - opts.RRestOhm * i(1);

if opts.Soc0Method == "full"
    soc0 = 1.0;
    basis = sprintf(['full: the profile starts from rest after the authors'' charge to the 4.2 V limit (protocol ', ...
        '"charge -> rest -> current profile"); rested start voltage not published, estimated %.4f V = v(1) - %.3f Ohm * i(1); ', ...
        'CV termination current not documented'], v_rest_est, opts.RRestOhm);
else
    assert(numel(opts.OcvSocBp) >= 2 && numel(opts.OcvSocBp) == numel(opts.OcvV), "bms_engine:data:ocv", ...
        "oxford2026: Soc0Method ocv needs OcvSocBp and OcvV of equal length");
    [vv, iu] = unique(opts.OcvV(:));
    sb = opts.OcvSocBp(:);
    soc0 = min(max(interp1(vv, sb(iu), v_rest_est, "linear", "extrap"), 0), 1);
    basis = sprintf("ocv: soc0 = OCV^-1(%.4f V) on the given table, v_rest_est = v(1) - %.3f Ohm * i(1)", v_rest_est, opts.RRestOhm);
end

% ---- manifest row (metadata as published)
man = struct();
mfile = fullfile(lab, "manifest.csv");
if isfile(mfile)
    io = detectImportOptions(mfile, "TextType", "string", "Delimiter", ",");
    io = setvartype(io, "cell_id", "string");
    T = readtable(mfile, io);
    r = find(T.profile_id == pid & T.cell_id == cid, 1);
    if ~isempty(r)
        man = table2struct(T(r, :));
    end
end
label = pid;
if isfield(man, "experiment_label")
    label = string(man.experiment_label);
end

sha = "";
if opts.Hash
    sha = bms_engine.sha256_files(file);
end

rec = struct();
rec.t = t;
rec.i = i;
rec.v = v;
rec.temp_c = temp;
rec.temp_tc_c = tc;
rec.soc_pct_file = soc_file;
rec.n = n;
rec.n_dropped = n_dropped;
rec.soc0 = soc0;
rec.soc0_basis = string(basis);
rec.soc0_method = opts.Soc0Method;
rec.v_start = v(1);
rec.i_start = i(1);
rec.v_rest_est = v_rest_est;
rec.r_rest_ohm = opts.RRestOhm;
rec.v_end = v(end);
rec.i_end = i(end);
rec.ends_at_cutoff = v(end) <= 2.505 && i(end) < 0;
rec.q_delivered_ah = q_delivered;
rec.q_discharge_ah = q_dis;
rec.q_charge_ah = q_chg;
rec.c_rate_mean_dis = abs(mean_dis) / 5.0;
rec.duration_s = t(end);
rec.temp_range_c = [min(temp), max(temp)];
rec.chamber_temperature_c = 25;
rec.profile_id = pid;
rec.profile_no = pno;
rec.family = families(pno);
rec.experiment_label = label;
rec.cell_id = cid;
rec.file = string(strrep(file, "\", "/"));
rec.member = member;
rec.archive = string(strrep(archive, "\", "/"));
rec.sha256 = sha;
rec.manifest = man;
rec.source = struct("doi", "10.5281/zenodo.23627601", "url", "https://zenodo.org/records/23627601", ...
    "authors", "Mori F.S.M., Costa A.G., Morrey D., Collier G.", "institution", "Oxford Brookes University", ...
    "title", "Motorsport battery digital twin: physics-informed neural networks solving the Single Particle Model with Electrolyte", ...
    "archive_part", "Battery_Digital_Twin.zip, data/laboratory/lg_m50/measured", ...
    "licence", "CC BY 4.0 (data, models and results); MIT (code)", "year", 2026, ...
    "cell_label_manifest", "LG M50", "cell_label_readme", "LG M50T", ...
    "cycler", "Arbin", "chamber", "Binder, 25 degC", "measured", "2026-07", ...
    "citation", bms_engine.data.citation("23627601", "Oxford Brookes laboratory records of the LG M50(T) cells 0036, 0047 and 0048; only the measured data of data/laboratory/lg_m50 is used"));
end

