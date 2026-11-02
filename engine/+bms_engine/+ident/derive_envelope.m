function env = derive_envelope(study, stage, opts)
%DERIVE_ENVELOPE Plant validity envelope of one stage, derived from the hold-out region metrics.
%   env = bms_engine.ident.derive_envelope(study, "S3")
%
%   study: the struct returned by identification_study (or study.json decoded). stage: stage
%   name. The rule (fixed 2026-11-02, applied by code, never hand-typed):
%     - only hold-outs that are neither aged nor at another temperature count (25 degC, BoL)
%     - a (hold-out, region) pair PASSES when the region holds >= opts.MinDurationS of
%       samples, its RMSE <= criteria.rmse_mv, its max |error| <= criteria.max_abs_mv, and the
%       hold-out's capacity criterion passes where it applies (pass_capacity; not counted when
%       the capacity reference is the fitting capacity)
%     - SOC envelope = the union of the passing regions (bottom [0, 0.1], core [0.1, 0.9],
%       top [0.9, 1]). It must include the core; if the core does not pass, the issue is
%       reported (env.core_included = false) and the envelope is the single passing region
%       with the longest passing duration
%     - current envelope = [min, max] of the per-cell C-rate over the samples of the passing
%       pairs inside the SOC envelope, extended to include 0
%     - temperature [25 25] (the model has no temperature dependence)
%   When no pair passes: an empty envelope, soc [0 0], current_c_rate [0 0], basis "no
%   hold-out meets the criteria", env.empty = true.
%
%   env (the plant-file validity struct plus diagnostics): soc, current_c_rate,
%   temperature_c, basis (generated text: the passing pairs and what is not validated),
%   evidence (struct array of the passing pairs: holdout, holdout_label, region, rmse_mv,
%   max_abs_mv, duration_s, n_samples, c_rate_min, c_rate_max), assessed (every pair of the
%   counted hold-outs with passes and reason), excluded (hold-outs not counted and why),
%   core_included, empty, stage, rule, derived_by.

arguments
    study struct
    stage (1, 1) string
    opts.MinDurationS (1, 1) double = 60
    opts.TemperatureC (1, 2) double = [25 25]
end

c = study.criteria;
k = find(string({study.stages.stage}) == stage, 1);
assert(~isempty(k), "bms_engine:ident:noStage", "stage %s not in the study", stage);
st = study.stages(k);
H = study.holdouts;
names = ["bottom", "core", "top"];
bounds = [0 0.1; 0.1 0.9; 0.9 1.0];

assessed = struct([]);
excluded = struct([]);
for j = 1:numel(H)
    h = H(j);
    m = st.holdouts(j);
    if logical(h.aged) || logical(h.other_temperature)
        why = strings(0, 1);
        if logical(h.aged)
            why(end + 1) = "aged"; %#ok<AGROW>
        end
        if logical(h.other_temperature)
            why(end + 1) = "other temperature"; %#ok<AGROW>
        end
        excluded = [excluded, struct("holdout", string(h.id), "holdout_label", string(h.label), "reason", strjoin(why, ", "))]; %#ok<AGROW>
        continue
    end
    regs = m.regions;
    for r = 1:numel(regs)
        g = regs(r);
        reasons = strings(0, 1);
        if g.duration_s < opts.MinDurationS
            reasons(end + 1) = sprintf("%.0f s < %g s of samples", g.duration_s, opts.MinDurationS); %#ok<AGROW>
        end
        if ~(g.rmse_mv <= c.rmse_mv)
            reasons(end + 1) = sprintf("RMSE %.2f mV > %g mV", g.rmse_mv, c.rmse_mv); %#ok<AGROW>
        end
        if ~(g.max_abs_mv <= c.max_abs_mv)
            reasons(end + 1) = sprintf("max %.2f mV > %g mV", g.max_abs_mv, c.max_abs_mv); %#ok<AGROW>
        end
        if ~logical(m.pass_capacity)
            reasons(end + 1) = sprintf("capacity error %+.2f %% beyond %g %%", m.capacity_error_pct, c.capacity_pct); %#ok<AGROW>
        end
        if g.n_samples == 0
            reasons = "no samples in the region";
        end
        assessed = [assessed, struct("holdout", string(h.id), "holdout_label", string(h.label), "region", string(g.region), ...
            "passes", isempty(reasons), "reason", strjoin(reasons, "; "), "rmse_mv", g.rmse_mv, "max_abs_mv", g.max_abs_mv, ...
            "duration_s", g.duration_s, "n_samples", g.n_samples, "c_rate_min", g.c_rate_min, "c_rate_max", g.c_rate_max, ...
            "capacity_applicable", logical(m.capacity_applicable), "capacity_error_pct", m.capacity_error_pct)]; %#ok<AGROW>
    end
end

env = struct("stage", stage, "soc", [0 0], "current_c_rate", [0 0], "temperature_c", opts.TemperatureC, ...
    "basis", "", "evidence", struct([]), "assessed", assessed, "excluded", excluded, ...
    "core_included", false, "empty", true, ...
    "rule", sprintf("pair passes: >= %g s of samples in the region, RMSE <= %g mV, max |error| <= %g mV, capacity criterion (|error| <= %g %%) where applicable; only non-aged 25 degC hold-outs; SOC = union of passing regions; current = min/max per-cell C-rate of the passing samples, extended to 0", ...
    opts.MinDurationS, c.rmse_mv, c.max_abs_mv, c.capacity_pct), ...
    "derived_by", "bms_engine.ident.derive_envelope");

if isempty(assessed) || ~any([assessed.passes])
    env.basis = sprintf("%s: no hold-out meets the criteria (%s); %s", stage, env.rule, not_validated_text(assessed, excluded));
    return
end

pas = assessed([assessed.passes]);
in_r = ismember(names, [pas.region]);
env.core_included = in_r(2);
if in_r(2)
    sel = 2;
    if in_r(1)
        sel = [1 sel];
    end
    if in_r(3)
        sel = [sel 3];
    end
else
    % the core does not pass: keep the single passing region with the longest passing duration
    dur = zeros(1, 3);
    for r = 1:3
        dur(r) = sum([pas([pas.region] == names(r)).duration_s]);
    end
    [~, sel] = max(dur);
end
env.soc = [bounds(sel(1), 1), bounds(sel(end), 2)];
use = pas(ismember([pas.region], names(sel)));
env.current_c_rate = [min([use.c_rate_min, 0]), max([use.c_rate_max, 0])];
env.empty = false;
ev = struct([]);
for u = use
    ev = [ev, struct("holdout", u.holdout, "holdout_label", u.holdout_label, "region", u.region, ...
        "rmse_mv", u.rmse_mv, "max_abs_mv", u.max_abs_mv, "duration_s", u.duration_s, "n_samples", u.n_samples, ...
        "c_rate_min", u.c_rate_min, "c_rate_max", u.c_rate_max)]; %#ok<AGROW>
end
env.evidence = ev;

parts = strings(0, 1);
for u = use
    parts(end + 1) = sprintf("%s %s (%s: RMSE %.2f mV, max %.2f mV, %.0f s, %+.3f..%+.3f C)", u.holdout, u.region, ...
        u.holdout_label, u.rmse_mv, u.max_abs_mv, u.duration_s, u.c_rate_min, u.c_rate_max); %#ok<AGROW>
end
txt = sprintf("%s envelope derived from hold-out region metrics (%s). Passing pairs: %s. Envelope: SOC %.2f..%.2f, current %+.3f..%+.3f C (per cell, relative to the stage capacity), %g..%g degC.", ...
    stage, env.rule, strjoin(parts, "; "), env.soc, env.current_c_rate, env.temperature_c);
if ~env.core_included
    txt = txt + " WARNING: the core SOC region 0.1..0.9 does not pass on any counted hold-out.";
end
txt = txt + " The envelope is a box: its C-rate bounds come from the passing pairs together, not from every SOC region; temperature is not identified (25 degC data only).";
env.basis = txt + " " + not_validated_text(assessed, excluded);
end


function s = not_validated_text(assessed, excluded)
parts = strings(0, 1);
for a = assessed
    if ~a.passes
        parts(end + 1) = sprintf("%s %s (%s)", a.holdout, a.region, a.reason); %#ok<AGROW>
    end
end
ex = strings(0, 1);
for e = excluded
    ex(end + 1) = sprintf("%s (%s)", e.holdout, e.reason); %#ok<AGROW>
end
s = "Not validated: " + strjoin(parts, "; ");
if isempty(parts)
    s = "Not validated: none of the counted pairs fails";
end
if isempty(ex)
    s = s + ". Not counted: none.";
else
    s = s + ". Not counted (outside the BoL 25 degC envelope by design): " + strjoin(ex, "; ") + ".";
end
end
