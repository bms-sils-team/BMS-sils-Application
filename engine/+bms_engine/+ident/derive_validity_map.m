function vm = derive_validity_map(study, stage, opts)
%DERIVE_VALIDITY_MAP Strict per-bin validity map of one stage (rule "strict-per-bin v2").
%   vm = bms_engine.ident.derive_validity_map(study, "S3")
%
%   study: the struct returned by identification_study (or study.json decoded); it needs
%   study.criteria, study.holdouts (id, label, aged, other_temperature, cell_type_uncertain)
%   and study.stages(k).holdouts(j) with pass_capacity, capacity_applicable,
%   capacity_error_pct and bins (validate_ecm m.bins: soc_lo, soc_hi, duration_s, rmse_mv,
%   max_abs_mv, c_rate_min, c_rate_max). stage: stage name.
%
%   Rule 2 of 2026-11-02 (fixed before any v2 result; applied by code, never hand-typed):
%     - counted hold-outs: not aged, 25 degC chamber (not other_temperature), cell confirmed
%       as M50T (not cell_type_uncertain, rule 4), capacity criterion passing where the
%       capacity reference is independent (pass_capacity of this stage)
%     - SOC bins of width 0.1 ([0, 0.1), ..., [0.9, 1.0]) of the model SOC (Coulomb counting
%       from the hold-out soc0 with the model capacity)
%     - a (hold-out, bin) pair is assessed when the hold-out has >= opts.MinDurationS of
%       samples in the bin; it passes when its RMSE <= criteria.rmse_mv and its max |error| <=
%       criteria.max_abs_mv over the samples in the bin
%     - a bin is VALIDATED when at least one counted hold-out is assessed there and EVERY
%       assessed counted hold-out passes there
%     - validated C-rate range of a bin: [min, max] of the per-cell C-rate (i / model
%       capacity) over the samples of the assessed counted hold-outs in that bin, extended
%       to include 0 (the charge limit is 0 when none charges there, the discharge limit 0
%       when none discharges there)
%     - temperature [25 25] (no temperature dependence is identified)
%   coverage = sum over validated bins of bin width x (c_rate_hi - c_rate_lo).
%
%   vm: stage, rule ("strict-per-bin v2"), rule_text, map (struct array of the validated bins:
%   soc_lo, soc_hi, c_rate_lo, c_rate_hi, n_counted, holdouts (string row)), empty (true when
%   no bin is validated), coverage, temperature_c, basis (generated text naming every failing
%   counted (hold-out, bin) pair, the bins without evidence and the hold-outs not counted),
%   bins (one element per bin: soc_lo, soc_hi, validated, n_assessed, n_failing, holdouts,
%   failing, reason), assessed (every assessed counted pair: holdout, holdout_label, bin,
%   soc_lo, soc_hi, duration_s, n_samples, rmse_mv, max_abs_mv, c_rate_min, c_rate_max, pass,
%   reason), excluded (hold-outs not counted for this stage and why), min_duration_s,
%   bin_width, derived_by.

arguments
    study struct
    stage (1, 1) string
    opts.MinDurationS (1, 1) double = 60
    opts.BinWidth (1, 1) double = 0.1
    opts.TemperatureC (1, 2) double = [25 25]
end

c = study.criteria;
stages = as_struct_array(study.stages);
k = find(string({stages.stage}) == stage, 1);
assert(~isempty(k), "bms_engine:ident:noStage", "derive_validity_map: stage %s not in the study", stage);
st = stages(k);
H = as_struct_array(study.holdouts);
SH = as_struct_array(st.holdouts);
assert(numel(SH) == numel(H), "bms_engine:ident:holdouts", "derive_validity_map: stage %s has %d hold-out entries, study has %d", stage, numel(SH), numel(H));
nb = round(1 / opts.BinWidth);
lo_b = ((1:nb) - 1) * opts.BinWidth;
hi_b = (1:nb) * opts.BinWidth;

excluded = struct("holdout", {}, "holdout_label", {}, "reason", {});
assessed = struct("holdout", {}, "holdout_label", {}, "bin", {}, "soc_lo", {}, "soc_hi", {}, "duration_s", {}, ...
    "n_samples", {}, "rmse_mv", {}, "max_abs_mv", {}, "c_rate_min", {}, "c_rate_max", {}, "pass", {}, "reason", {});
for j = 1:numel(H)
    h = H(j);
    m = SH(j);
    why = strings(0, 1);
    if flag(h, "aged")
        why(end + 1) = "aged"; %#ok<AGROW>
    end
    if flag(h, "other_temperature")
        why(end + 1) = "other temperature"; %#ok<AGROW>
    end
    if flag(h, "cell_type_uncertain")
        why(end + 1) = "cell type uncertain (rule 4: the data does not clearly identify an M50T)"; %#ok<AGROW>
    end
    if isfield(m, "pass_capacity") && ~logical(m.pass_capacity)
        why(end + 1) = sprintf("capacity error %+.2f %% beyond %g %%", m.capacity_error_pct, c.capacity_pct); %#ok<AGROW>
    end
    if ~isempty(why)
        excluded(end + 1) = struct("holdout", string(h.id), "holdout_label", string(h.label), "reason", strjoin(why, ", ")); %#ok<AGROW>
        continue
    end
    bins = as_struct_array(m.bins);
    for b = 1:numel(bins)
        g = bins(b);
        if ~(g.duration_s >= opts.MinDurationS)
            continue                                           % < 60 s in the bin: not assessed
        end
        reasons = strings(0, 1);
        if ~(g.rmse_mv <= c.rmse_mv)
            reasons(end + 1) = sprintf("RMSE %.2f mV > %g mV", g.rmse_mv, c.rmse_mv); %#ok<AGROW>
        end
        if ~(g.max_abs_mv <= c.max_abs_mv)
            reasons(end + 1) = sprintf("max %.2f mV > %g mV", g.max_abs_mv, c.max_abs_mv); %#ok<AGROW>
        end
        bi = bin_index(g, opts.BinWidth, nb);
        assessed(end + 1) = struct("holdout", string(h.id), "holdout_label", string(h.label), "bin", bi, ...
            "soc_lo", lo_b(bi), "soc_hi", hi_b(bi), "duration_s", g.duration_s, "n_samples", g.n_samples, ...
            "rmse_mv", g.rmse_mv, "max_abs_mv", g.max_abs_mv, "c_rate_min", g.c_rate_min, "c_rate_max", g.c_rate_max, ...
            "pass", isempty(reasons), "reason", strjoin(reasons, "; ")); %#ok<AGROW>
    end
end

rule_text = sprintf(['strict-per-bin v2: counted hold-outs = not aged, 25 degC chamber, cell confirmed as M50T (rule 4), ', ...
    'capacity criterion (|error| <= %g %%) passing where the reference is independent; SOC bins of width %g of the model SOC; ', ...
    'a counted hold-out is assessed in a bin when it has >= %g s of samples there and passes when RMSE <= %g mV and max |error| <= %g mV ', ...
    'over those samples; a bin is validated when >= 1 counted hold-out is assessed there and every assessed one passes; ', ...
    'C-rate range = [min, max] per-cell C-rate (i / model capacity) of the assessed samples, extended to 0; temperature %g..%g degC'], ...
    c.capacity_pct, opts.BinWidth, opts.MinDurationS, c.rmse_mv, c.max_abs_mv, opts.TemperatureC);

map = struct("soc_lo", {}, "soc_hi", {}, "c_rate_lo", {}, "c_rate_hi", {}, "n_counted", {}, "holdouts", {});
binfo = struct("soc_lo", {}, "soc_hi", {}, "validated", {}, "n_assessed", {}, "n_failing", {}, "holdouts", {}, "failing", {}, "reason", {});
fail_txt = strings(0, 1);
nodata_txt = strings(0, 1);
coverage = 0;
for b = 1:nb
    if isempty(assessed)
        a = assessed;
    else
        a = assessed([assessed.bin] == b);
    end
    ids = string.empty(1, 0);
    bad = string.empty(1, 0);
    if ~isempty(a)
        ids = [a.holdout];
        bad = [a(~[a.pass]).holdout];
    end
    ok = ~isempty(a) && all([a.pass]);
    if isempty(a)
        reason = sprintf("no counted hold-out has >= %g s in the bin", opts.MinDurationS);
        nodata_txt(end + 1) = sprintf("[%.1f, %.1f)", lo_b(b), hi_b(b)); %#ok<AGROW>
    elseif ok
        reason = "every assessed counted hold-out passes";
    else
        fails = a(~[a.pass]);
        parts = strings(0, 1);
        for f = fails
            parts(end + 1) = sprintf("%s (%s)", f.holdout, f.reason); %#ok<AGROW>
            fail_txt(end + 1) = sprintf("%s SOC [%.1f, %.1f): %s", f.holdout, lo_b(b), hi_b(b), f.reason); %#ok<AGROW>
        end
        reason = "failing: " + strjoin(parts, "; ");
    end
    binfo(end + 1) = struct("soc_lo", lo_b(b), "soc_hi", hi_b(b), "validated", ok, "n_assessed", numel(a), ...
        "n_failing", numel(bad), "holdouts", ids, "failing", bad, "reason", string(reason)); %#ok<AGROW>
    if ok
        clo = min([a.c_rate_min, 0]);
        chi = max([a.c_rate_max, 0]);
        map(end + 1) = struct("soc_lo", lo_b(b), "soc_hi", hi_b(b), "c_rate_lo", clo, "c_rate_hi", chi, ...
            "n_counted", numel(a), "holdouts", ids); %#ok<AGROW>
        coverage = coverage + opts.BinWidth * (chi - clo);
    end
end

ex_txt = strings(0, 1);
for e = excluded
    ex_txt(end + 1) = sprintf("%s (%s)", e.holdout, e.reason); %#ok<AGROW>
end
if isempty(map)
    head = sprintf("%s: validity map EMPTY, no SOC bin is validated.", stage);
else
    parts = strings(0, 1);
    for mm = map
        parts(end + 1) = sprintf("[%.1f, %.1f) %+.3f..%+.3f C (%s)", mm.soc_lo, mm.soc_hi, mm.c_rate_lo, mm.c_rate_hi, strjoin(mm.holdouts, ", ")); %#ok<AGROW>
    end
    head = sprintf("%s: validated SOC bins (coverage %.4f): %s.", stage, coverage, strjoin(parts, "; "));
end
basis = head;
if isempty(fail_txt)
    basis = basis + " Failing counted (hold-out, bin) pairs: none.";
else
    basis = basis + " Failing counted (hold-out, bin) pairs: " + strjoin(fail_txt, "; ") + ".";
end
if ~isempty(nodata_txt)
    basis = basis + sprintf(" Bins without >= %g s of a counted hold-out: %s.", opts.MinDurationS, strjoin(nodata_txt, ", "));
end
if isempty(ex_txt)
    basis = basis + " Not counted: none.";
else
    basis = basis + " Not counted: " + strjoin(ex_txt, "; ") + ".";
end
basis = basis + sprintf(" Temperature %g..%g degC (not identified). Rule: %s.", opts.TemperatureC, rule_text);

vm = struct("stage", stage, "rule", "strict-per-bin v2", "rule_text", string(rule_text), "map", map, ...
    "empty", isempty(map), "coverage", coverage, "temperature_c", opts.TemperatureC, "basis", string(basis), ...
    "bins", binfo, "assessed", assessed, "excluded", excluded, "min_duration_s", opts.MinDurationS, ...
    "bin_width", opts.BinWidth, "derived_by", "bms_engine.ident.derive_validity_map");
end


function tf = flag(h, name)
tf = isfield(h, name) && ~isempty(h.(name)) && logical(h.(name));
end


function b = bin_index(g, w, nb)
if isfield(g, "bin") && ~isempty(g.bin)
    b = double(g.bin);
else
    b = min(max(floor(g.soc_lo / w + 1e-9) + 1, 1), nb);
end
end


function s = as_struct_array(x)
% jsondecode returns a cell array when the elements have different fields
if iscell(x)
    s = [x{:}];
else
    s = x;
end
s = s(:)';
end
