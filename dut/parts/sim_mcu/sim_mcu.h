/*
 * Platform part "sim_mcu": the MCU side of a host adapter (docs/ai_adapter.md, "Platform parts").
 *
 * A simulated microcontroller as the stand-ins of a vendor library need it: a table of pins, the time of the MCU,
 * periodic timers that call the firmware back, the edges of pins, and a halt for firmware that stops in an endless
 * loop of its own. It is platform code: not part of the firmware under test, not drafted, and it holds no
 * protection logic. A stand-in of a vendor function translates its arguments to one of these calls.
 *
 * Pins   Ports 0 .. SIM_MCU_PORTS - 1, pins 0 .. SIM_MCU_PINS - 1. A pin is an input or an output. An output has a
 *        latch the firmware writes (SimMcu_PinWrite); an input has the level the board drives (SimMcu_PinDrive).
 *        SimMcu_PinLevel gives the latch of an output and the driven level of an input. After an MCU reset every
 *        pin is an input, its latch and its driven level are 0, and no pin reports an edge; the adapter drives the
 *        inputs of the board again in its step. A pin that no stand-in configured becomes an output when the
 *        firmware writes it (firmware whose pin set-up is not among the stand-ins still drives its outputs);
 *        SimMcu_PinConfigure decides for good. SimMcu_PinEdges sets the edges of a pin and keeps its direction.
 * Time   Microseconds since the last MCU reset. SimMcu_Advance moves the time on and calls, in the order of their
 *        times, the periodic timers whose period ended (a timer at the same time as another: the one started
 *        first). SimMcu_TickMs is the time in whole milliseconds.
 * Edges  A pin configured for an edge (SimMcu_PinConfigure) records it when its level changes that way, by a write
 *        of its latch or a drive of its level. SimMcu_DeliverPinEvents hands the recorded edges, in the order they
 *        happened, to the handler of the adapter (SimMcu_SetPinEventHandler), which calls the callback of the
 *        firmware. At most SIM_MCU_EVENT_CAPACITY edges wait; a later one is counted in SimMcu_EventsLost.
 * Halt   Firmware code that the adapter runs through SimMcu_Run, a timer callback and a pin event handler run with
 *        an escape: when such code calls SimMcu_Halt (an adapter puts it in place of an endless loop of the
 *        firmware, for example in Error_Handler), the MCU is halted and the call returns to the platform. A halted
 *        MCU runs no firmware code until its next reset. The escapes nest: a halt inside an inner run ends the
 *        outer run too.
 *
 * Every function is deterministic and uses no clock, file, console or thread of the PC.
 */

#ifndef SIM_MCU_H
#define SIM_MCU_H

#include <stdint.h>

#define SIM_MCU_PORTS           16U
#define SIM_MCU_PINS            32U
#define SIM_MCU_TIMERS          8U
#define SIM_MCU_EVENT_CAPACITY  64U

#define SIM_MCU_EDGE_RISING     1U
#define SIM_MCU_EDGE_FALLING    2U
#define SIM_MCU_EDGE_BOTH       3U

typedef void (*SimMcuCode)(void);
typedef void (*SimMcuTimerCallback)(void *argument, uint32_t event);
typedef void (*SimMcuPinHandler)(uint32_t port, uint32_t pin, uint32_t edge, void *argument);

/* the whole board is switched on: as an MCU reset, and no edge is lost yet */
void SimMcu_PowerOn(void);
/* a reset of the MCU: pins, time, timers and waiting edges back to their reset state; the MCU is not halted */
void SimMcu_McuReset(void);

void SimMcu_PinConfigure(uint32_t port, uint32_t pin, int output, uint32_t edges);
void SimMcu_PinEdges(uint32_t port, uint32_t pin, uint32_t edges);
void SimMcu_PinWrite(uint32_t port, uint32_t pin, int level);
void SimMcu_PinDrive(uint32_t port, uint32_t pin, int level);
int SimMcu_PinLevel(uint32_t port, uint32_t pin);
int SimMcu_PinIsOutput(uint32_t port, uint32_t pin);

void SimMcu_SetPinEventHandler(SimMcuPinHandler handler, void *argument);
uint32_t SimMcu_DeliverPinEvents(void);
uint32_t SimMcu_EventsWaiting(void);
uint32_t SimMcu_EventsLost(void);

uint32_t SimMcu_TickMs(void);
uint64_t SimMcu_TimeUs(void);
void SimMcu_Advance(uint32_t milliseconds);
/* returns the timer's number, or -1 for a period of 0, no callback, or no free timer */
int SimMcu_TimerStart(uint32_t period_us, SimMcuTimerCallback callback, void *argument, uint32_t event);
void SimMcu_TimerStop(int timer);

/* runs firmware code with the escape; returns 1 when the MCU is halted afterwards (or was before), else 0 */
int SimMcu_Run(SimMcuCode code);
void SimMcu_Halt(void);
int SimMcu_Halted(void);

#endif /* SIM_MCU_H */
