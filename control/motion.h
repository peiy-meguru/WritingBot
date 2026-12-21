#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>

// One timer interrupt every 50 us. Levels are sampled at the connector.
enum { XS=1, XD=2, YS=4, YD=8, DISABLE=16, PWM=32 };
enum { XMIN=1, YMIN=2, XMAX=4, YMAX=8, ESTOP=16, Z_OPEN=32 };
enum { IDLE, LIFT, SEEK, BACKOFF, LATCH, MOVE, SETTLE, PARK, DONE, FAULT };
enum { OK, INVALID, STOPPED, LIMIT, HOME_TIMEOUT, TIMING, LINK_LOST, CANCELLED, EXPIRED, RETURN_MISS, LIFT_MISS, SPAN_MISS };
enum { HEADER=16, MAX_POINTS=16000, POINT_SIZE=5, MAX_BYTES=HEADER+MAX_POINTS*POINT_SIZE,
       HZ=20000, SCALE=128, XOFF=128, YOFF=2304 };
typedef struct {
    const uint8_t *packet;
    uint32_t count, index, clock, elapsed, wait, phase, speed, length, remaining;
    int32_t x, y, dx, dy, ex, ey;
    uint16_t stable[2], z_mismatch, z_stable, pwm_width, steps_per_32mm[2];
    uint8_t backlash[2], takeup[2], forward, survey;
    int32_t span_error[2];
    uint8_t state, error, out, down, homed, coil[2];
    bool hold, held;
    uint16_t lift_ticks;
} Controller;
uint32_t read32(const uint8_t *p);
bool load_job(Controller *c, const uint8_t *packet, size_t len);
// Effective half-steps per 32 mm of measured travel, set before the first tick.
bool set_scale(Controller *c, unsigned x, unsigned y);
// Half steps lost per reversal. Zero by default until measured.
bool set_backlash(Controller *c, unsigned x, unsigned y);
// Request a pen-up traverse of both switch spans before writing.
bool check_span(Controller *c);
// Bits 0..3 and 4..7: ULN2003 IN1..4 (X and Y); bit 8: position servo.
uint16_t tick(Controller *c, uint8_t inputs, uint8_t stop);
