function sel = select_rule_candidate(names, n_changed, h1_rmse_mv, h1_max_mv, h2_rmse_mv, opts)
%SELECT_RULE_CANDIDATE The selection rule of the candidate identification rules.
%   sel = bms_engine.ident.select_rule_candidate(names, n_changed, h1_rmse_mv, h1_max_mv, h2_rmse_mv)
%
%   The rule was fixed on 2026-11-30 before any number of the candidates existed; this
%   function applies it and nothing else:
%     - among the candidates, the lowest RMSE on the hold-out H2 (the constant discharge at
%       0.5C, SOC window 0.1..0.9), counting only candidates that keep the primary hold-out H1
%       within 20 mV RMSE and 50 mV largest error (both limits included)
%     - candidates within 0.5 mV of that lowest H2 RMSE are tied with it: of those the one
%       that changes fewer rules against today's rules is taken
%     - of those with the same number of changed rules, the one with the lower H1 RMSE
%   When no candidate keeps H1 inside the limits, nothing is selected (sel.selected is "").
%
%   names        candidate names (1 x n strings)
%   n_changed    number of rules each candidate changes against today's rules (0, 1 or 2)
%   h1_rmse_mv, h1_max_mv   RMSE and largest error on H1 [mV]
%   h2_rmse_mv   RMSE on H2 [mV]; a candidate without a finite number is not eligible
%   opts.H1RmseLimitMv (20), opts.H1MaxLimitMv (50), opts.TieMv (0.5): the numbers of the rule
%
%   sel: rule (text), h1_rmse_limit_mv, h1_max_limit_mv, tie_mv, candidates, n_changed_rules,
%   h1_rmse_mv, h1_max_abs_mv, h2_rmse_mv, eligible, lowest (name with the lowest H2 RMSE among
%   the eligible), lowest_h2_rmse_mv, tied (eligible and within TieMv of the lowest),
%   selected, selected_index (0: none), reasoning (generated text).

arguments
    names (1, :) string
    n_changed (1, :) double
    h1_rmse_mv (1, :) double
    h1_max_mv (1, :) double
    h2_rmse_mv (1, :) double
    opts.H1RmseLimitMv (1, 1) double = 20
    opts.H1MaxLimitMv (1, 1) double = 50
    opts.TieMv (1, 1) double = 0.5
end
n = numel(names);
assert(n >= 1 && numel(n_changed) == n && numel(h1_rmse_mv) == n && numel(h1_max_mv) == n && numel(h2_rmse_mv) == n, ...
    "bms_engine:ident:selection", "select_rule_candidate: every input needs one value per candidate");

elig = h1_rmse_mv <= opts.H1RmseLimitMv & h1_max_mv <= opts.H1MaxLimitMv & isfinite(h2_rmse_mv);
sel = struct("rule", sprintf("lowest RMSE on H2 in SOC 0.1..0.9 among the candidates that keep H1 within %g mV RMSE and %g mV largest error; candidates within %g mV of that lowest H2 RMSE are tied with it: the one that changes fewer rules is taken, then the one with the lower H1 RMSE", ...
        opts.H1RmseLimitMv, opts.H1MaxLimitMv, opts.TieMv), ...
    "h1_rmse_limit_mv", opts.H1RmseLimitMv, "h1_max_limit_mv", opts.H1MaxLimitMv, "tie_mv", opts.TieMv, ...
    "candidates", {cellstr(names)}, "n_changed_rules", n_changed, "h1_rmse_mv", h1_rmse_mv, "h1_max_abs_mv", h1_max_mv, "h2_rmse_mv", h2_rmse_mv, ...
    "eligible", elig, "lowest", "", "lowest_h2_rmse_mv", NaN, "tied", false(1, n), "selected", "", "selected_index", 0, "reasoning", "");
if ~any(elig)
    sel.reasoning = sprintf("No candidate keeps H1 within %g mV RMSE and %g mV largest error: the rule selects nothing.", opts.H1RmseLimitMv, opts.H1MaxLimitMv);
    return
end
best = min(h2_rmse_mv(elig));
tied = elig & h2_rmse_mv <= best + opts.TieMv;
k_t = find(tied);
[~, o] = sortrows([n_changed(k_t)', h1_rmse_mv(k_t)']);        % fewer changed rules first, then the lower H1 RMSE
k_sel = k_t(o(1));
k_low = find(elig & h2_rmse_mv == best, 1);
sel.lowest = names(k_low);
sel.lowest_h2_rmse_mv = best;
sel.tied = tied;
sel.selected = names(k_sel);
sel.selected_index = k_sel;

txt = sprintf("Eligible (H1 within %g / %g mV): %s. Not eligible: %s. Lowest H2 RMSE among the eligible: %s with %.2f mV.", opts.H1RmseLimitMv, opts.H1MaxLimitMv, ...
    list_with(names(elig), h2_rmse_mv(elig)), list_or_none(names(~elig)), names(k_low), best);
if nnz(tied) > 1
    txt = txt + sprintf(" Within %g mV of it: %s. Rules changed: %s.", opts.TieMv, list_with(names(tied), h2_rmse_mv(tied)), ...
        strjoin(names(tied) + " " + string(n_changed(tied)), ", "));
    fewest = tied & n_changed == min(n_changed(tied));
    if nnz(fewest) > 1
        txt = txt + sprintf(" Fewest changed rules: %s; the lower H1 RMSE decides (%s).", strjoin(names(fewest), ", "), list_with(names(fewest), h1_rmse_mv(fewest)));
    else
        txt = txt + " The one that changes fewer rules is taken.";
    end
else
    txt = txt + sprintf(" No other eligible candidate is within %g mV of it.", opts.TieMv);
end
sel.reasoning = txt + sprintf(" Selected: %s (H2 RMSE %.2f mV; H1 %.2f / %.2f mV).", names(k_sel), h2_rmse_mv(k_sel), h1_rmse_mv(k_sel), h1_max_mv(k_sel));
end


function s = list_with(names, values)
p = strings(1, numel(names));
for k = 1:numel(names)
    p(k) = sprintf("%s %.2f mV", names(k), values(k));
end
s = strjoin(p, ", ");
end


function s = list_or_none(x)
if isempty(x)
    s = "none";
else
    s = strjoin(string(x), ", ");
end
end
