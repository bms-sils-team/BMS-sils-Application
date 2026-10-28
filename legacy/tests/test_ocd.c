#include "ocd.h"

#include <math.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>

/* Demonstration settings only; replace from an approved BMS requirement. */
#define TRIP_MAG_A 40.0f
#define RECOVERY_MAG_A 5.0f
#define TRIP_DELAY_TICKS 20U /* 2.0 s at 0.1 s/tick. */
#define RECOVERY_DELAY_TICKS 10U /* 1.0 s at 0.1 s/tick. */

typedef struct {
    uint32_t count;
    int tripped;
    int discharge_enable;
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
    int next_discharge_enable = 0;
    int status = ocd_step(current_a, TRIP_MAG_A, RECOVERY_MAG_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS,
                          state->count, state->tripped, &next_count,
                          &next_trip, &next_discharge_enable);
    state->count = next_count;
    state->tripped = next_trip;
    state->discharge_enable = next_discharge_enable;
    return status;
}

int main(void)
{
    TestState state = {0U, 0, 1};
    unsigned int tick;
    uint32_t count = 0U;
    int trip = 0;
    int discharge_enable = 1;

    for (tick = 0U; tick < 30U; ++tick) {
        require_true(step(&state, -10.0f) == 0, "normal input accepted");
        require_true(state.tripped == 0 && state.discharge_enable == 1,
                     "normal discharge current must remain enabled");
    }
    for (tick = 0U; tick < TRIP_DELAY_TICKS + 2U; ++tick) {
        require_true(step(&state, 45.0f) == 0,
                     "opposite-direction charge current accepted");
        require_true(state.tripped == 0 && state.discharge_enable == 1,
                     "charge current must not cause an OCD Trip");
    }

    for (tick = 0U; tick < TRIP_DELAY_TICKS - 1U; ++tick) {
        require_true(step(&state, -45.0f) == 0,
                     "brief discharge-overcurrent input accepted");
        require_true(state.tripped == 0 && state.discharge_enable == 1,
                     "OCD must not trip before the required tick count");
    }
    require_true(step(&state, -20.0f) == 0, "interruption accepted");
    require_true(state.count == 0U && state.tripped == 0,
                 "short OCD excursion must reset the Trip counter");

    for (tick = 0U; tick < TRIP_DELAY_TICKS - 1U; ++tick) {
        require_true(step(&state, -TRIP_MAG_A) == 0,
                     "OCD Trip threshold accepted");
        require_true(state.tripped == 0, "OCD tripped one tick too early");
    }
    require_true(step(&state, -TRIP_MAG_A) == 0,
                 "final OCD qualifying tick accepted");
    require_true(state.tripped == 1 && state.discharge_enable == 0,
                 "OCD must trip and inhibit discharging on tick 20");

    require_true(step(&state, -20.0f) == 0, "latched-state input accepted");
    require_true(state.tripped == 1 && state.discharge_enable == 0,
                 "OCD must remain latched above Recovery magnitude");

    for (tick = 0U; tick < RECOVERY_DELAY_TICKS - 1U; ++tick) {
        require_true(step(&state, -RECOVERY_MAG_A) == 0,
                     "OCD Recovery input accepted");
        require_true(state.tripped == 1 && state.discharge_enable == 0,
                     "OCD must not recover before the required tick count");
    }
    require_true(step(&state, -10.0f) == 0,
                 "interrupted OCD Recovery input accepted");
    require_true(state.count == 0U && state.tripped == 1,
                 "interrupted OCD Recovery must reset the counter");

    for (tick = 0U; tick < RECOVERY_DELAY_TICKS - 1U; ++tick) {
        require_true(step(&state, -RECOVERY_MAG_A) == 0,
                     "qualified OCD Recovery input accepted");
        require_true(state.tripped == 1,
                     "OCD Recovery occurred one tick too early");
    }
    require_true(step(&state, -RECOVERY_MAG_A) == 0,
                 "final OCD Recovery tick accepted");
    require_true(state.count == 0U && state.tripped == 0 &&
                     state.discharge_enable == 1,
                 "OCD must recover after the Recovery delay");

    require_true(ocd_step(0.0f, RECOVERY_MAG_A, TRIP_MAG_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &discharge_enable) == -1,
                 "reversed OCD magnitudes must be rejected");
    require_true(ocd_step(0.0f, TRIP_MAG_A, TRIP_MAG_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &discharge_enable) == -1,
                 "equal OCD magnitudes must be rejected");
    require_true(ocd_step(0.0f, TRIP_MAG_A, -1.0f,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &discharge_enable) == -1,
                 "negative OCD Recovery magnitude must be rejected");
    require_true(ocd_step(NAN, TRIP_MAG_A, RECOVERY_MAG_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &discharge_enable) == -1,
                 "NaN current must be rejected");
    require_true(ocd_step(0.0f, INFINITY, RECOVERY_MAG_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &discharge_enable) == -1,
                 "infinite OCD magnitude must be rejected");
    require_true(ocd_step(0.0f, TRIP_MAG_A, RECOVERY_MAG_A, 0U,
                          RECOVERY_DELAY_TICKS, 0U, 0,
                          &count, &trip, &discharge_enable) == -1,
                 "zero OCD Trip delay must be rejected");
    require_true(ocd_step(0.0f, TRIP_MAG_A, RECOVERY_MAG_A,
                          TRIP_DELAY_TICKS, 0U, 0U, 0,
                          &count, &trip, &discharge_enable) == -1,
                 "zero OCD Recovery delay must be rejected");
    require_true(ocd_step(0.0f, TRIP_MAG_A, RECOVERY_MAG_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS,
                          TRIP_DELAY_TICKS, 0,
                          &count, &trip, &discharge_enable) == -1,
                 "completed OCD Trip counter must be rejected");
    require_true(ocd_step(0.0f, TRIP_MAG_A, RECOVERY_MAG_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS,
                          RECOVERY_DELAY_TICKS, 1,
                          &count, &trip, &discharge_enable) == -1,
                 "completed OCD Recovery counter must be rejected");
    require_true(ocd_step(0.0f, TRIP_MAG_A, RECOVERY_MAG_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 2,
                          &count, &trip, &discharge_enable) == -1,
                 "invalid OCD Trip state must be rejected");
    require_true(count == 0U && trip == 1 && discharge_enable == 0,
                 "invalid OCD input must inhibit discharging");
    require_true(ocd_step(0.0f, TRIP_MAG_A, RECOVERY_MAG_A,
                          TRIP_DELAY_TICKS, RECOVERY_DELAY_TICKS, 0U, 0,
                          NULL, &trip, &discharge_enable) == -1,
                 "NULL OCD output pointer must be rejected");

    puts("PASS: OCD trip and delayed recovery behavior checks completed.");
    return EXIT_SUCCESS;
}
