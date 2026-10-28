function cfg = scenario_cuv(cfg)
%SCENARIO_CUV Cell undervoltage scenario for the unified 1S4P SIL model.
%   Starts at 5% SOC and requests 50 A of discharge. The CUV thresholds are
%   selected to demonstrate low-voltage Trip, current cutoff, voltage
%   rebound, and delayed Recovery within the stop time.
%   All values are illustrative structural test settings, not approved
%   M50T/BMS limits.
%
%   thresholds order:
%     [COV trip, COV recovery, CUV trip, CUV recovery,
%      OCC trip, OCC recovery, OCD trip, OCD recovery]
%   Currents use positive = charge, negative = discharge, so the OCD
%   thresholds are negative.

cfg.initial_soc = 0.05;
cfg.command_current_a = -50; % Pack convention: negative = discharge.
cfg.current_mode = "discharge";
cfg.target_index = 2;
cfg.thresholds = single([5.00 4.90 3.45 3.50 100 10 -100 -10]);
end
