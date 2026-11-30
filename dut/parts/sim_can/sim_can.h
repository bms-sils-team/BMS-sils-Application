/*
 * Platform part "sim_can": the CAN controllers of the MCU of a host adapter (docs/ai_adapter.md, "Platform parts").
 *
 * The CAN side of a simulated microcontroller as the stand-ins of a vendor library need it: controllers with transmit
 * buffers, two receive FIFOs and acceptance filters, the bus that takes the frames the firmware sends, the frames the
 * board sends to the firmware, the events of the controllers and a log of the frames. It is platform code: not part of
 * the firmware under test, not drafted, and it holds no protection logic and reads no frame's content. A stand-in of a
 * vendor function translates its arguments to one of these calls; the board side of the adapter moves the bus.
 *
 * Controllers  0 .. SIM_CAN_CONTROLLERS - 1. SimCan_Configure gives a controller its number of transmit buffers and the
 *              depths of its receive FIFOs 0 and 1, and clears its filters and notifications; SimCan_Start lets it take
 *              part in the bus and keeps the handle the stand-ins give (an opaque pointer handed back with each event).
 * Transmit     SimCan_Send puts a frame into the next transmit buffer (the buffers work as a FIFO) and returns that
 *              buffer's index, or -1 when every buffer waits or the controller is not started. SimCan_SendAt puts it
 *              into the buffer the stand-in chooses (the dedicated buffers of an M_CAN), or -1 while that buffer
 *              waits; SimCan_TxPending gives the mask of the waiting buffers. A controller takes frames one way at a
 *              time (SimCan_Send refuses while a chosen buffer waits, SimCan_SendAt while a frame of the FIFO waits).
 *              A frame waits until the bus moves on: SimCan_BusTick with an acknowledging bus sends every waiting
 *              frame (those of the FIFO in the order they were put, those of chosen buffers in the order of
 *              arbitration: the lower identifier first), logs each, frees its buffer and, for the buffers whose
 *              transmit notification is on, records one transmit-done event with their mask; without an
 *              acknowledge no frame is sent and the last error is ACK.
 * Receive      SimCan_Deliver (the board side) takes a frame through the filters of the controller: the standard or the
 *              extended filters in the order of their index, the first one that matches decides (a FIFO or reject),
 *              and a frame no filter matches follows the global rule of its kind. A frame for a full FIFO is dropped.
 *              A delivered frame records a new-message event of its FIFO when that notification is on; several frames
 *              before a delivery of the events make one event, as one interrupt of a controller does.
 * Events       SimCan_DeliverEvents hands the recorded events, controller by controller (receive FIFO 0, receive FIFO
 *              1, transmit done), to the handler of the adapter, which calls the callback of the firmware. An event the
 *              handler causes waits for the next delivery. The adapter runs the delivery as firmware code (SimMcu_Run of
 *              the part "sim_mcu"), so that a halt in a callback returns to the platform.
 * Steps        (2026-12-01) For a library that writes a frame and asks for its transmission apart, and reads a
 *              received frame and takes it out apart (the message RAM of an M_CAN: TI DriverLib). SimCan_Stage
 *              writes a frame into a transmit buffer without asking for it (refused while that buffer waits);
 *              SimCan_Commit asks for the transmission of the frame in a buffer, which must be the put index of
 *              the transmit FIFO (SimCan_TxPutIndex): the frames go out in the order they were asked for, as those
 *              of SimCan_Send; SimCan_TxGetIndex is the buffer of the oldest waiting frame. SimCan_Peek gives the
 *              oldest frame of a receive FIFO without taking it out, SimCan_RxGetIndex and SimCan_RxPutIndex
 *              the slots of the oldest frame and of the next one, and SimCan_Ack takes out the frames from the
 *              oldest up to the one in a slot (the acknowledge of an M_CAN).
 * Flags        (2026-12-01) What happened on a controller since it was set up or its flags were cleared, whatever
 *              its notifications: SIM_CAN_FLAG_RX_FIFO0 and SIM_CAN_FLAG_RX_FIFO1 (a frame went into that FIFO)
 *              and SIM_CAN_FLAG_TX_DONE (a frame of the controller went out; SimCan_FlagsTxBuffers gives their
 *              buffers). SimCan_FlagsClear clears the flags of a mask, SIM_CAN_FLAG_TX_DONE with its buffers.
 * Status       The last error code of a controller: NONE after a frame went out, ACK after a bus tick without an
 *              acknowledge, NO_CHANGE once it has been read (SimCan_ReadLastError), as the protocol status of an FDCAN
 *              controller. Error counters and the bus-off state are not modelled: SimCan_BusOff is always 0.
 * Log          Per controller, direction (sent by the firmware, or delivered by the board) and identifier: the frames,
 *              the times of the first and the last one, the shortest and the longest gap, the bytes of the last one,
 *              and for the board's frames those the filters rejected and those dropped (FIFO full, controller not
 *              started). At most SIM_CAN_LOG_ENTRIES identifiers; a frame of another one is counted in
 *              SimCan_LogEntriesLost. Per controller, the bus ticks at which its frames waited without an acknowledge
 *              (SimCan_LogUnacked). The time is the one the board side sets (SimCan_SetTimeMs). The log changes
 *              nothing on the bus, and an MCU reset keeps it.
 *
 * Every function is deterministic and uses no clock, file, console or thread of the PC.
 */

#ifndef SIM_CAN_H
#define SIM_CAN_H

#include <stdint.h>

#define SIM_CAN_CONTROLLERS         4U
#define SIM_CAN_TX_BUFFERS_MAX      32U
#define SIM_CAN_FIFO_DEPTH_MAX      64U
#define SIM_CAN_FILTERS             32U      /* per kind of identifier (standard, extended) */
#define SIM_CAN_DATA_BYTES          8U
#define SIM_CAN_LOG_ENTRIES         64U

/* where a frame goes: a filter's or the global rule's decision */
#define SIM_CAN_TO_FIFO0            0U
#define SIM_CAN_TO_FIFO1            1U
#define SIM_CAN_REJECT              2U
#define SIM_CAN_FILTER_OFF          3U      /* a filter that takes part in nothing */

/* how a filter compares an identifier */
#define SIM_CAN_FILTER_RANGE        0U      /* id1 <= id <= id2 */
#define SIM_CAN_FILTER_DUAL         1U      /* id == id1 or id == id2 */
#define SIM_CAN_FILTER_MASK         2U      /* (id & id2) == (id1 & id2) */

/* the filter of a received frame when the global rule took it */
#define SIM_CAN_NO_FILTER           0xFFFFFFFFUL

/* notifications and events */
#define SIM_CAN_NOTIFY_RX_FIFO0     1U
#define SIM_CAN_NOTIFY_RX_FIFO1     2U
#define SIM_CAN_NOTIFY_TX_DONE      4U
#define SIM_CAN_EVENT_RX_FIFO0      0U
#define SIM_CAN_EVENT_RX_FIFO1      1U
#define SIM_CAN_EVENT_TX_DONE       2U

/* what happened on a controller (SimCan_Flags, 2026-12-01) */
#define SIM_CAN_FLAG_RX_FIFO0       1U
#define SIM_CAN_FLAG_RX_FIFO1       2U
#define SIM_CAN_FLAG_TX_DONE        4U

/* last error codes */
#define SIM_CAN_ERROR_NONE          0U
#define SIM_CAN_ERROR_ACK           1U
#define SIM_CAN_ERROR_NO_CHANGE     2U

/* what SimCan_Deliver did with a frame */
#define SIM_CAN_DELIVERED           0
#define SIM_CAN_REJECTED            1
#define SIM_CAN_DROPPED             2

/* the directions of the log */
#define SIM_CAN_LOG_SENT            0U      /* sent by the firmware and acknowledged on the bus */
#define SIM_CAN_LOG_BOARD           1U      /* sent to the firmware by the board */

typedef struct {
    uint32_t id;                            /* 11-bit standard or 29-bit extended identifier */
    int extended;
    int remote;
    uint32_t dlc;                           /* 0 .. 8 bytes */
    uint8_t data[SIM_CAN_DATA_BYTES];
    uint32_t filter;                        /* of a received frame: the filter that took it, or SIM_CAN_NO_FILTER */
} SimCanFrame;

/* event: SIM_CAN_EVENT_*; flags: the mask of the transmit buffers of a transmit-done event, else 0 */
typedef void (*SimCanHandler)(uint32_t controller, uint32_t event, uint32_t flags, void *handle, void *argument);

/* the whole board is switched on: as an MCU reset, the log cleared and the time at 0 */
void SimCan_PowerOn(void);
/* a reset of the MCU: every controller back to its reset state (not configured, not started, no frame, no event);
   the log, the time and the handler stay */
void SimCan_McuReset(void);
void SimCan_SetTimeMs(uint32_t now_ms);

/* set-up, from the stand-ins; each returns 0, or -1 for a controller, a number or a filter that does not exist */
int SimCan_Configure(uint32_t controller, uint32_t tx_buffers, uint32_t fifo0_depth, uint32_t fifo1_depth);
int SimCan_SetGlobalFilter(uint32_t controller, uint32_t standard_to, uint32_t extended_to, int reject_remote_standard,
                           int reject_remote_extended);
int SimCan_SetFilter(uint32_t controller, int extended, uint32_t index, uint32_t type, uint32_t id1, uint32_t id2,
                     uint32_t to);
int SimCan_NotifyOn(uint32_t controller, uint32_t notify, uint32_t tx_buffer_mask);
/* switching the transmit notification off also clears the mask of its buffers */
int SimCan_NotifyOff(uint32_t controller, uint32_t notify);
/* -1 for a controller that is not configured */
int SimCan_Start(uint32_t controller, void *handle);
/* the waiting frames are dropped; the receive FIFOs keep their frames */
int SimCan_Stop(uint32_t controller);
int SimCan_Started(uint32_t controller);

/* the firmware's side, from the stand-ins */
int SimCan_Send(uint32_t controller, const SimCanFrame *frame);
/* the buffer given, or -1 (2026-12-01) */
int SimCan_SendAt(uint32_t controller, uint32_t buffer, const SimCanFrame *frame);
uint32_t SimCan_TxFree(uint32_t controller);
uint32_t SimCan_TxWaiting(uint32_t controller);
/* the mask of the buffers whose frame waits for the bus */
uint32_t SimCan_TxPending(uint32_t controller);
uint32_t SimCan_RxLevel(uint32_t controller, uint32_t fifo);
/* 1 with the oldest frame of the FIFO in *frame (taken out), 0 for an empty FIFO */
int SimCan_Receive(uint32_t controller, uint32_t fifo, SimCanFrame *frame);
uint32_t SimCan_LastError(uint32_t controller);
/* the last error code, which reads as NO_CHANGE afterwards */
uint32_t SimCan_ReadLastError(uint32_t controller);
int SimCan_BusOff(uint32_t controller);
/* the steps of an M_CAN (2026-12-01, "Steps" and "Flags" above) */
uint32_t SimCan_TxPutIndex(uint32_t controller);
uint32_t SimCan_TxGetIndex(uint32_t controller);
/* 0, or -1 for a buffer that waits or does not exist */
int SimCan_Stage(uint32_t controller, uint32_t buffer, const SimCanFrame *frame);
/* the buffer, or -1 when it is not the put index of the transmit FIFO, every buffer waits, a chosen buffer waits or
   the controller is not started */
int SimCan_Commit(uint32_t controller, uint32_t buffer);
uint32_t SimCan_RxGetIndex(uint32_t controller, uint32_t fifo);
uint32_t SimCan_RxPutIndex(uint32_t controller, uint32_t fifo);
/* 1 with the oldest frame of the FIFO in *frame (not taken out), 0 for an empty FIFO */
int SimCan_Peek(uint32_t controller, uint32_t fifo, SimCanFrame *frame);
/* the frames taken out, 0 when the slot holds no frame */
uint32_t SimCan_Ack(uint32_t controller, uint32_t fifo, uint32_t slot);
uint32_t SimCan_Flags(uint32_t controller);
uint32_t SimCan_FlagsTxBuffers(uint32_t controller);
void SimCan_FlagsClear(uint32_t controller, uint32_t mask);

/* the board's side, from the adapter */
void SimCan_BusTick(uint32_t controller, int acknowledged);
int SimCan_Deliver(uint32_t controller, const SimCanFrame *frame);
void SimCan_SetEventHandler(SimCanHandler handler, void *argument);
uint32_t SimCan_DeliverEvents(void);
uint32_t SimCan_EventsWaiting(void);

/* the log */
void SimCan_LogClear(void);
uint32_t SimCan_LogEntries(void);
uint32_t SimCan_LogController(uint32_t entry);
uint32_t SimCan_LogDirection(uint32_t entry);
uint32_t SimCan_LogId(uint32_t entry);
int SimCan_LogExtended(uint32_t entry);
uint32_t SimCan_LogFrames(uint32_t entry);
uint32_t SimCan_LogRejected(uint32_t entry);
uint32_t SimCan_LogDropped(uint32_t entry);
uint32_t SimCan_LogFirstMs(uint32_t entry);
uint32_t SimCan_LogLastMs(uint32_t entry);
uint32_t SimCan_LogMinGapMs(uint32_t entry);
uint32_t SimCan_LogMaxGapMs(uint32_t entry);
uint32_t SimCan_LogDlc(uint32_t entry);
uint32_t SimCan_LogByte(uint32_t entry, uint32_t index);
uint32_t SimCan_LogEntriesLost(void);
/* the bus ticks at which frames of a controller waited and no node acknowledged them, since the log was cleared */
uint32_t SimCan_LogUnacked(uint32_t controller);

#endif /* SIM_CAN_H */
