/*
 * Platform part "sim_mcu" (sim_mcu.h describes it). Platform code, not drafted; no protection logic.
 */

#include <setjmp.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "sim_mcu.h"

typedef struct {
    int active;
    uint64_t period_us;
    uint64_t due_us;
    SimMcuTimerCallback callback;
    void *argument;
    uint32_t event;
} SimMcuTimer;

typedef struct {
    uint32_t port;
    uint32_t pin;
    uint32_t edge;
} SimMcuEdge;

static uint8_t s_output[SIM_MCU_PORTS][SIM_MCU_PINS];
static uint8_t s_configured[SIM_MCU_PORTS][SIM_MCU_PINS];
static uint8_t s_latch[SIM_MCU_PORTS][SIM_MCU_PINS];
static uint8_t s_driven[SIM_MCU_PORTS][SIM_MCU_PINS];
static uint8_t s_edges[SIM_MCU_PORTS][SIM_MCU_PINS];
static uint64_t s_now_us;
static SimMcuTimer s_timers[SIM_MCU_TIMERS];
static SimMcuEdge s_waiting[SIM_MCU_EVENT_CAPACITY];
static uint32_t s_waiting_count;
static uint32_t s_lost;
static SimMcuPinHandler s_handler;
static void *s_handler_argument;
static int s_halted;

static jmp_buf s_escape;
static volatile int s_escape_armed;

/* ------------------------------------------------------------------ reset */

void SimMcu_McuReset(void)
{
    uint32_t port;
    uint32_t pin;
    uint32_t i;

    for (port = 0U; port < SIM_MCU_PORTS; ++port) {
        for (pin = 0U; pin < SIM_MCU_PINS; ++pin) {
            s_output[port][pin] = 0U;
            s_configured[port][pin] = 0U;
            s_latch[port][pin] = 0U;
            s_driven[port][pin] = 0U;
            s_edges[port][pin] = 0U;
        }
    }
    s_now_us = 0U;
    for (i = 0U; i < SIM_MCU_TIMERS; ++i) {
        s_timers[i].active = 0;
        s_timers[i].period_us = 0U;
        s_timers[i].due_us = 0U;
        s_timers[i].callback = NULL;
        s_timers[i].argument = NULL;
        s_timers[i].event = 0U;
    }
    s_waiting_count = 0U;
    s_halted = 0;
}

void SimMcu_PowerOn(void)
{
    SimMcu_McuReset();
    s_lost = 0U;
}

/* ------------------------------------------------------------------ pins */

static int pin_exists(uint32_t port, uint32_t pin)
{
    return ((port < SIM_MCU_PORTS) && (pin < SIM_MCU_PINS)) ? 1 : 0;
}

static int level_of(uint32_t port, uint32_t pin)
{
    return (s_output[port][pin] != 0U) ? (int)s_latch[port][pin] : (int)s_driven[port][pin];
}

static void record_edge(uint32_t port, uint32_t pin, int before, int after)
{
    uint32_t edge;

    if (before == after) {
        return;
    }
    edge = (after != 0) ? SIM_MCU_EDGE_RISING : SIM_MCU_EDGE_FALLING;
    if ((s_edges[port][pin] & edge) == 0U) {
        return;
    }
    if (s_waiting_count >= SIM_MCU_EVENT_CAPACITY) {
        ++s_lost;
        return;
    }
    s_waiting[s_waiting_count].port = port;
    s_waiting[s_waiting_count].pin = pin;
    s_waiting[s_waiting_count].edge = edge;
    ++s_waiting_count;
}

void SimMcu_PinConfigure(uint32_t port, uint32_t pin, int output, uint32_t edges)
{
    if (pin_exists(port, pin) == 0) {
        return;
    }
    s_output[port][pin] = (uint8_t)((output != 0) ? 1U : 0U);
    s_configured[port][pin] = 1U;
    s_edges[port][pin] = (uint8_t)(edges & SIM_MCU_EDGE_BOTH);
}

void SimMcu_PinEdges(uint32_t port, uint32_t pin, uint32_t edges)
{
    if (pin_exists(port, pin) == 0) {
        return;
    }
    s_edges[port][pin] = (uint8_t)(edges & SIM_MCU_EDGE_BOTH);
}

void SimMcu_PinWrite(uint32_t port, uint32_t pin, int level)
{
    int before;

    if (pin_exists(port, pin) == 0) {
        return;
    }
    before = level_of(port, pin);
    if (s_configured[port][pin] == 0U) {
        s_output[port][pin] = 1U;      /* written before any configuration: the firmware drives it */
    }
    s_latch[port][pin] = (uint8_t)((level != 0) ? 1U : 0U);
    record_edge(port, pin, before, level_of(port, pin));
}

void SimMcu_PinDrive(uint32_t port, uint32_t pin, int level)
{
    int before;

    if (pin_exists(port, pin) == 0) {
        return;
    }
    before = level_of(port, pin);
    s_driven[port][pin] = (uint8_t)((level != 0) ? 1U : 0U);
    record_edge(port, pin, before, level_of(port, pin));
}

int SimMcu_PinLevel(uint32_t port, uint32_t pin)
{
    if (pin_exists(port, pin) == 0) {
        return 0;
    }
    return level_of(port, pin);
}

int SimMcu_PinIsOutput(uint32_t port, uint32_t pin)
{
    if (pin_exists(port, pin) == 0) {
        return 0;
    }
    return (s_output[port][pin] != 0U) ? 1 : 0;
}

/* ------------------------------------------------------------------ firmware code with the escape */

/* What one guarded call runs: firmware code, a timer callback or the pin handler. */
typedef struct {
    int kind;
    SimMcuCode code;
    SimMcuTimerCallback callback;
    void *argument;
    uint32_t event;
    uint32_t port;
    uint32_t pin;
} SimMcuCall;

static void call_now(const SimMcuCall *call)
{
    if (call->kind == 0) {
        call->code();
    } else if (call->kind == 1) {
        call->callback(call->argument, call->event);
    } else {
        s_handler(call->port, call->pin, call->event, s_handler_argument);
    }
}

/* Runs one call with its own escape. The escape of an outer call is kept and put back afterwards, so the escapes
 * nest; a halt inside this call then ends the outer call as well. */
static void guarded(const SimMcuCall *call)
{
    jmp_buf outer;
    int outer_armed = s_escape_armed;

    memcpy(outer, s_escape, sizeof(jmp_buf));
    if (setjmp(s_escape) == 0) {
        s_escape_armed = 1;
        call_now(call);
    }
    memcpy(s_escape, outer, sizeof(jmp_buf));
    s_escape_armed = outer_armed;
    if ((s_halted != 0) && (s_escape_armed != 0)) {
        s_escape_armed = 0;
        longjmp(s_escape, 1);
    }
}

static int run_code(SimMcuCode code)
{
    SimMcuCall call;

    if ((s_halted != 0) || (code == NULL)) {
        return s_halted;
    }
    memset(&call, 0, sizeof(call));
    call.kind = 0;
    call.code = code;
    guarded(&call);
    return s_halted;
}

static void run_timer(SimMcuTimerCallback callback, void *argument, uint32_t event)
{
    SimMcuCall call;

    if ((s_halted != 0) || (callback == NULL)) {
        return;
    }
    memset(&call, 0, sizeof(call));
    call.kind = 1;
    call.callback = callback;
    call.argument = argument;
    call.event = event;
    guarded(&call);
}

static void run_handler(uint32_t port, uint32_t pin, uint32_t edge)
{
    SimMcuCall call;

    if ((s_halted != 0) || (s_handler == NULL)) {
        return;
    }
    memset(&call, 0, sizeof(call));
    call.kind = 2;
    call.port = port;
    call.pin = pin;
    call.event = edge;
    guarded(&call);
}

int SimMcu_Run(SimMcuCode code)
{
    return run_code(code);
}

void SimMcu_Halt(void)
{
    s_halted = 1;
    if (s_escape_armed != 0) {
        s_escape_armed = 0;
        longjmp(s_escape, 1);
    }
}

/* A halt outside any guarded call (firmware code the adapter called directly) only marks the MCU as halted. */

int SimMcu_Halted(void)
{
    return s_halted;
}

/* ------------------------------------------------------------------ edges */

void SimMcu_SetPinEventHandler(SimMcuPinHandler handler, void *argument)
{
    s_handler = handler;
    s_handler_argument = argument;
}

uint32_t SimMcu_DeliverPinEvents(void)
{
    SimMcuEdge now[SIM_MCU_EVENT_CAPACITY];
    uint32_t count = s_waiting_count;
    uint32_t i;

    /* an edge the handler causes waits for the next delivery */
    for (i = 0U; i < count; ++i) {
        now[i] = s_waiting[i];
    }
    s_waiting_count = 0U;
    for (i = 0U; i < count; ++i) {
        run_handler(now[i].port, now[i].pin, now[i].edge);
    }
    return count;
}

uint32_t SimMcu_EventsWaiting(void)
{
    return s_waiting_count;
}

uint32_t SimMcu_EventsLost(void)
{
    return s_lost;
}

/* ------------------------------------------------------------------ time */

uint32_t SimMcu_TickMs(void)
{
    return (uint32_t)(s_now_us / 1000U);
}

uint64_t SimMcu_TimeUs(void)
{
    return s_now_us;
}

void SimMcu_Advance(uint32_t milliseconds)
{
    uint64_t target = s_now_us + ((uint64_t)milliseconds * 1000U);
    uint32_t i;
    int next;
    uint64_t due;

    for (;;) {
        next = -1;
        due = 0U;
        for (i = 0U; i < SIM_MCU_TIMERS; ++i) {
            if ((s_timers[i].active != 0) && (s_timers[i].due_us <= target) &&
                ((next < 0) || (s_timers[i].due_us < due))) {
                next = (int)i;
                due = s_timers[i].due_us;
            }
        }
        if (next < 0) {
            break;
        }
        s_now_us = due;
        s_timers[next].due_us += s_timers[next].period_us;
        run_timer(s_timers[next].callback, s_timers[next].argument, s_timers[next].event);
    }
    s_now_us = target;
}

int SimMcu_TimerStart(uint32_t period_us, SimMcuTimerCallback callback, void *argument, uint32_t event)
{
    uint32_t i;

    if ((period_us == 0U) || (callback == NULL)) {
        return -1;
    }
    for (i = 0U; i < SIM_MCU_TIMERS; ++i) {
        if (s_timers[i].active == 0) {
            s_timers[i].active = 1;
            s_timers[i].period_us = (uint64_t)period_us;
            s_timers[i].due_us = s_now_us + (uint64_t)period_us;
            s_timers[i].callback = callback;
            s_timers[i].argument = argument;
            s_timers[i].event = event;
            return (int)i;
        }
    }
    return -1;
}

void SimMcu_TimerStop(int timer)
{
    if ((timer >= 0) && ((uint32_t)timer < SIM_MCU_TIMERS)) {
        s_timers[timer].active = 0;
    }
}
