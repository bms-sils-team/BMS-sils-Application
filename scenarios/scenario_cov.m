function cfg = scenario_cov(cfg)
%SCENARIO_COV Cell overvoltage scenario for the unified 1S4P SIL model.
%   Starts at 95% SOC and requests 50 A of charge so the terminal voltage is
%   above the COV Trip threshold from t=0. The post-cutoff voltage stays
%   above the Recovery threshold, so COV is expected to remain tripped.
%   All values are illustrative structural test settings, not approved
%   M50T/BMS limits.
%
%   thresholds order:
%     [COV trip, COV recovery, CUV trip, CUV recovery,
%      OCC trip, OCC recovery, OCD trip, OCD recovery]
%   Currents use positive = charge, negative = discharge, so the OCD
%   thresholds are negative.

cfg.initial_soc = 0.95;
cfg.command_current_a = 50; % Pack convention: positive = charge.
cfg.current_mode = "charge";
cfg.target_index = 1;
cfg.thresholds = single([4.20 4.10 2.00 2.20 100 10 -100 -10]);
cfg.expect_recovery = false;
end
