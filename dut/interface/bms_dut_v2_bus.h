/*
 * BMS SILS DUT interface v2: optional bus fault entry.
 *
 * A pack can have two parts that talk over a bus: a host MCU with the firmware under test, and an IC that
 * measures and protects (a gauge IC, an AFE). The bus between them can fail while both parts go on. A DUT
 * whose simulation part has such a bus defines this entry, and the platform can then take the bus away
 * during a run:
 *
 *   void bms_dut_bus_lost_v2(int32_t lost);
 *
 * - Optional. A DUT without a bus does not define it, and the platform does not offer the fault for it.
 * - lost != 0: from now on every transfer of the firmware on the bus fails (no acknowledge), a read and a
 *   write alike, so nothing the firmware writes reaches the IC. lost == 0: the bus works again.
 * - A level, not an event: it holds until the next call. The platform calls the entry before the call of
 *   bms_dut_step_v2 (and before bms_dut_command_v2) of the first tick, with 0, and of every tick in
 *   which the level changes.
 * - Only the bus is taken away. The model of the IC goes on in every tick: its measurement stays valid,
 *   it protects and it drives its FET pins by its own decisions. That is the difference to a measurement
 *   that is not valid (every input NaN), where the IC cannot protect.
 * - It is a fault of the simulation, not an input of the firmware. The simulation part of the DUT defines
 *   it (the model of the bus or of the IC), never the firmware under test. The platform's virtual gauge
 *   (dut/examples/gauge_host_smbus/sim/virtual_gauge.c) defines it, so a DUT built with the virtual
 *   gauge has it.
 * - It must be defined in this form, with external linkage. The platform builder exports it next to
 *   bms_dut_step_v2 and records it in build_record.json ("bus").
 */

#ifndef BMS_DUT_V2_BUS_H
#define BMS_DUT_V2_BUS_H

#include <stdint.h>

void bms_dut_bus_lost_v2(int32_t lost);

#endif
