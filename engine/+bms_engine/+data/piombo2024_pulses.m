function [long, short, holdout, info] = piombo2024_pulses(rec, capacity_ah, opts)
%PIOMBO2024_PULSES Segment a single-cell HPPC / multi-sine record of Piombo et al. (2024).
%   [long, short, holdout, info] = bms_engine.data.piombo2024_pulses(rec, capacity_ah)
%
%   rec          record from piombo2024("hppc", ...): t [s], i [A, +charge/-discharge], v [V];
%                the optional fields step and cycle are used ONLY to cross-check the result
%   capacity_ah  cell capacity of the SOC axis (the C/20 capacity of the same cell); NaN gives
%                NaN SOC values but still segments the record
%   opts.RestCurrentA       rest when |i| < this (default 0.05 A)
%   opts.MinRestS           a run of rest samples is a rest when it lasts at least this long
%                           (default 20 s: half the shortest rest of the protocol, 40 s; the
%                           longest run of near-zero samples inside a multi-sine step of the 19
%                           NMC cells is 0.7 s). The run at the start or at the end of the
%                           record is a rest whatever its length.
%   opts.ConstantTolerance  a segment is a constant-current pulse when every one of its samples
%                           is within this fraction of the segment's median current (default
%                           0.02; the pulses of the files stay within 0.1 %)
%   opts.LongPulseMinS      a constant-current discharge that lasts at least this long is a
%                           long pulse (default 60 s; the protocol has 360 s and 10 s pulses)
%   opts.MinBeforeGapS      v_before must be logged at least this long before the onset sample
%                           (default 0.05 s, the channel-skew guard of imperial_gitt_pulses;
%                           these files log the last rest sample 0.12 s or more before it)
%
%   Segmentation by current and rest only:
%     rest     a run of samples with |i| < RestCurrentA that lasts >= MinRestS
%     segment  the samples between two rests. Its kind:
%                "long_discharge"   constant current < 0, duration >= LongPulseMinS   (1C, 6 min)
%                "short_discharge"  constant current < 0, shorter                     (-2.66 A, 10 s)
%                "charge"           constant current > 0                              (+2.0 A, 10 s)
%                "variable"         anything else                                     (multi-sine)
%   Pulse contract (shared with imperial_gitt_pulses and fit_pulses):
%     onset     first sample of the segment (the first sample under current after the rest)
%     v_before  last rest sample before the onset
%     v_step    the onset sample itself (the first sample at/after the current step)
%     i_pulse   mean current over the segment
%     end       first rest sample after the segment
%     duration_s  t(end) - t(onset)
%     t_relax / v_relax  the rest after the pulse, from the pulse end to the last rest sample
%               before the next segment (or the record end), t_relax starting at 0
%     soc       1 + (Ah moved from the first sample of the record to the v_before sample) /
%               capacity_ah, by trapezoid integration of the current: SOC 1 at the first sample
%               (the record starts rested after the CC-CV charge to 4.2 V), and the SOC of the
%               rested state that the pulse starts from
%
%   long, short  struct arrays with exactly the fit_pulses fields (soc, i_pulse, v_before,
%               v_step, t_relax, v_relax, duration_s): the long discharge pulses with their
%               rests (two-RC fit) and the short discharge pulses (R0 from the step)
%   holdout     the samples of the charge pulses and of the variable-current (multi-sine)
%               segments, first to last sample under current: mask (n x 1 logical),
%               charge_pulse, multisine (the two parts of mask), window (n x 1, the index of
%               the window a sample belongs to, 0 outside) and windows (struct array: kind
%               "charge_pulse" | "multisine", first, last, t_start_s, t_end_s, n_samples,
%               i_min_a, i_max_a, soc_start, cycle, step). No voltage sample of a hold-out
%               window is part of long or short (asserted; info.fit_mask marks every sample
%               whose voltage long and short hold). The CURRENT of the whole record, hold-out
%               windows included, is integrated for the SOC of the pulses.
%   info        n_segments, n_long, n_short, n_charge, n_variable, segments (struct array:
%               kind, first, last, before, after, n_samples, duration_s, i_median_a, i_min_a,
%               i_max_a, cycle, step), long / short (per pulse: segment, onset_idx, before_idx,
%               end_idx, duration_s, dt_step_s = time from v_before to the onset sample, soc,
%               i_pulse_a, relax_s, relax_n, cycle), n_no_rest_before (discharge pulses at the
%               start of the record, not returned), fit_mask, ah_net, soc_end, v_first,
%               capacity_ah, the options, and step_check: the cross-check against the cycler's
%               step index (available, ok, issues, expected_steps = 10 / 12 / 14 for the long,
%               short and charge pulses, or rec.pulse_steps when the record names other
%               indices, as the reader does for the aged cell Y1; steps and cycles found per
%               kind, n_variable_step_samples_at_rest). A failed cross-check raises the warning
%               bms_engine:data:stepIndexMismatch; the segmentation by current stands.

arguments
    rec struct
    capacity_ah (1, 1) double = NaN
    opts.RestCurrentA (1, 1) double = 0.05
    opts.MinRestS (1, 1) double = 20
    opts.ConstantTolerance (1, 1) double = 0.02
    opts.LongPulseMinS (1, 1) double = 60
    opts.MinBeforeGapS (1, 1) double = 0.05
end

t = rec.t(:);
i = rec.i(:);
v = rec.v(:);
n = numel(t);
assert(n > 10 && numel(i) == n && numel(v) == n, "bms_engine:data:badRecord", "rec needs t, i, v columns of equal length");
has_step = isfield(rec, "step") && numel(rec.step) == n;
has_cycle = isfield(rec, "cycle") && numel(rec.cycle) == n;
step = nan(n, 1);
cyc = nan(n, 1);
if has_step
    step = double(rec.step(:));
end
if has_cycle
    cyc = double(rec.cycle(:));
end

% ---- rests: runs of rest samples of at least MinRestS (or at the start / end of the record)
rest = abs(i) < opts.RestCurrentA;
d = diff([false; rest; false]);
run_first = find(d == 1);
run_last = find(d == -1) - 1;
is_rest_run = (t(run_last) - t(run_first)) >= opts.MinRestS | run_first == 1 | run_last == n;
in_rest = false(n, 1);
for k = find(is_rest_run)'
    in_rest(run_first(k):run_last(k)) = true;
end

% ---- segments under current: the samples between two rests
d = diff([false; ~in_rest; false]);
seg_first = find(d == 1);
seg_last = find(d == -1) - 1;
m_total = numel(seg_first);
assert(m_total > 0, "bms_engine:data:noPulses", "no segment under current found (rest below %.3f A)", opts.RestCurrentA);

% charge moved (Ah, +charge) by trapezoid integration from the first sample
q = [0; cumsum(0.5 * (i(1:end - 1) + i(2:end)) .* diff(t))] / 3600;

kind = strings(m_total, 1);
before = zeros(m_total, 1);        % last rest sample before the onset (0: the record starts under current)
after = zeros(m_total, 1);         % first rest sample after the segment (n: the record ends inside it)
i_med = zeros(m_total, 1);
dur = zeros(m_total, 1);
for m = 1:m_total
    a = seg_first(m);
    b = seg_last(m);
    x = i(a:b);
    i_med(m) = median(x);
    is_const = abs(i_med(m)) >= opts.RestCurrentA && all(abs(x - i_med(m)) <= opts.ConstantTolerance * abs(i_med(m)));
    after(m) = min(b + 1, n);
    dur(m) = t(after(m)) - t(a);
    if ~is_const
        kind(m) = "variable";
    elseif i_med(m) > 0
        kind(m) = "charge";
    elseif dur(m) >= opts.LongPulseMinS
        kind(m) = "long_discharge";
    else
        kind(m) = "short_discharge";
    end
    % a rest sample closer than MinBeforeGapS to the onset is not "before" the step (channel
    % skew, see imperial_gitt_pulses): step back inside the rest
    j = a - 1;
    while j > 1 && rest(j - 1) && t(a) - t(j) < opts.MinBeforeGapS
        j = j - 1;
    end
    before(m) = j;
end

% ---- pulses for fit_pulses and the hold-out windows
empty_pulse = struct("soc", NaN, "i_pulse", NaN, "v_before", NaN, "v_step", NaN, "t_relax", [], "v_relax", [], "duration_s", NaN);
long = repmat(empty_pulse, 1, 0);
short = repmat(empty_pulse, 1, 0);
empty_meta = struct("segment", {}, "onset_idx", {}, "before_idx", {}, "end_idx", {}, "duration_s", {}, "dt_step_s", {}, ...
    "soc", {}, "i_pulse_a", {}, "relax_s", {}, "relax_n", {}, "cycle", {});
meta_long = empty_meta;
meta_short = empty_meta;
windows = struct("kind", {}, "first", {}, "last", {}, "t_start_s", {}, "t_end_s", {}, "n_samples", {}, "i_min_a", {}, "i_max_a", {}, ...
    "soc_start", {}, "cycle", {}, "step", {});
fit_mask = false(n, 1);
chg_mask = false(n, 1);
ms_mask = false(n, 1);
window = zeros(n, 1);
n_no_rest_before = 0;
for m = 1:m_total
    a = seg_first(m);
    b = seg_last(m);
    e = after(m);
    if kind(m) == "long_discharge" || kind(m) == "short_discharge"
        if before(m) < 1
            n_no_rest_before = n_no_rest_before + 1;    % no rested state before the step: not a pulse
            continue
        end
        if b < n
            if m < m_total
                r_end = before(m + 1);                 % up to the last rest sample before the next segment
            else
                r_end = n;
            end
            relax_t = t(e:r_end) - t(e);
            relax_v = v(e:r_end);
            fit_mask(e:r_end) = true;
        else
            relax_t = 0;                               % the record ends inside the pulse
            relax_v = v(e);
        end
        p = empty_pulse;
        p.soc = 1 + q(before(m)) / capacity_ah;
        p.i_pulse = mean(i(a:b));
        p.v_before = v(before(m));
        p.v_step = v(a);
        p.t_relax = relax_t(:);
        p.v_relax = relax_v(:);
        p.duration_s = dur(m);
        fit_mask([before(m), a]) = true;
        mt = struct("segment", m, "onset_idx", a, "before_idx", before(m), "end_idx", e, "duration_s", dur(m), ...
            "dt_step_s", t(a) - t(before(m)), "soc", p.soc, "i_pulse_a", p.i_pulse, "relax_s", relax_t(end), ...
            "relax_n", numel(relax_t), "cycle", cyc(a));
        if kind(m) == "long_discharge"
            long(end + 1) = p; %#ok<AGROW>
            meta_long(end + 1) = mt; %#ok<AGROW>
        else
            short(end + 1) = p; %#ok<AGROW>
            meta_short(end + 1) = mt; %#ok<AGROW>
        end
    else
        if kind(m) == "charge"
            chg_mask(a:b) = true;
            wkind = "charge_pulse";
        else
            ms_mask(a:b) = true;
            wkind = "multisine";
        end
        window(a:b) = numel(windows) + 1;
        windows(end + 1) = struct("kind", wkind, "first", a, "last", b, "t_start_s", t(a), "t_end_s", t(b), "n_samples", b - a + 1, ...
            "i_min_a", min(i(a:b)), "i_max_a", max(i(a:b)), "soc_start", 1 + q(max(before(m), 1)) / capacity_ah, ...
            "cycle", cyc(a), "step", step(a)); %#ok<AGROW>
    end
end
ho_mask = chg_mask | ms_mask;
assert(~any(fit_mask & ho_mask), "bms_engine:data:holdoutLeak", ...
    "piombo2024_pulses: %d samples are both in a pulse for fitting and in a hold-out window", nnz(fit_mask & ho_mask));
holdout = struct("mask", ho_mask, "charge_pulse", chg_mask, "multisine", ms_mask, "window", window, "windows", windows);

info = struct();
info.n_segments = m_total;
info.n_long = numel(long);
info.n_short = numel(short);
info.n_charge = nnz(kind == "charge");
info.n_variable = nnz(kind == "variable");
info.n_no_rest_before = n_no_rest_before;
info.segments = struct("kind", num2cell(kind), "first", num2cell(seg_first), "last", num2cell(seg_last), "before", num2cell(before), ...
    "after", num2cell(after), "n_samples", num2cell(seg_last - seg_first + 1), "duration_s", num2cell(dur), ...
    "i_median_a", num2cell(i_med), "i_min_a", num2cell(arrayfun(@(a, b) min(i(a:b)), seg_first, seg_last)), ...
    "i_max_a", num2cell(arrayfun(@(a, b) max(i(a:b)), seg_first, seg_last)), "cycle", num2cell(cyc(seg_first)), "step", num2cell(step(seg_first)));
info.long = columns_of(meta_long);
info.short = columns_of(meta_short);
info.fit_mask = fit_mask;
info.ah_net = q(end);
info.soc_end = 1 + q(end) / capacity_ah;
info.v_first = v(1);
info.capacity_ah = capacity_ah;
info.rest_current_a = opts.RestCurrentA;
info.min_rest_s = opts.MinRestS;
info.constant_tolerance = opts.ConstantTolerance;
info.long_pulse_min_s = opts.LongPulseMinS;
info.min_before_gap_s = opts.MinBeforeGapS;
if has_step
    cyc_in = [];
    if has_cycle
        cyc_in = cyc;
    end
    pulse_steps = [10 12 14];                       % the "P" cells; the reader names other indices (Y1: 4 6 8)
    if isfield(rec, "pulse_steps") && numel(rec.pulse_steps) == 3
        pulse_steps = double(rec.pulse_steps(:)');
    end
    info.step_check = step_check(step, cyc_in, kind, seg_first, seg_last, rest, pulse_steps);
    if ~info.step_check.ok
        warning("bms_engine:data:stepIndexMismatch", "piombo2024_pulses: the segmentation by current and the step index differ: %s", ...
            strjoin(info.step_check.issues, "; "));
    end
else
    info.step_check = struct("available", false, "ok", true, "issues", strings(0, 1), "expected_steps", struct(), "steps", struct(), ...
        "cycles", struct(), "n_variable_step_samples_at_rest", 0);
end
end


function c = columns_of(meta)
% struct array (one element per pulse) -> struct of column vectors
c = struct();
for f = string(fieldnames(meta))'
    c.(f) = reshape([meta.(f)], [], 1);
end
c.n = numel(meta);
end


function chk = step_check(step, cyc, kind, seg_first, seg_last, rest, pulse_steps)
%STEP_CHECK The cycler's step index against the segmentation by current: one step index per
%   kind (pulse_steps: 10 the long pulses, 12 the short discharge pulses, 14 the charge pulses
%   in the files of the "P" cells), the same samples either way, every variable-current
%   segment inside one step whose index is none of those, and (with a cycle index) one segment
%   of every kind per cycle.
expected = struct("long_discharge", pulse_steps(1), "short_discharge", pulse_steps(2), "charge", pulse_steps(3));
kinds = ["long_discharge", "short_discharge", "charge", "variable"];
issues = strings(0, 1);
steps = struct();
cycles = struct();
n = numel(step);
n_at_rest = 0;
for kd = kinds
    idx = find(kind == kd)';
    vals = zeros(1, 0);
    mask = false(n, 1);
    for m = idx
        r = seg_first(m):seg_last(m);
        mask(r) = true;
        u = unique(step(r))';
        if numel(u) ~= 1
            issues(end + 1, 1) = sprintf("the %s segment at sample %d spans the step indices %s", kd, seg_first(m), mat2str(u)); %#ok<AGROW>
        end
        vals = [vals, u]; %#ok<AGROW>
    end
    vals = unique(vals);
    steps.(kd) = vals;
    if kd == "variable"
        if any(ismember(vals, [expected.long_discharge, expected.short_discharge, expected.charge]))
            issues(end + 1, 1) = sprintf("variable-current segments carry a pulse step index (%s)", mat2str(vals)); %#ok<AGROW>
        end
        outside = ismember(step, vals) & ~mask;
        n_at_rest = nnz(outside & rest);
        if any(outside & ~rest)
            issues(end + 1, 1) = sprintf("%d samples under current carry a variable-current step index outside the variable segments", nnz(outside & ~rest)); %#ok<AGROW>
        end
    else
        if ~isequal(vals, expected.(kd))
            issues(end + 1, 1) = sprintf("the %s segments carry the step indices %s, expected %d", kd, mat2str(vals), expected.(kd)); %#ok<AGROW>
        end
        if ~isequal(mask, step == expected.(kd))
            issues(end + 1, 1) = sprintf("the samples of step index %d (%d) and of the %s segments (%d) differ", ...
                expected.(kd), nnz(step == expected.(kd)), kd, nnz(mask)); %#ok<AGROW>
        end
    end
    if ~isempty(cyc)
        cycles.(kd) = cyc(seg_first(kind == kd))';
    end
end
if ~isempty(cyc)
    c1 = cycles.long_discharge;
    if ~(isequal(c1, cycles.short_discharge) && isequal(c1, cycles.charge) && isequal(c1, cycles.variable) && numel(unique(c1)) == numel(c1))
        issues(end + 1, 1) = "the cycle index does not hold one segment of every kind per cycle";
    end
end
chk = struct("available", true, "ok", isempty(issues), "issues", issues, "expected_steps", expected, "steps", steps, ...
    "cycles", cycles, "n_variable_step_samples_at_rest", n_at_rest);
end
