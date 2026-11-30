/*
 * Platform part "sim_can" (sim_can.h describes it). Platform code, not drafted; no protection logic.
 */

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "sim_can.h"

typedef struct {
    uint32_t type;
    uint32_t id1;
    uint32_t id2;
    uint32_t to;
} SimCanFilter;

typedef struct {
    SimCanFrame frames[SIM_CAN_FIFO_DEPTH_MAX];
    uint32_t depth;
    uint32_t first;                         /* the slot of the oldest frame */
    uint32_t count;
} SimCanFifo;

typedef struct {
    int configured;
    int started;
    void *handle;
    uint32_t tx_buffers;
    SimCanFrame tx[SIM_CAN_TX_BUFFERS_MAX];
    uint32_t tx_first;                      /* the buffer of the oldest waiting frame */
    uint32_t tx_count;                      /* the waiting frames */
    uint32_t tx_chosen;                     /* the buffers whose frame, put by SimCan_SendAt, waits */
    SimCanFifo fifo[2];
    SimCanFilter filters[2][SIM_CAN_FILTERS];   /* [0] standard, [1] extended identifiers */
    uint32_t global_to[2];
    int reject_remote[2];
    uint32_t notify;
    uint32_t tx_notify_mask;
    uint32_t last_error;
    uint32_t event_rx[2];
    uint32_t event_tx_mask;
    uint32_t flags;                         /* SIM_CAN_FLAG_* since the last clear (2026-12-01) */
    uint32_t flags_tx;                      /* the buffers of SIM_CAN_FLAG_TX_DONE */
} SimCanController;

typedef struct {
    uint32_t controller;
    uint32_t direction;
    uint32_t id;
    int extended;
    uint32_t frames;
    uint32_t rejected;
    uint32_t dropped;
    uint32_t first_ms;
    uint32_t last_ms;
    int has_gap;
    uint32_t min_gap_ms;
    uint32_t max_gap_ms;
    uint32_t dlc;
    uint8_t data[SIM_CAN_DATA_BYTES];
} SimCanLogEntry;

static SimCanController s_ctl[SIM_CAN_CONTROLLERS];
static SimCanLogEntry s_log[SIM_CAN_LOG_ENTRIES];
static uint32_t s_log_count;
static uint32_t s_log_lost;
static uint32_t s_unacked[SIM_CAN_CONTROLLERS];
static uint32_t s_now_ms;
static SimCanHandler s_handler;
static void *s_handler_argument;

/* ------------------------------------------------------------------ reset */

static void reset_controller(SimCanController *c)
{
    uint32_t kind;
    uint32_t i;

    memset(c, 0, sizeof(*c));
    c->handle = NULL;
    for (kind = 0U; kind < 2U; ++kind) {
        for (i = 0U; i < SIM_CAN_FILTERS; ++i) {
            c->filters[kind][i].to = SIM_CAN_FILTER_OFF;
        }
        c->global_to[kind] = SIM_CAN_TO_FIFO0;
    }
    c->last_error = SIM_CAN_ERROR_NONE;
}

void SimCan_McuReset(void)
{
    uint32_t i;

    for (i = 0U; i < SIM_CAN_CONTROLLERS; ++i) {
        reset_controller(&s_ctl[i]);
    }
}

void SimCan_LogClear(void)
{
    memset(s_log, 0, sizeof(s_log));
    memset(s_unacked, 0, sizeof(s_unacked));
    s_log_count = 0U;
    s_log_lost = 0U;
}

void SimCan_PowerOn(void)
{
    SimCan_McuReset();
    SimCan_LogClear();
    s_now_ms = 0U;
}

void SimCan_SetTimeMs(uint32_t now_ms)
{
    s_now_ms = now_ms;
}

/* ------------------------------------------------------------------ log */

static SimCanLogEntry *log_entry(uint32_t controller, uint32_t direction, const SimCanFrame *frame)
{
    uint32_t i;
    int extended = (frame->extended != 0) ? 1 : 0;
    SimCanLogEntry *e;

    for (i = 0U; i < s_log_count; ++i) {
        e = &s_log[i];
        if ((e->controller == controller) && (e->direction == direction) && (e->id == frame->id) &&
            (e->extended == extended)) {
            return e;
        }
    }
    if (s_log_count >= SIM_CAN_LOG_ENTRIES) {
        ++s_log_lost;
        return NULL;
    }
    e = &s_log[s_log_count];
    ++s_log_count;
    memset(e, 0, sizeof(*e));
    e->controller = controller;
    e->direction = direction;
    e->id = frame->id;
    e->extended = extended;
    return e;
}

static void log_frame(uint32_t controller, uint32_t direction, const SimCanFrame *frame)
{
    SimCanLogEntry *e = log_entry(controller, direction, frame);
    uint32_t gap;
    uint32_t i;

    if (e == NULL) {
        return;
    }
    if (e->frames == 0U) {
        e->first_ms = s_now_ms;
    } else {
        gap = s_now_ms - e->last_ms;
        if ((e->has_gap == 0) || (gap < e->min_gap_ms)) {
            e->min_gap_ms = gap;
        }
        if ((e->has_gap == 0) || (gap > e->max_gap_ms)) {
            e->max_gap_ms = gap;
        }
        e->has_gap = 1;
    }
    e->last_ms = s_now_ms;
    ++e->frames;
    e->dlc = (frame->dlc <= SIM_CAN_DATA_BYTES) ? frame->dlc : SIM_CAN_DATA_BYTES;
    for (i = 0U; i < SIM_CAN_DATA_BYTES; ++i) {
        e->data[i] = (uint8_t)((i < e->dlc) ? frame->data[i] : 0U);
    }
}

static void log_refusal(uint32_t controller, const SimCanFrame *frame, int what)
{
    SimCanLogEntry *e = log_entry(controller, SIM_CAN_LOG_BOARD, frame);

    if (e == NULL) {
        return;
    }
    if (what == SIM_CAN_REJECTED) {
        ++e->rejected;
    } else {
        ++e->dropped;
    }
}

static const SimCanLogEntry *entry_at(uint32_t entry)
{
    return (entry < s_log_count) ? &s_log[entry] : NULL;
}

uint32_t SimCan_LogEntries(void)
{
    return s_log_count;
}

uint32_t SimCan_LogController(uint32_t entry)
{
    const SimCanLogEntry *e = entry_at(entry);
    return (e != NULL) ? e->controller : 0U;
}

uint32_t SimCan_LogDirection(uint32_t entry)
{
    const SimCanLogEntry *e = entry_at(entry);
    return (e != NULL) ? e->direction : 0U;
}

uint32_t SimCan_LogId(uint32_t entry)
{
    const SimCanLogEntry *e = entry_at(entry);
    return (e != NULL) ? e->id : 0U;
}

int SimCan_LogExtended(uint32_t entry)
{
    const SimCanLogEntry *e = entry_at(entry);
    return (e != NULL) ? e->extended : 0;
}

uint32_t SimCan_LogFrames(uint32_t entry)
{
    const SimCanLogEntry *e = entry_at(entry);
    return (e != NULL) ? e->frames : 0U;
}

uint32_t SimCan_LogRejected(uint32_t entry)
{
    const SimCanLogEntry *e = entry_at(entry);
    return (e != NULL) ? e->rejected : 0U;
}

uint32_t SimCan_LogDropped(uint32_t entry)
{
    const SimCanLogEntry *e = entry_at(entry);
    return (e != NULL) ? e->dropped : 0U;
}

uint32_t SimCan_LogFirstMs(uint32_t entry)
{
    const SimCanLogEntry *e = entry_at(entry);
    return (e != NULL) ? e->first_ms : 0U;
}

uint32_t SimCan_LogLastMs(uint32_t entry)
{
    const SimCanLogEntry *e = entry_at(entry);
    return (e != NULL) ? e->last_ms : 0U;
}

uint32_t SimCan_LogMinGapMs(uint32_t entry)
{
    const SimCanLogEntry *e = entry_at(entry);
    return (e != NULL) ? e->min_gap_ms : 0U;
}

uint32_t SimCan_LogMaxGapMs(uint32_t entry)
{
    const SimCanLogEntry *e = entry_at(entry);
    return (e != NULL) ? e->max_gap_ms : 0U;
}

uint32_t SimCan_LogDlc(uint32_t entry)
{
    const SimCanLogEntry *e = entry_at(entry);
    return (e != NULL) ? e->dlc : 0U;
}

uint32_t SimCan_LogByte(uint32_t entry, uint32_t index)
{
    const SimCanLogEntry *e = entry_at(entry);
    return ((e != NULL) && (index < SIM_CAN_DATA_BYTES)) ? (uint32_t)e->data[index] : 0U;
}

uint32_t SimCan_LogEntriesLost(void)
{
    return s_log_lost;
}

uint32_t SimCan_LogUnacked(uint32_t controller)
{
    return (controller < SIM_CAN_CONTROLLERS) ? s_unacked[controller] : 0U;
}

/* ------------------------------------------------------------------ set-up */

static SimCanController *controller_of(uint32_t controller)
{
    if ((controller >= SIM_CAN_CONTROLLERS) || (s_ctl[controller].configured == 0)) {
        return NULL;
    }
    return &s_ctl[controller];
}

int SimCan_Configure(uint32_t controller, uint32_t tx_buffers, uint32_t fifo0_depth, uint32_t fifo1_depth)
{
    SimCanController *c;

    if ((controller >= SIM_CAN_CONTROLLERS) || (tx_buffers == 0U) || (tx_buffers > SIM_CAN_TX_BUFFERS_MAX) ||
        (fifo0_depth > SIM_CAN_FIFO_DEPTH_MAX) || (fifo1_depth > SIM_CAN_FIFO_DEPTH_MAX)) {
        return -1;
    }
    c = &s_ctl[controller];
    reset_controller(c);
    c->configured = 1;
    c->tx_buffers = tx_buffers;
    c->fifo[0].depth = fifo0_depth;
    c->fifo[1].depth = fifo1_depth;
    return 0;
}

int SimCan_SetGlobalFilter(uint32_t controller, uint32_t standard_to, uint32_t extended_to, int reject_remote_standard,
                           int reject_remote_extended)
{
    SimCanController *c = controller_of(controller);

    if ((c == NULL) || (standard_to > SIM_CAN_REJECT) || (extended_to > SIM_CAN_REJECT)) {
        return -1;
    }
    c->global_to[0] = standard_to;
    c->global_to[1] = extended_to;
    c->reject_remote[0] = (reject_remote_standard != 0) ? 1 : 0;
    c->reject_remote[1] = (reject_remote_extended != 0) ? 1 : 0;
    return 0;
}

int SimCan_SetFilter(uint32_t controller, int extended, uint32_t index, uint32_t type, uint32_t id1, uint32_t id2,
                     uint32_t to)
{
    SimCanController *c = controller_of(controller);
    SimCanFilter *f;

    if ((c == NULL) || (index >= SIM_CAN_FILTERS) || (type > SIM_CAN_FILTER_MASK) || (to > SIM_CAN_FILTER_OFF)) {
        return -1;
    }
    f = &c->filters[(extended != 0) ? 1 : 0][index];
    f->type = type;
    f->id1 = id1;
    f->id2 = id2;
    f->to = to;
    return 0;
}

int SimCan_NotifyOn(uint32_t controller, uint32_t notify, uint32_t tx_buffer_mask)
{
    SimCanController *c = controller_of(controller);
    uint32_t bits = notify & (SIM_CAN_NOTIFY_RX_FIFO0 | SIM_CAN_NOTIFY_RX_FIFO1 | SIM_CAN_NOTIFY_TX_DONE);

    if (c == NULL) {
        return -1;
    }
    c->notify |= bits;
    if ((bits & SIM_CAN_NOTIFY_TX_DONE) != 0U) {
        c->tx_notify_mask |= tx_buffer_mask;
    }
    return 0;
}

int SimCan_NotifyOff(uint32_t controller, uint32_t notify)
{
    SimCanController *c = controller_of(controller);
    uint32_t bits = notify & (SIM_CAN_NOTIFY_RX_FIFO0 | SIM_CAN_NOTIFY_RX_FIFO1 | SIM_CAN_NOTIFY_TX_DONE);

    if (c == NULL) {
        return -1;
    }
    c->notify &= ~bits;
    if ((bits & SIM_CAN_NOTIFY_TX_DONE) != 0U) {
        c->tx_notify_mask = 0U;
    }
    return 0;
}

int SimCan_Start(uint32_t controller, void *handle)
{
    SimCanController *c = controller_of(controller);

    if ((c == NULL) || (c->started != 0)) {
        return -1;
    }
    c->started = 1;
    c->handle = handle;
    return 0;
}

int SimCan_Stop(uint32_t controller)
{
    SimCanController *c = controller_of(controller);

    if ((c == NULL) || (c->started == 0)) {
        return -1;
    }
    c->started = 0;
    c->tx_first = 0U;
    c->tx_count = 0U;
    c->tx_chosen = 0U;
    c->event_tx_mask = 0U;
    return 0;
}

int SimCan_Started(uint32_t controller)
{
    return (controller < SIM_CAN_CONTROLLERS) ? s_ctl[controller].started : 0;
}

/* ------------------------------------------------------------------ the firmware's side */

int SimCan_Send(uint32_t controller, const SimCanFrame *frame)
{
    SimCanController *c = controller_of(controller);
    uint32_t index;

    if ((c == NULL) || (frame == NULL) || (c->started == 0) || (c->tx_count >= c->tx_buffers) ||
        (frame->dlc > SIM_CAN_DATA_BYTES) || (c->tx_chosen != 0U)) {
        return -1;
    }
    index = (c->tx_first + c->tx_count) % c->tx_buffers;
    c->tx[index] = *frame;
    c->tx[index].filter = SIM_CAN_NO_FILTER;
    ++c->tx_count;
    return (int)index;
}

static uint32_t count_bits(uint32_t mask)
{
    uint32_t n = 0U;

    while (mask != 0U) {
        mask &= (mask - 1U);
        ++n;
    }
    return n;
}

int SimCan_SendAt(uint32_t controller, uint32_t buffer, const SimCanFrame *frame)
{
    SimCanController *c = controller_of(controller);

    if ((c == NULL) || (frame == NULL) || (c->started == 0) || (buffer >= c->tx_buffers) ||
        (frame->dlc > SIM_CAN_DATA_BYTES) || (c->tx_count != 0U) || ((c->tx_chosen & (1UL << buffer)) != 0UL)) {
        return -1;
    }
    c->tx[buffer] = *frame;
    c->tx[buffer].filter = SIM_CAN_NO_FILTER;
    c->tx_chosen |= (1UL << buffer);
    return (int)buffer;
}

uint32_t SimCan_TxFree(uint32_t controller)
{
    SimCanController *c = controller_of(controller);

    return (c != NULL) ? (c->tx_buffers - c->tx_count - count_bits(c->tx_chosen)) : 0U;
}

uint32_t SimCan_TxWaiting(uint32_t controller)
{
    SimCanController *c = controller_of(controller);

    return (c != NULL) ? (c->tx_count + count_bits(c->tx_chosen)) : 0U;
}

uint32_t SimCan_TxPending(uint32_t controller)
{
    SimCanController *c = controller_of(controller);
    uint32_t mask;
    uint32_t k;

    if (c == NULL) {
        return 0U;
    }
    mask = c->tx_chosen;
    for (k = 0U; k < c->tx_count; ++k) {
        mask |= (1UL << ((c->tx_first + k) % c->tx_buffers));
    }
    return mask;
}

uint32_t SimCan_RxLevel(uint32_t controller, uint32_t fifo)
{
    SimCanController *c = controller_of(controller);

    return ((c != NULL) && (fifo < 2U)) ? c->fifo[fifo].count : 0U;
}

int SimCan_Receive(uint32_t controller, uint32_t fifo, SimCanFrame *frame)
{
    SimCanController *c = controller_of(controller);
    SimCanFifo *q;

    if ((c == NULL) || (fifo >= 2U) || (frame == NULL) || (c->fifo[fifo].count == 0U)) {
        return 0;
    }
    q = &c->fifo[fifo];
    *frame = q->frames[q->first];
    q->first = (q->first + 1U) % q->depth;
    --q->count;
    return 1;
}

/* ------------------------------------------------------------------ the steps of an M_CAN (2026-12-01) */

uint32_t SimCan_TxPutIndex(uint32_t controller)
{
    SimCanController *c = controller_of(controller);

    return (c != NULL) ? ((c->tx_first + c->tx_count) % c->tx_buffers) : 0U;
}

uint32_t SimCan_TxGetIndex(uint32_t controller)
{
    SimCanController *c = controller_of(controller);

    return (c != NULL) ? c->tx_first : 0U;
}

int SimCan_Stage(uint32_t controller, uint32_t buffer, const SimCanFrame *frame)
{
    SimCanController *c = controller_of(controller);

    if ((c == NULL) || (frame == NULL) || (buffer >= c->tx_buffers) || (frame->dlc > SIM_CAN_DATA_BYTES) ||
        ((SimCan_TxPending(controller) & (1UL << buffer)) != 0UL)) {
        return -1;
    }
    c->tx[buffer] = *frame;
    c->tx[buffer].filter = SIM_CAN_NO_FILTER;
    return 0;
}

int SimCan_Commit(uint32_t controller, uint32_t buffer)
{
    SimCanController *c = controller_of(controller);

    if ((c == NULL) || (c->started == 0) || (c->tx_chosen != 0U) || (c->tx_count >= c->tx_buffers) ||
        (buffer != ((c->tx_first + c->tx_count) % c->tx_buffers))) {
        return -1;
    }
    ++c->tx_count;
    return (int)buffer;
}

uint32_t SimCan_RxGetIndex(uint32_t controller, uint32_t fifo)
{
    SimCanController *c = controller_of(controller);

    return ((c != NULL) && (fifo < 2U)) ? c->fifo[fifo].first : 0U;
}

uint32_t SimCan_RxPutIndex(uint32_t controller, uint32_t fifo)
{
    SimCanController *c = controller_of(controller);

    if ((c == NULL) || (fifo >= 2U) || (c->fifo[fifo].depth == 0U)) {
        return 0U;
    }
    return (c->fifo[fifo].first + c->fifo[fifo].count) % c->fifo[fifo].depth;
}

int SimCan_Peek(uint32_t controller, uint32_t fifo, SimCanFrame *frame)
{
    SimCanController *c = controller_of(controller);

    if ((c == NULL) || (fifo >= 2U) || (frame == NULL) || (c->fifo[fifo].count == 0U)) {
        return 0;
    }
    *frame = c->fifo[fifo].frames[c->fifo[fifo].first];
    return 1;
}

uint32_t SimCan_Ack(uint32_t controller, uint32_t fifo, uint32_t slot)
{
    SimCanController *c = controller_of(controller);
    SimCanFifo *q;
    uint32_t n;

    if ((c == NULL) || (fifo >= 2U)) {
        return 0U;
    }
    q = &c->fifo[fifo];
    if ((q->count == 0U) || (slot >= q->depth)) {
        return 0U;
    }
    n = ((slot + q->depth - q->first) % q->depth) + 1U;
    if (n > q->count) {
        return 0U;
    }
    q->first = (q->first + n) % q->depth;
    q->count -= n;
    return n;
}

uint32_t SimCan_Flags(uint32_t controller)
{
    SimCanController *c = controller_of(controller);

    return (c != NULL) ? c->flags : 0U;
}

uint32_t SimCan_FlagsTxBuffers(uint32_t controller)
{
    SimCanController *c = controller_of(controller);

    return (c != NULL) ? c->flags_tx : 0U;
}

void SimCan_FlagsClear(uint32_t controller, uint32_t mask)
{
    SimCanController *c = controller_of(controller);

    if (c == NULL) {
        return;
    }
    c->flags &= ~mask;
    if ((mask & SIM_CAN_FLAG_TX_DONE) != 0U) {
        c->flags_tx = 0U;
    }
}

uint32_t SimCan_LastError(uint32_t controller)
{
    return (controller < SIM_CAN_CONTROLLERS) ? s_ctl[controller].last_error : SIM_CAN_ERROR_NONE;
}

uint32_t SimCan_ReadLastError(uint32_t controller)
{
    uint32_t code;

    if (controller >= SIM_CAN_CONTROLLERS) {
        return SIM_CAN_ERROR_NONE;
    }
    code = s_ctl[controller].last_error;
    s_ctl[controller].last_error = SIM_CAN_ERROR_NO_CHANGE;
    return code;
}

int SimCan_BusOff(uint32_t controller)
{
    (void)controller;
    return 0;
}

/* ------------------------------------------------------------------ the board's side */

/* the order of arbitration on the bus: the lower 11 bits of the base identifier first, then a standard frame before
   an extended one with the same base, then the lower extension, then a data frame before a remote one */
static int arbitrates_before(const SimCanFrame *a, const SimCanFrame *b)
{
    uint32_t base_a = (a->extended != 0) ? (a->id >> 18) : a->id;
    uint32_t base_b = (b->extended != 0) ? (b->id >> 18) : b->id;

    if (base_a != base_b) {
        return (base_a < base_b) ? 1 : 0;
    }
    if ((a->extended != 0) != (b->extended != 0)) {
        return (a->extended == 0) ? 1 : 0;
    }
    if ((a->extended != 0) && ((a->id & 0x3FFFFU) != (b->id & 0x3FFFFU))) {
        return ((a->id & 0x3FFFFU) < (b->id & 0x3FFFFU)) ? 1 : 0;
    }
    return ((a->remote == 0) && (b->remote != 0)) ? 1 : 0;
}

void SimCan_BusTick(uint32_t controller, int acknowledged)
{
    SimCanController *c = controller_of(controller);
    uint32_t done = 0U;
    uint32_t k;
    uint32_t index;

    if ((c == NULL) || (c->started == 0) || ((c->tx_count == 0U) && (c->tx_chosen == 0U))) {
        return;
    }
    if (acknowledged == 0) {
        c->last_error = SIM_CAN_ERROR_ACK;  /* nobody acknowledges: the frames wait, as with automatic retransmission */
        ++s_unacked[controller];
        return;
    }
    for (k = 0U; k < c->tx_count; ++k) {
        index = (c->tx_first + k) % c->tx_buffers;
        log_frame(controller, SIM_CAN_LOG_SENT, &c->tx[index]);
        done |= (1UL << index);
    }
    c->tx_first = (c->tx_first + c->tx_count) % c->tx_buffers;
    c->tx_count = 0U;
    while (c->tx_chosen != 0U) {               /* the chosen buffers, in the order of arbitration */
        index = SIM_CAN_TX_BUFFERS_MAX;
        for (k = 0U; k < c->tx_buffers; ++k) {
            if (((c->tx_chosen & (1UL << k)) != 0UL) &&
                ((index == SIM_CAN_TX_BUFFERS_MAX) || (arbitrates_before(&c->tx[k], &c->tx[index]) != 0))) {
                index = k;
            }
        }
        log_frame(controller, SIM_CAN_LOG_SENT, &c->tx[index]);
        done |= (1UL << index);
        c->tx_chosen &= ~(1UL << index);
    }
    c->flags |= SIM_CAN_FLAG_TX_DONE;
    c->flags_tx |= done;
    c->last_error = SIM_CAN_ERROR_NONE;
    if ((c->notify & SIM_CAN_NOTIFY_TX_DONE) != 0U) {
        c->event_tx_mask |= (done & c->tx_notify_mask);
    }
}

static uint32_t accept(const SimCanController *c, const SimCanFrame *frame, uint32_t *filter)
{
    uint32_t kind = (frame->extended != 0) ? 1U : 0U;
    uint32_t i;
    int match;
    const SimCanFilter *f;

    *filter = SIM_CAN_NO_FILTER;
    if ((frame->remote != 0) && (c->reject_remote[kind] != 0)) {
        return SIM_CAN_REJECT;
    }
    for (i = 0U; i < SIM_CAN_FILTERS; ++i) {
        f = &c->filters[kind][i];
        if (f->to == SIM_CAN_FILTER_OFF) {
            continue;
        }
        if (f->type == SIM_CAN_FILTER_RANGE) {
            match = ((frame->id >= f->id1) && (frame->id <= f->id2)) ? 1 : 0;
        } else if (f->type == SIM_CAN_FILTER_DUAL) {
            match = ((frame->id == f->id1) || (frame->id == f->id2)) ? 1 : 0;
        } else {
            match = ((frame->id & f->id2) == (f->id1 & f->id2)) ? 1 : 0;
        }
        if (match != 0) {
            *filter = i;
            return f->to;
        }
    }
    return c->global_to[kind];
}

int SimCan_Deliver(uint32_t controller, const SimCanFrame *frame)
{
    SimCanController *c;
    SimCanFifo *q;
    uint32_t to;
    uint32_t filter;
    uint32_t slot;

    if ((controller >= SIM_CAN_CONTROLLERS) || (frame == NULL)) {
        return SIM_CAN_DROPPED;
    }
    c = &s_ctl[controller];
    if ((c->configured == 0) || (c->started == 0) || (frame->dlc > SIM_CAN_DATA_BYTES)) {
        log_refusal(controller, frame, SIM_CAN_DROPPED);
        return SIM_CAN_DROPPED;
    }
    c->last_error = SIM_CAN_ERROR_NONE;     /* a frame went over the bus without an error */
    to = accept(c, frame, &filter);
    if (to == SIM_CAN_REJECT) {
        log_refusal(controller, frame, SIM_CAN_REJECTED);
        return SIM_CAN_REJECTED;
    }
    q = &c->fifo[to];
    if (q->count >= q->depth) {
        log_refusal(controller, frame, SIM_CAN_DROPPED);
        return SIM_CAN_DROPPED;
    }
    slot = (q->first + q->count) % q->depth;
    q->frames[slot] = *frame;
    q->frames[slot].filter = filter;
    ++q->count;
    c->flags |= (to == SIM_CAN_TO_FIFO0) ? SIM_CAN_FLAG_RX_FIFO0 : SIM_CAN_FLAG_RX_FIFO1;
    if ((c->notify & ((to == SIM_CAN_TO_FIFO0) ? SIM_CAN_NOTIFY_RX_FIFO0 : SIM_CAN_NOTIFY_RX_FIFO1)) != 0U) {
        c->event_rx[to] = 1U;
    }
    log_frame(controller, SIM_CAN_LOG_BOARD, frame);
    return SIM_CAN_DELIVERED;
}

void SimCan_SetEventHandler(SimCanHandler handler, void *argument)
{
    s_handler = handler;
    s_handler_argument = argument;
}

uint32_t SimCan_EventsWaiting(void)
{
    uint32_t i;
    uint32_t n = 0U;

    for (i = 0U; i < SIM_CAN_CONTROLLERS; ++i) {
        n += s_ctl[i].event_rx[0] + s_ctl[i].event_rx[1] + ((s_ctl[i].event_tx_mask != 0U) ? 1U : 0U);
    }
    return n;
}

uint32_t SimCan_DeliverEvents(void)
{
    uint32_t rx[SIM_CAN_CONTROLLERS][2];
    uint32_t tx[SIM_CAN_CONTROLLERS];
    void *handle[SIM_CAN_CONTROLLERS];
    uint32_t i;
    uint32_t calls = 0U;

    /* an event the handler causes waits for the next delivery */
    for (i = 0U; i < SIM_CAN_CONTROLLERS; ++i) {
        rx[i][0] = s_ctl[i].event_rx[0];
        rx[i][1] = s_ctl[i].event_rx[1];
        tx[i] = s_ctl[i].event_tx_mask;
        handle[i] = s_ctl[i].handle;
        s_ctl[i].event_rx[0] = 0U;
        s_ctl[i].event_rx[1] = 0U;
        s_ctl[i].event_tx_mask = 0U;
    }
    if (s_handler == NULL) {
        return 0U;
    }
    for (i = 0U; i < SIM_CAN_CONTROLLERS; ++i) {
        if (rx[i][0] != 0U) {
            ++calls;
            s_handler(i, SIM_CAN_EVENT_RX_FIFO0, 0U, handle[i], s_handler_argument);
        }
        if (rx[i][1] != 0U) {
            ++calls;
            s_handler(i, SIM_CAN_EVENT_RX_FIFO1, 0U, handle[i], s_handler_argument);
        }
        if (tx[i] != 0U) {
            ++calls;
            s_handler(i, SIM_CAN_EVENT_TX_DONE, tx[i], handle[i], s_handler_argument);
        }
    }
    return calls;
}
