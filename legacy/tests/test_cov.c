#include "cov.h"

#include <stdio.h>
#include <stdlib.h>

/* Demonstration settings only; replace from an approved cell/BMS requirement. */
#define TRIP_V 4.20f
#define RECOVERY_V 4.10f
#define TRIP_DELAY_TICKS 50U /* 5.0 s at 0.1 s/tick. */
#define RECOVERY_DELAY_TICKS 20U /* 2.0 s at 0.1 s/tick. */

typedef struct {
    uint32_t count;
    int tripped;
    int charge_enable;
} TestState;

static void require_true(int condition, const char *message)
{
    if (!condition) {
        fprintf(stderr, "FAIL: %s\n", message);
        exit(EXIT_FAILURE);
    }
}

static int step(TestState *state, float voltage)
{
    uint32_t next_count = 0U;
    int next_trip = 0;
    int next_charge_enable = 0;
    int status = cov_step(voltage, TRIP_V, RECOVERY_V,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS,
                          state->count, state->tripped, &next_count,
                          &next_trip, &next_charge_enable);
    state->count = next_count;
    state->tripped = next_trip;
    state->charge_enable = next_charge_enable;
    return status;
}

int main(void)
{
    TestState state = {0U, 0, 1};
    unsigned int tick;
    uint32_t count = 0U;
    int trip = 0;
    int charge_enable = 1;

    for (tick = 0U; tick < 60U; ++tick) {
        require_true(step(&state, 4.15f) == 0, "normal input accepted");
        require_true(state.tripped == 0 && state.charge_enable == 1,
                     "normal voltage must not block charging");
    }

    for (tick = 0U; tick < TRIP_DELAY_TICKS - 1U; ++tick) {
        require_true(step(&state, 4.21f) == 0, "brief fault input accepted");
        require_true(state.tripped == 0 && state.charge_enable == 1,
                     "COV must not trip before the required tick count");
    }
    require_true(step(&state, 4.15f) == 0, "interruption accepted");
    require_true(state.count == 0U && state.tripped == 0,
                 "short excursion must reset the qualification counter");

    for (tick = 0U; tick < TRIP_DELAY_TICKS - 1U; ++tick) {
        require_true(step(&state, TRIP_V) == 0, "threshold input accepted");
        require_true(state.tripped == 0, "trip occurred one tick too early");
    }
    require_true(step(&state, TRIP_V) == 0, "final qualifying tick accepted");
    require_true(state.tripped == 1 && state.charge_enable == 0,
                 "COV must trip and inhibit charging on tick 50");

    require_true(step(&state, 4.15f) == 0, "latched-state input accepted");
    require_true(state.tripped == 1 && state.charge_enable == 0,
                 "COV must remain latched above recovery voltage");

    for (tick = 0U; tick < RECOVERY_DELAY_TICKS - 1U; ++tick) {
        require_true(step(&state, RECOVERY_V) == 0,
                     "recovery input accepted");
        require_true(state.tripped == 1 && state.charge_enable == 0,
                     "COV must not recover before the required tick count");
    }
    require_true(step(&state, 4.15f) == 0,
                 "interrupted recovery input accepted");
    require_true(state.count == 0U && state.tripped == 1,
                 "interrupted recovery must reset the recovery counter");

    for (tick = 0U; tick < RECOVERY_DELAY_TICKS - 1U; ++tick) {
        require_true(step(&state, RECOVERY_V) == 0,
                     "qualified recovery input accepted");
        require_true(state.tripped == 1,
                     "recovery occurred one tick too early");
    }
    require_true(step(&state, RECOVERY_V) == 0,
                 "final recovery tick accepted");
    require_true(state.count == 0U && state.tripped == 0 &&
                     state.charge_enable == 1,
                 "COV must recover after the recovery delay");

    require_true(cov_step(4.15f, TRIP_V, RECOVERY_V, 0U,
                          RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &charge_enable) == -1,
                 "invalid trip delay must be rejected");
    require_true(cov_step(4.15f, TRIP_V, RECOVERY_V,
                          TRIP_DELAY_TICKS, 0U, 0U, 0,
                          &count, &trip, &charge_enable) == -1,
                 "invalid recovery delay must be rejected");
    require_true(cov_step(4.15f, TRIP_V, RECOVERY_V,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS,
                          TRIP_DELAY_TICKS, 0,
                          &count, &trip, &charge_enable) == -1,
                 "completed trip counter must not be accepted as input state");
    require_true(cov_step(RECOVERY_V, TRIP_V, RECOVERY_V,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS,
                          RECOVERY_DELAY_TICKS, 1,
                          &count, &trip, &charge_enable) == -1,
                 "completed recovery counter must not be accepted as input state");
    require_true(trip == 1 && charge_enable == 0,
                 "invalid configuration must inhibit charging");

    puts("PASS: COV trip and delayed recovery behavior checks completed.");
    return EXIT_SUCCESS;
}
