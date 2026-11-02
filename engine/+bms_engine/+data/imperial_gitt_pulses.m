function [pulses, info] = imperial_gitt_pulses(rec, capacity_ah, opts)
%IMPERIAL_GITT_PULSES Segment the discharge pulses of an Imperial GITT record for fit_pulses.
%   [pulses, info] = bms_engine.data.imperial_gitt_pulses(rec, capacity_ah)
%
%   rec          record from imperial_rpt (fields t [s], i [A, +charge/-discharge], v [V])
%   capacity_ah  cell capacity used for the SOC axis (C/10 capacity of the same RPT); NaN
%                gives NaN SOC values but still segments the pulses
%   opts.RestCurrentA   rest when |i| < this (default 0.05 A)
%   opts.MinRestS       a rest must last at least this long before an onset counts (default 60 s)
%   opts.IPulseNominalA nominal pulse current magnitude [A]; default: estimated from the data
%                       as the median of the samples below half the most negative current
%   opts.MaxRampSamples samples allowed between the last rest sample and the onset (default 5)
%   opts.MinBeforeGapS  v_before must be logged at least this long before the onset sample
%                       (default 0.05 s): Expt 1 cells J, K, L, M log one sample 0.002 s before
%                       the first pulse-current sample with current 0 but the voltage already
%                       dropped (channel skew); that sample is skipped
%
%   Segmentation (contract shared with the identification study):
%     onset     first sample with i <= -0.5 * |i_pulse_nominal| after a rest of >= MinRestS
%     v_before  last rest sample before the onset
%     v_step    the onset sample itself (first sample at/after the step)
%     i_pulse   mean current over the pulse samples
%     end       first rest sample after the pulse
%     t_relax / v_relax  rest after the pulse, from the pulse end to the sample before the
%               next onset (or the record end), t_relax starting at 0
%     soc       1 - Ah discharged from the first onset to this onset / capacity_ah
%               (soc = 1 at the first onset: the cell rests there after a CC-CV 4.2 V charge;
%               info.v_before_first should be about 4.17-4.19 V)
%
%   pulses is a struct array with exactly the fit_pulses fields: soc, i_pulse, v_before,
%   v_step, t_relax, v_relax, duration_s (pulse duration Tp = t(end) - t(onset), the same
%   value as info.duration_s; fit_pulses needs it for the RC saturation factor and the
%   relaxation SOC). info holds n_pulses, onset_idx, end_idx, before_idx,
%   duration_s, ah_discharged (from the first onset to each onset), dt_step_s (time from the
%   last rest sample to the onset sample), v_before_first, i_pulse_nominal_a,
%   idx_range = [first onset, numel(rec.t)], t_range_s, capacity_ah.
%
%   Data note (Expt 5 cell A RPT0): the first post-onset sample is 0.23-0.30 s after the
%   last rest sample, not 0.1 s; the rest after a pulse is logged at 1 s with the final 60 s
%   before the next onset at 0.1 s; the last pulse is cut short by the 2.5 V limit.

arguments
    rec struct
    capacity_ah (1, 1) double = NaN
    opts.RestCurrentA (1, 1) double = 0.05
    opts.MinRestS (1, 1) double = 60
    opts.IPulseNominalA (1, 1) double = NaN
    opts.MaxRampSamples (1, 1) double = 5
    opts.MinBeforeGapS (1, 1) double = 0.05
end

t = rec.t(:);
i = rec.i(:);
v = rec.v(:);
n = numel(t);
assert(n > 10 && numel(i) == n && numel(v) == n, "bms_engine:data:badRecord", "rec needs t, i, v columns of equal length");

i_nom = opts.IPulseNominalA;
if isnan(i_nom)
    i_min = min(i);
    assert(i_min < -opts.RestCurrentA, "bms_engine:data:noDischarge", "record holds no discharge current");
    i_nom = abs(median(i(i < 0.5 * i_min)));
end
thr = -0.5 * i_nom;

rest = abs(i) < opts.RestCurrentA;
% start index of the rest run that each rest sample belongs to (0 for non-rest samples)
run_start = zeros(n, 1);
for k = 1:n
    if rest(k)
        if k > 1 && rest(k - 1)
            run_start(k) = run_start(k - 1);
        else
            run_start(k) = k;
        end
    end
end

cand = find([false; i(2:end) <= thr & i(1:end - 1) > thr]);   % step-down into pulse current
onset = zeros(0, 1);
before = zeros(0, 1);
for c = cand'
    j = c - 1;
    while j >= 1 && ~rest(j) && c - j <= opts.MaxRampSamples
        j = j - 1;
    end
    if j < 1 || ~rest(j)
        continue                                   % no rest right before the step (e.g. a current change inside a pulse)
    end
    rest_s = t(j) - t(run_start(j));
    if rest_s < opts.MinRestS && run_start(j) > 1
        continue                                   % short interruption, not a GITT rest
    end
    % channel skew (Expt 1 cells J, K, L, M): the cycler logs one sample 0.002 s before the
    % first pulse-current sample whose current is still 0 but whose voltage has already
    % dropped; a rest sample that close to the onset is not "before" the step, so step back
    while j > 1 && rest(j - 1) && t(c) - t(j) < opts.MinBeforeGapS
        j = j - 1;
    end
    onset(end + 1, 1) = c; %#ok<AGROW>
    before(end + 1, 1) = j; %#ok<AGROW>
end
assert(~isempty(onset), "bms_engine:data:noPulses", "no discharge pulse onset found (threshold %.3f A)", thr);

% charge moved (Ah, +charge) by trapezoid integration; Ah discharged = q(onset1) - q(k)
q = [0; cumsum(0.5 * (i(1:end - 1) + i(2:end)) .* diff(t))] / 3600;
m = numel(onset);
pulses = repmat(struct("soc", NaN, "i_pulse", NaN, "v_before", NaN, "v_step", NaN, "t_relax", [], "v_relax", [], ...
    "duration_s", NaN), 1, m);
end_idx = zeros(m, 1);
dur = zeros(m, 1);
ah_dis = zeros(m, 1);
for k = 1:m
    s = onset(k);
    e = s + find(rest(s + 1:end), 1);              % first rest sample after the pulse
    if isempty(e)
        e = n;                                     % the record ends inside the pulse
        relax_t = t(e);
        relax_v = v(e);
    else
        if k < m
            r_end = before(k + 1);                 % up to the last rest sample before the next onset
        else
            r_end = n;
        end
        relax_t = t(e:r_end) - t(e);
        relax_v = v(e:r_end);
    end
    end_idx(k) = e;
    dur(k) = t(e) - t(s);
    ah_dis(k) = q(onset(1)) - q(s);
    pulses(k).soc = 1 - ah_dis(k) / capacity_ah;
    pulses(k).i_pulse = mean(i(s:e - 1));
    pulses(k).v_before = v(before(k));
    pulses(k).v_step = v(s);
    pulses(k).t_relax = relax_t(:);
    pulses(k).v_relax = relax_v(:);
    pulses(k).duration_s = dur(k);
end

info = struct();
info.n_pulses = m;
info.onset_idx = onset;
info.before_idx = before;
info.end_idx = end_idx;
info.duration_s = dur;
info.ah_discharged = ah_dis;
info.soc = [pulses.soc]';
info.dt_step_s = t(onset) - t(before);
info.v_before_first = v(before(1));
info.i_pulse_nominal_a = i_nom;
info.rest_current_a = opts.RestCurrentA;
info.idx_range = [onset(1), n];
info.t_range_s = [t(onset(1)), t(n)];
info.capacity_ah = capacity_ah;
end
