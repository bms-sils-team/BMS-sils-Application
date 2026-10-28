function code = injector_code()
%INJECTOR_CODE Source of the tick-rate sensor-fault injector MATLAB Function block.
%   type: 0 none, 1 offset (+value), 2 frozen (holds the last sample before t0),
%         3 NaN dropout, 4 quantize (step), 5 additive noise (precomputed timeseries).
%   Active while t0 <= t < t1. Runs at the DUT tick rate (after the ZOH), so the
%   logged output is exactly the sample the DUT received.
code = join([
    "function y = inject(x, t, ftype, t0, t1, value, step, noise)"
    "%#codegen"
    "persistent held"
    "if isempty(held)"
    "    held = x;"
    "end"
    "active = (t >= t0) && (t < t1);"
    "if ~active"
    "    held = x;"
    "    y = x;"
    "    return"
    "end"
    "switch ftype"
    "    case 1"
    "        y = x + value;"
    "    case 2"
    "        y = held;"
    "    case 3"
    "        y = NaN;"
    "    case 4"
    "        y = round(x / step) * step;"
    "    case 5"
    "        y = x + noise;"
    "    otherwise"
    "        y = x;"
    "end"
    "end"
    ], newline);
code = char(code);
end
