function c = dut_command_slots()
%DUT_COMMAND_SLOTS The values of the optional command and report entries of the DUT interface.
%   c = bms_engine.dut_command_slots()
%
%   c.names         1x16 string: the command values in the order of bms_dut_command_v2
%                   (dut/interface/bms_dut_v2_command.h)
%   c.defaults      1x16 double: what a job that sets no command gives the DUT, the levels of a
%                   pack that runs on its own; a slot without a value holds c.none
%   c.report_names  1x16 string: the report values in the order of bms_dut_report_v2
%                   (dut/interface/bms_dut_v2_report.h)
%   c.none          the value of a slot without a value (BMS_DUT_V2_CMD_NONE, BMS_DUT_V2_RPT_NONE)
%
%   The same names and defaults as bms_core/dut_build.py (COMMAND_NAMES, COMMAND_DEFAULTS,
%   REPORT_NAMES); tests/python/test_tier_b_commands.py compares the two.
c = struct();
c.names = ["charge_request", "discharge_request", "shutdown_request", "charger_present", "button", "fault_reset", ...
    "heartbeat", "heater_request", "fan_request", "balancing_request", "spare_10", "spare_11", "spare_12", "spare_13", ...
    "spare_14", "spare_15"];
c.none = -1.0e30;
c.defaults = [1, 1, 0, 0, 0, 0, 1, 0, 0, 0, c.none, c.none, c.none, c.none, c.none, c.none];
c.report_names = ["charge_voltage_v", "charge_current_a", "charge_limit_a", "discharge_limit_a", "alive_counter", ...
    "fault_pin", "power_mode", "heater_drive", "fan_drive", "balancing_active", "spare_10", "spare_11", "spare_12", ...
    "spare_13", "spare_14", "spare_15"];
end
