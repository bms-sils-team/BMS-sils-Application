#include "occ.h"

#include <math.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>

/* Demonstration settings only; replace from an approved BMS requirement. */
#define TRIP_A 40.0f
#define RECOVERY_A 5.0f
#define TRIP_DELAY_TICKS 20U /* 2.0 s at 0.1 s/tick. */
#define RECOVERY_DELAY_TICKS 10U /* 1.0 s at 0.1 s/tick. */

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

static int step(TestState *state, float current_a)
{
    uint32_t next_count = 0U;
    int next_trip = 0;
    int next_charge_enable = 0;
    int status = occ_step(current_a, TRIP_A, RECOVERY_A,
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

    for (tick = 0U; tick < 30U; ++tick) {
        require_true(step(&state, 10.0f) == 0, "normal input accepted");
        require_true(state.tripped == 0 && state.charge_enable == 1,
                     "normal charge current must remain enabled");
    }
    for (tick = 0U; tick < TRIP_DELAY_TICKS + 2U; ++tick) {
        require_true(step(&state, -50.0f) == 0,
                     "opposite-direction discharge current accepted");
        require_true(state.tripped == 0 && state.charge_enable == 1,
                     "discharge current must not cause an OCC Trip");
    }

    for (tick = 0U; tick < TRIP_DELAY_TICKS - 1U; ++tick) {
        require_true(step(&state, 45.0f) == 0,
                     "brief charge-overcurrent input accepted");
        require_true(state.tripped == 0 && state.charge_enable == 1,
                     "OCC must not trip before the required tick count");
    }
    require_true(step(&state, 20.0f) == 0, "interruption accepted");
    require_true(state.count == 0U && state.tripped == 0,
                 "short OCC excursion must reset the Trip counter");

    for (tick = 0U; tick < TRIP_DELAY_TICKS - 1U; ++tick) {
        require_true(step(&state, TRIP_A) == 0, "Trip threshold accepted");
        require_true(state.tripped == 0, "OCC tripped one tick too early");
    }
    require_true(step(&state, TRIP_A) == 0,
                 "final OCC qualifying tick accepted");
    require_true(state.tripped == 1 && state.charge_enable == 0,
                 "OCC must trip and inhibit charging on tick 20");

    require_true(step(&state, -50.0f) == 0,
                 "opposite-direction OCC Recovery input accepted");
    require_true(state.count == 1U && state.tripped == 1,
                 "discharge current must qualify OCC Recovery");
    require_true(step(&state, 20.0f) == 0, "latched-state input accepted");
    require_true(state.tripped == 1 && state.charge_enable == 0,
                 "OCC must remain latched above Recovery current");
    require_true(state.count == 0U,
                 "latched current must reset OCC Recovery qualification");

    for (tick = 0U; tick < RECOVERY_DELAY_TICKS - 1U; ++tick) {
        require_true(step(&state, RECOVERY_A) == 0,
                     "Recovery input accepted");
        require_true(state.tripped == 1 && state.charge_enable == 0,
                     "OCC must not recover before the required tick count");
    }
    require_true(step(&state, 10.0f) == 0,
                 "interrupted Recovery input accepted");
    require_true(state.count == 0U && state.tripped == 1,
                 "interrupted OCC Recovery must reset the counter");

    for (tick = 0U; tick < RECOVERY_DELAY_TICKS - 1U; ++tick) {
        require_true(step(&state, RECOVERY_A) == 0,
                     "qualified Recovery input accepted");
        require_true(state.tripped == 1,
                     "OCC Recovery occurred one tick too early");
    }
    require_true(step(&state, RECOVERY_A) == 0,
                 "final OCC Recovery tick accepted");
    require_true(state.count == 0U && state.tripped == 0 &&
                     state.charge_enable == 1,
                 "OCC must recover after the Recovery delay");

    require_true(occ_step(0.0f, RECOVERY_A, TRIP_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &charge_enable) == -1,
                 "reversed OCC thresholds must be rejected");
    require_true(occ_step(0.0f, TRIP_A, TRIP_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &charge_enable) == -1,
                 "equal OCC thresholds must be rejected");
    require_true(occ_step(0.0f, TRIP_A, -1.0f,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &charge_enable) == -1,
                 "negative OCC Recovery current must be rejected");
    require_true(occ_step(NAN, TRIP_A, RECOVERY_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &charge_enable) == -1,
                 "NaN current must be rejected");
    require_true(occ_step(0.0f, INFINITY, RECOVERY_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &charge_enable) == -1,
                 "infinite threshold must be rejected");
    require_true(occ_step(0.0f, TRIP_A, RECOVERY_A, 0U,
                          RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &charge_enable) == -1,
                 "zero Trip delay must be rejected");
    require_true(occ_step(0.0f, TRIP_A, RECOVERY_A,
                          TRIP_DELAY_TICKS, 0U, 0U, 0,
                          &count, &trip, &charge_enable) == -1,
                 "zero Recovery delay must be rejected");
    require_true(occ_step(0.0f, TRIP_A, RECOVERY_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS,
                          TRIP_DELAY_TICKS, 0,
                          &count, &trip, &charge_enable) == -1,
                 "completed OCC Trip counter must be rejected");
    require_true(occ_step(0.0f, TRIP_A, RECOVERY_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS,
                          RECOVERY_DELAY_TICKS, 1,
                          &count, &trip, &charge_enable) == -1,
                 "completed OCC Recovery counter must be rejected");
    require_true(occ_step(0.0f, TRIP_A, RECOVERY_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 2,
                          &count, &trip, &charge_enable) == -1,
                 "invalid OCC Trip state must be rejected");
    require_true(count == 0U && trip == 1 && charge_enable == 0,
                 "invalid OCC input must inhibit charging");
    require_true(occ_step(0.0f, TRIP_A, RECOVERY_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 0,
                          NULL, &trip, &charge_enable) == -1,
                 "NULL OCC output pointer must be rejected");

    puts("PASS: OCC trip and delayed recovery behavior checks completed.");
    return EXIT_SUCCESS;
}
