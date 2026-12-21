#include "motion.h"
#include <string.h>
#include <stdlib.h>

uint32_t read32(const uint8_t *p) {
    return p[0] | (uint32_t)p[1]<<8 | (uint32_t)p[2]<<16 | (uint32_t)p[3]<<24;
}
static int read16(const uint8_t *p) { return p[0] | p[1]<<8; }
static uint32_t checksum(const uint8_t *p, size_t len) {
    uint32_t crc = ~0u;
    for (size_t i=0;i<len;i++) {
        if (i>=12 && i<16) continue;
        crc ^= p[i];
        for (int b=0;b<8;b++) crc = (crc>>1) ^ ((crc&1) ? 0xedb88320u : 0);
    }
    return ~crc;
}
static void transition(Controller *c, int state) {
    c->state=state; c->elapsed=0; c->phase=0;
    c->stable[0]=c->stable[1]=c->z_mismatch=c->z_stable=0; c->wait=0; c->homed=0;
}
static void fail(Controller *c, int err) {
    transition(c,FAULT); c->error=err; c->down=0; c->out=DISABLE;
}
bool load_job(Controller *c, const uint8_t *p, size_t len) {
    memset(c,0,sizeof(*c)); fail(c,INVALID);
    if (len<HEADER || len>MAX_BYTES || memcmp(p,"INK2",4) || !read32(p+4)) return false;
    uint32_t n=read32(p+8);
    if (n<2 || n>MAX_POINTS || len!=HEADER+POINT_SIZE*n || checksum(p,len)!=read32(p+12)) return false;
    bool ink=false;
    for (unsigned i=0;i<n;i++) {
        const uint8_t *q=p+HEADER+i*POINT_SIZE;
        if (read16(q)>297*SCALE || read16(q+2)>210*SCALE || q[4]>8 || (!i && q[4])) return false;
        ink |= q[4];
    }
    if (!ink) return false;
    c->packet=p; c->count=n; c->error=OK; c->pwm_width=21;
    transition(c,LIFT); return set_scale(c,4096,4096);
}
bool set_scale(Controller *c, unsigned x, unsigned y) {
    if (c->state!=LIFT || c->clock || x<3900 || x>4250 || y<3900 || y>4250) return false;
    c->steps_per_32mm[0]=x;
    c->steps_per_32mm[1]=y;
    return true;
}
bool set_backlash(Controller *c, unsigned x, unsigned y) {
    if (c->state!=LIFT || c->clock || x>64 || y>64) return false;
    c->backlash[0]=x; c->backlash[1]=y;
    return true;
}
enum { NO_SURVEY, REQUESTED, OUTWARD, INWARD };
bool check_span(Controller *c) {
    if (c->state!=LIFT || c->clock) return false;
    c->survey=REQUESTED;
    return true;
}
static int scaled(int units, unsigned per32mm) {
    return (units*per32mm+2048u)/4096u;
}
// Normally closed switches. Require continuous level for 4 ms with no stepping.
static void home(Controller *c, unsigned in) {
    int release=c->state==BACKOFF;
    unsigned rate=c->state==SEEK ? 450 : release ? 220 : 100;
    if (c->elapsed > (c->state==SEEK ? 95u : 5u)*HZ) { fail(c,HOME_TIMEOUT); return; }
    c->out=release ? XD|YD : 0;
    c->phase+=rate;
    bool pulse=c->phase>=HZ;
    if (pulse) c->phase-=HZ;
    for (int i=0;i<2;i++) {
        int bit=1<<i;
        if (c->homed&bit) continue;
        if (!!(in&bit)!=release) {
            if (++c->stable[i]>=80) c->homed|=bit;
        } else {
            c->stable[i]=0;
            if (pulse) c->out|=i ? YS : XS;
        }
    }
    if (c->homed!=3) return;
    if (c->state==LATCH && c->survey==REQUESTED) {
        c->survey=OUTWARD;
        transition(c,LATCH);
    } else transition(c,c->state+1);
}
static void take_up(Controller *c) {
    // LATCH finishes with both axes on the negative flank. A stationary axis
    // keeps its previous flank, even across pressure changes and pen lifts.
    for (int i=0;i<2;i++) {
        int d=i ? c->dy : c->dx;
        if (d && ((d>0)!=!!(c->forward&(1u<<i)))) {
            c->takeup[i]=c->backlash[i];
            c->forward^=1u<<i;
        }
    }
}
// Same datum on arrival as on initial latch. A return alone cannot detect
// a wrong distance per step: outbound and inbound counts cancel exactly.
static void verify_travel(Controller *c, unsigned in) {
    const int outward=c->survey==OUTWARD, dir=outward ? 1 : -1;
    const int fault=outward ? SPAN_MISS : RETURN_MISS;
    int span[2]={scaled(299*SCALE,c->steps_per_32mm[0]),scaled(246*SCALE,c->steps_per_32mm[1])};
    int32_t *pos[2]={&c->x,&c->y};
    if (!c->wait) {
        c->wait=1;
        c->dx=c->dy=dir; c->out=outward ? XD|YD : 0; take_up(c);
    }
    if (c->elapsed > 100u*HZ) { fail(c,fault); return; }
    bool slack=c->takeup[0] || c->takeup[1];
    bool near=false;
    for (int i=0;i<2;i++) {
        if (c->homed&(1u<<i)) continue;
        if ((outward ? span[i]-*pos[i] : *pos[i])<=160) near=true;
    }
    c->phase+=slack ? 220 : near ? 100 : 450;
    bool pulse=c->phase>=HZ;
    if (pulse) c->phase-=HZ;
    for (int i=0;i<2;i++) {
        unsigned bit=1u<<i;
        int error=*pos[i]-(outward ? span[i] : 0);
        int limit=c->steps_per_32mm[i]/128;
        bool at_end=in&(outward ? bit<<2 : bit);
        bool at_start=in&(outward ? bit : bit<<2);
        // A departure switch may remain actuated only inside its release band.
        if (at_start && (at_end || (outward ? *pos[i] : span[i]-*pos[i])>160)) {
            fail(c,LIMIT); return;
        }
        if (c->homed&bit) {
            if (!at_end) { fail(c,fault); return; }
            continue;
        }
        if (outward) c->span_error[i]=error;
        if (at_end) {
            if (abs(error)>limit) { fail(c,fault); return; }
            if (++c->stable[i]>=80) c->homed|=bit;
        } else {
            c->stable[i]=0;
            if (!pulse) continue;
            if (slack) {
                if (!c->takeup[i]) continue;
                c->takeup[i]--;
            } else {
                if (dir*error>=limit) { fail(c,fault); return; }
                *pos[i]+=dir;
            }
            c->out|=i ? YS : XS;
        }
    }
    if (c->homed!=3) return;
    if (outward) {
        c->survey=INWARD;
        transition(c,LATCH);
    } else if (c->survey==INWARD) {
        c->survey=NO_SURVEY;
        c->x=c->y=0;
        transition(c,MOVE);
    } else transition(c,DONE);
}
static void segment(Controller *c) {
    if (c->index==c->count) {
        c->down=0; transition(c,PARK); return;
    }
    const uint8_t *p=c->packet+HEADER+c->index*POINT_SIZE;
    if ((!p[4])!=(!c->down)) {
        c->down=p[4]; transition(c,SETTLE); return;
    }
    c->down=p[4];  // Keep moving between pressure levels.
    c->dx=scaled(read16(p)+XOFF,c->steps_per_32mm[0])-c->x;
    c->dy=scaled(read16(p+2)+YOFF,c->steps_per_32mm[1])-c->y;
    int ax=abs(c->dx), ay=abs(c->dy);
    c->length=c->remaining=ax>ay ? ax : ay;
    c->ex=c->ey=c->length/2;
    c->out=(c->dx>=0 ? XD : 0) | (c->dy>=0 ? YD : 0);
    take_up(c);
    c->speed=120; c->phase=0; c->elapsed=0;
    if (!c->length) c->index++;
}
static void advance(Controller *c) {
    if (!c->remaining) { segment(c); return; }
    if (c->takeup[0] || c->takeup[1]) {
        c->phase+=220;
        if (c->phase>=HZ) {
            c->phase-=HZ;
            for (int i=0;i<2;i++) if (c->takeup[i]) {
                c->out|=i ? YS : XS;
                c->takeup[i]--;
            }
        }
        return;  // No motion in page coordinates during flank take-up.
    }
    // 78.125 mm/s² per dominant axis, conservative stop at each vertex.
    if (!(c->elapsed%20)) {
        if (c->speed*c->speed >= 20000*c->remaining) {
            if (c->speed>120) c->speed-=10;
        } else if (c->speed<510) c->speed+=10;
    }
    c->phase+=c->speed;
    if (c->phase<HZ) return;
    c->phase-=HZ;
    c->ex+=abs(c->dx); c->ey+=abs(c->dy);
    if (c->ex>=(int)c->length) { c->ex-=c->length; c->x+=c->dx<0 ? -1 : 1; c->out|=XS; }
    if (c->ey>=(int)c->length) { c->ey-=c->length; c->y+=c->dy<0 ? -1 : 1; c->out|=YS; }
    if (!--c->remaining) c->index++;
}
uint16_t tick(Controller *c, uint8_t in, uint8_t stop) {
    c->out &= ~(XS|YS|PWM);
    if (c->state> IDLE && c->state<DONE) {
        if (!c->hold && !c->held && !c->lift_ticks) c->elapsed++;
        if (in&ESTOP) fail(c,STOPPED);
        else if (stop) fail(c,stop);
        else if ((in&(XMAX|YMAX)) && c->survey<OUTWARD) fail(c,LIMIT);
        else if (c->clock>=HZ*3600u) fail(c,EXPIRED);
        else if ((c->state==MOVE || c->state==SETTLE) && (((in&XMIN) && c->x>60) || ((in&YMIN) && c->y>60))) fail(c,LIMIT);
    }
    // Freeze the DDA, winding phase and homing timers, but keep driving the
    // lift servo and sampling safety inputs. Resume from the same microstep.
    bool suspended=(c->hold || c->held || c->lift_ticks) && c->state>IDLE && c->state<DONE;
    if (suspended) {
        if (c->hold!=c->held) {
            c->held=c->hold; c->lift_ticks=1; c->z_stable=0;
            c->stable[0]=c->stable[1]=0;
        }
        bool target=!c->hold && c->down;
        if (!!(in&Z_OPEN)!=target) c->z_stable=0;
        else if (c->z_stable<80) c->z_stable++;
        if (c->lift_ticks>=HZ/4 && c->z_stable>=80) {
            c->lift_ticks=0; c->z_mismatch=0;
        } else if (!c->lift_ticks) {
            if (c->z_stable) c->z_mismatch=0;
            else if (++c->z_mismatch>=80) fail(c,LIFT_MISS);
        } else if (++c->lift_ticks>HZ*45/100) fail(c,LIFT_MISS);
    }
    // Grounded at lift. Require stable feedback before allowing any lateral motion.
    bool waiting=c->state==LIFT || c->state==SETTLE || (c->state==PARK && !c->wait);
    bool ready=false;
    if (!suspended && c->state>IDLE && c->state<DONE) {
        bool mismatch=!!(in&Z_OPEN)!=!!c->down;
        if (mismatch) {
            c->z_stable=0;
            if (c->z_mismatch<80) c->z_mismatch++;
        } else {
            c->z_mismatch=0;
            if (c->z_stable<80) c->z_stable++;
        }
        ready=c->elapsed>=HZ/4 && c->z_stable>=80;
        if (waiting ? c->elapsed>HZ*45/100 : c->z_mismatch>=80) fail(c,LIFT_MISS);
    }
    if (!suspended) switch(c->state) {
    case LIFT: if (ready) transition(c,SEEK); break;
    case SEEK: case BACKOFF: case LATCH:
        if (c->survey>=OUTWARD) verify_travel(c,in);
        else home(c,in);
        break;
    case MOVE: advance(c); break;
    case SETTLE: if (ready) transition(c,MOVE); break;
    case PARK: if (!waiting || ready) verify_travel(c,in); break;
    default: c->out=DISABLE; break;
    }
    unsigned frame=c->clock++%400;
    if (!frame) c->pwm_width=c->down && !c->hold ? 30+c->down : 21;
    if (frame<c->pwm_width) c->out|=PWM;
    // One or two windings on. Maintains phase across reversals, drops power on stop.
    static const uint8_t half[8]={1,3,2,6,4,12,8,9};
    uint16_t pins=(c->out&PWM) ? 256 : 0;
    if (!(c->out&DISABLE) && c->state<DONE) {
        for (int i=0;i<2;i++) {
            unsigned step=1u<<(2*i);
            if (c->out&step) c->coil[i]=(c->coil[i]+((c->out&(2*step)) ? 1 : 7))&7;
            pins|=(uint16_t)half[c->coil[i]]<<(4*i);
        }
    }
    return pins;
}
