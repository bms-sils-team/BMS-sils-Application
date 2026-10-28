function cfg = scenario_ocd(cfg)
%SCENARIO_OCD Discharge overcurrent scenario for the unified 1S4P SIL model.
%   Starts at 50% SOC and requests 50 A of discharge (-50 A), beyond the
%   -40 A OCD Trip threshold. After the FET cutoff the current is zero,
%   which satisfies the -5 A Recovery threshold, and the discharge request
%   is reapplied.
%   All values are illustrative structural test settings, not approved
%   pack or BMS limits.
%
%   thresholds order:
%     [COV trip, COV recovery, CUV trip, CUV recovery,
%      OCC trip, OCC recovery, OCD trip, OCD recovery]
%   Currents use positive = charge, negative = discharge, so the OCD
%   thresholds are negative.

cfg.initial_soc = 0.50;
cfg.command_current_a = -50; % Pack convention: negative = discharge.
cfg.current_mode = "discharge";
cfg.target_index = 4;
cfg.thresholds = single([5.00 4.90 2.00 2.20 100 10 -40 -5]);
cfg.stop_time_s = 4;
end
