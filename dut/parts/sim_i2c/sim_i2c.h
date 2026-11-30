/*
 * Platform part "sim_i2c": the I2C controllers of the MCU of a host adapter, byte by byte (docs/ai_adapter.md,
 * "Platform parts").
 *
 * The controller side of a simulated microcontroller for the stand-ins of a vendor library whose I2C calls are the
 * steps of a transfer (put bytes into a transmit FIFO, start a phase, look at the status, take the received bytes),
 * such as TI DriverLib. The device on every bus is the virtual gauge: a phase reaches it through GaugeSmbus_Read and
 * GaugeSmbus_Write of the part "gauge_smbus", which frame the gauge's bytes. It is platform code: not part of the
 * firmware under test, not drafted, and it holds no protection logic and reads no byte's meaning. A stand-in of a
 * vendor function translates its arguments to one of these calls.
 *
 * Buses        0 .. SIM_I2C_BUSES - 1, each with a transmit FIFO, the bytes of the phase under way, a command kept for
 *              a read and the received bytes. Time does not move inside the part: a phase ends the moment it has
 *              its bytes.
 * Transmit     SimI2c_TxPut puts bytes into the transmit FIFO of a bus, at most `depth` of them waiting (the depth of
 *              the MCU's FIFO), and returns how many it took. While a write phase waits for bytes, they go to that
 *              phase instead, at most `depth` per call.
 * Phases       SimI2c_Start begins one phase of a transfer: an address, a direction, a length, and whether a START (or
 *              a repeated START) and a STOP go with it.
 *              - A write phase with START takes `length` bytes, first those of the transmit FIFO; while it has fewer
 *                it is busy and takes the bytes SimI2c_TxPut puts. With all of them: the bytes [command, data ...]
 *                go to GaugeSmbus_Write, except a single byte without STOP, which is a command kept for the read phase
 *                that follows; a write phase of no byte is an address only.
 *              - A read phase with START reads `length` bytes through GaugeSmbus_Read with the command kept at the same
 *                address (a repeated START after it); they wait on the receive side behind those not taken yet.
 *              - A phase without START of no length is a STOP alone when it has STOP: a kept command and a write phase
 *                that waits for bytes are dropped and the bus is released; without STOP it does nothing.
 *              - A phase at an address the gauge does not have, a read phase without a kept command, a write or a
 *                read the gauge refuses, a read of more than SIM_I2C_TRANSFER_BYTES and a phase without START of a
 *                length are not acknowledged: the status says so until the next phase begins. The gauge decides a
 *                read when its read phase comes (on an MCU it may refuse the command byte already).
 *              A START drops a write phase that waits for bytes. A phase with STOP releases the bus, one without it
 *              holds the bus, also when it was not acknowledged.
 * Receive      SimI2c_RxLevel gives the received bytes not taken yet, SimI2c_RxGet takes the next one (0 when none
 *              waits). A FIFO of an MCU shows at most its depth of them: a stand-in clamps the level.
 * Status       SIM_I2C_BUSY (a write phase waits for bytes), SIM_I2C_HELD (a START without a STOP since: the bus is
 *              held), SIM_I2C_NACK_ADDRESS and SIM_I2C_NACK_DATA (the last phase was not acknowledged at its address,
 *              or at a byte or by the gauge). The controller is idle when it is neither busy nor holds the bus.
 * Reset        SimI2c_TxFlush and SimI2c_RxFlush empty one side; SimI2c_McuReset brings every bus back to its reset
 *              state (no byte, no phase, no kept command, the bus released, no status); SimI2c_PowerOn switches the
 *              whole board on, as an MCU reset.
 *
 * Every function is deterministic and uses no clock, file, console or thread of the PC.
 */

#ifndef SIM_I2C_H
#define SIM_I2C_H

#include <stdint.h>

#define SIM_I2C_BUSES               4U
#define SIM_I2C_FIFO_BYTES_MAX      32U     /* the deepest transmit FIFO a stand-in may give */
#define SIM_I2C_TRANSFER_BYTES      64U     /* the longest phase, and the received bytes that can wait */

/* the bits of SimI2c_Status */
#define SIM_I2C_BUSY                1U
#define SIM_I2C_HELD                2U
#define SIM_I2C_NACK_ADDRESS        4U
#define SIM_I2C_NACK_DATA           8U

/* the whole board is switched on: as an MCU reset */
void SimI2c_PowerOn(void);
/* a reset of the MCU: every bus back to its reset state */
void SimI2c_McuReset(void);

/* the bytes taken (0 for a bus that does not exist, no data or a depth of 0) */
uint32_t SimI2c_TxPut(uint32_t bus, const uint8_t *data, uint32_t size, uint32_t depth);
/* 0 when the phase began (what came of it is in the status), -1 for a bus that does not exist */
int SimI2c_Start(uint32_t bus, uint32_t address_7bit, int read, uint32_t length, int start, int stop);
uint32_t SimI2c_RxLevel(uint32_t bus);
uint8_t SimI2c_RxGet(uint32_t bus);
uint32_t SimI2c_Status(uint32_t bus);
void SimI2c_TxFlush(uint32_t bus);
void SimI2c_RxFlush(uint32_t bus);

#endif /* SIM_I2C_H */
