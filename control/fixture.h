#pragma once
// Connector feedback for host tests only. Observe output pins, never internal coordinates.
#include "motion.h"
#include <stdio.h>
#include <stdlib.h>

static int delta(unsigned old, unsigned next) {
    static const unsigned pattern[]={1,3,2,6,4,12,8,9};
    if (!old || !next || old==next) return 0;
    for (unsigned i=0;i<8;i++) if (pattern[i]==old) {
        if (next==pattern[(i+1)%8]) return 1;
        if (next==pattern[(i+7)%8]) return -1;
    }
    fprintf(stderr,"invalid coil transition: %u -> %u\n",old,next);
    exit(3);
}

typedef struct {
    int x, y;
    unsigned last, rise, z;
    double ticks_mm;
} Fixture;

static unsigned switches(const Fixture *f) {
    return f->z | (f->x<=0 ? XMIN:0) | (f->y<=0 ? YMIN:0) |
           (f->x>=299*f->ticks_mm ? XMAX:0) | (f->y>=246*f->ticks_mm ? YMAX:0);
}
static void observe(Fixture *f, unsigned pins, unsigned i) {
    if ((pins&256) && !(f->last&256)) f->rise=i;
    if (!(pins&256) && (f->last&256)) f->z=(i-f->rise>25) ? Z_OPEN : 0;
    f->x+=delta(f->last&15,pins&15);
    f->y+=delta((f->last>>4)&15,(pins>>4)&15);
    f->last=pins;
}
