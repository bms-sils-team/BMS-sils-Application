/*
 * Platform part "sim_serial": the serial ports (UART, USART, SCI) of the MCU of a host adapter, as far as firmware
 * sends on them (docs/ai_adapter.md, "Platform parts").
 *
 * A stand-in of a vendor function that sends bytes gives them to SimSerial_Write with a key of its port (any 32-bit
 * value that tells the ports apart: the number of a USART instance, the transmit pin of a port). The part keeps, per
 * key, how often and how many bytes the firmware sent, when it last sent, and the last SIM_SERIAL_KEEP bytes, oldest
 * first. Nothing is received: a port of the simulation has nobody at its other end, and the stand-ins of the reading
 * functions say so without this part. It is platform code: not part of the firmware under test, not drafted, and it
 * holds no protection logic and reads no byte's meaning.
 *
 * At most SIM_SERIAL_CHANNELS keys; a write to another one is counted in SimSerial_LogLost. The time is the one the
 * board side sets (SimSerial_SetTimeMs). An MCU reset keeps the log: there is nothing else to reset.
 *
 * Every function is deterministic and uses no clock, file, console or thread of the PC.
 */

#ifndef SIM_SERIAL_H
#define SIM_SERIAL_H

#include <stdint.h>

#define SIM_SERIAL_CHANNELS     8U
#define SIM_SERIAL_KEEP         32U

/* the whole board is switched on: the log cleared and the time at 0 */
void SimSerial_PowerOn(void);
void SimSerial_SetTimeMs(uint32_t now_ms);
/* the firmware sends length bytes on the port of key; returns length (every byte goes out) */
uint32_t SimSerial_Write(uint32_t key, const uint8_t *data, uint32_t length);

/* the log, one channel per key in the order the keys first came */
void SimSerial_LogClear(void);
uint32_t SimSerial_LogChannels(void);
uint32_t SimSerial_LogKey(uint32_t channel);
uint32_t SimSerial_LogWrites(uint32_t channel);
uint32_t SimSerial_LogBytes(uint32_t channel);
uint32_t SimSerial_LogLastMs(uint32_t channel);
/* how many of the last bytes are kept (at most SIM_SERIAL_KEEP), and the one at index, oldest first */
uint32_t SimSerial_LogKept(uint32_t channel);
uint32_t SimSerial_LogByte(uint32_t channel, uint32_t index);
uint32_t SimSerial_LogLost(void);

#endif /* SIM_SERIAL_H */
