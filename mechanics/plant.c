// Continuous states driven exclusively by the nine connector levels; no ideal step injection.
#include "plant.h"
#include <math.h>
#include <stdio.h>
#define PI 3.141592653589793
static double clip(double x,double a,double b) { return x<a?a:(x>b?b:x); }
static double table[8192],end[3];
static int size[3];
int load_support(const char *name) {
    FILE *fp=fopen(name,"r");
    if (!fp) return 0;
    for(int i=0;i<3;i++) if(fscanf(fp,"%d",&size[i])!=1 || size[i]<2 || size[i]>128) return 0;
    for(int i=0;i<3;i++) if(fscanf(fp,"%lf",&end[i])!=1 || !(end[i]>0)) return 0;
    int n=size[0]*size[1]*size[2];
    if(n>8192) return 0;
    for(int i=0;i<n;i++) if(fscanf(fp,"%lf",&table[i])!=1) return 0;
    fclose(fp);return 1;
}
static double support(double x,double y,double f) {
    double a[3]={x,y,f};int k[3];
    for(int i=0;i<3;i++) {
        a[i]=clip(a[i]/end[i],0,1)*(size[i]-1);
        k[i]=(int)a[i];if(k[i]==size[i]-1) k[i]--;
        a[i]-=k[i];
    }
    double d=0;
    for(int i=0;i<2;i++) for(int j=0;j<2;j++) {
        int u=((i+k[0])*size[1]+j+k[1])*size[2]+k[2];
        d+=(i?a[0]:1-a[0])*(j?a[1]:1-a[1])*((1-a[2])*table[u]+a[2]*table[u+1]);
    }
    return d;
}
void init(Plant *p,double ratio,double drag_x,double strength,double wave,double mu,double ppm) {
    *p=(Plant){.dt=50e-6*(1+ppm*1e-6),.strength=strength,.wave=wave,.load_mu=mu,
        .bridge=1,.angle=-36,.setpoint=-36,.slide=-3.43,.z=-3.43,.us=1050};
    p->axes[0]=(Drive){.limit=299,.mass=.72,.drag=drag_x,.lash=.105,.datum=12.01,.ratio=ratio};
    p->axes[1]=(Drive){.limit=246,.mass=.38,.drag=.56,.lash=.080,.datum=19.03,.ratio=ratio,.wire=.12};
    for(int i=0;i<2;i++) {
        Drive *a=p->axes+i;
        a->q=a->rotor=a->datum;
        a->prev_q=a->prev_rotor=NAN;
    }
}
unsigned switches(const Plant *p) {
    return p->axes[0].low | (p->axes[1].low<<1) | (p->axes[0].high<<2) | (p->axes[1].high<<3) | (!p->bridge<<5);
}
// Sliding friction as a velocity projection. Static resistance can hold the last position.
static double friction(double v,double dv,double threshold,double kinetic) {
    if (v==0 && fabs(dv)<=threshold) return 0;
    double t=v+dv;
    return copysign(fmax(0,fabs(t)-kinetic),t);
}
static void drive(Drive *a,int bits,double dt,double power,double nib_drag) {
    int u=(bits&1)-((bits>>2)&1),v=((bits>>1)&1)-((bits>>3)&1);
    double k=a->ratio*PI/128, phase=k*(a->rotor-a->datum);
    // Field unwrapping is a diagnostic only: actual force follows winding currents.
    if(bits && bits!=a->field) {
        double angle=atan2(v,u);
        a->demand+=remainder(angle-a->demand,2*PI);
        a->field=bits;
        double error=fabs(a->demand-phase);
        if(error>a->phase_peak) a->phase_peak=error;
        if(error>=2*PI) a->slipped=1;
    }
    double rise=dt/.0004;
    a->amp[0]+=(u-a->amp[0])*rise;a->amp[1]+=(v-a->amp[1])*rise;
    // A held axis still integrates current, velocity, belt load and switches every tick.
    if (a->rotor!=a->prev_rotor) {
        a->prev_rotor=a->rotor;
        a->phase_cos=cos(phase); a->phase_sin=sin(phase);
        if(a->ea) a->runout=a->ecc*sin(2*PI*(a->rotor-a->datum)/32);
    }
    double force=2.254*power*(a->amp[1]*a->phase_cos-a->amp[0]*a->phase_sin);
    double gap=a->rotor-a->q;
    // Eccentricity is periodic in *shaft* position and zeroed at the datum.
    if(a->ea) gap+=a->runout;
    double coupling=0;
    a->tl=a->tr=a->pretension;
    if(fabs(gap)>a->lash) {
        double s=copysign(1,gap);
        double damping=.065*s*(a->w-a->v);
        double stretch=fabs(gap)-a->lash;
        if(!a->ea) coupling=s*fmax(0,42*stretch+damping);
        else {
            // Fixed drive, two translating clamps. Belt legs in parallel, each in
            // series with its end fixture; gearbox/tooth compliance in series with both.
            double left=a->left0+a->direction*a->q;
            double kl=1/((left+a->extra_l)/a->ea+1./180);
            double kr=1/((a->span-left+a->extra_r)/a->ea+1./180);
            double tight=s*a->direction<0 ? kl : kr;
            double loose=s*a->direction<0 ? kr : kl;
            double k=1/(1./65+1/(kl+kr));
            double delta=fmax(0,k*stretch+damping)/(kl+kr);
            // Tension-only branches. Once a side goes slack, solve the remaining
            // series spring again; log the event even if the pen still looks OK.
            if(delta*loose>a->pretension)
                delta=fmax(0,65*stretch+damping*65/k-a->pretension)/(65+tight);
            double hi=a->pretension+tight*delta,lo=fmax(0,a->pretension-loose*delta);
            a->t_min=fmin(a->t_min,lo);a->t_max=fmax(a->t_max,hi);
            a->radial_max=fmax(a->radial_max,hypot((hi+lo)*a->wrap_sin,(hi-lo)*a->wrap_cos));
            a->tl=s*a->direction<0 ? hi : lo;
            a->tr=s*a->direction<0 ? lo : hi;
            coupling=s*(hi-lo);
        }
    }
    if(a->station>0) {
        // Two bearing stations, two telescopic interfaces in series. Worst overlap
        // model: X yaw is resisted by both rails; Y pitch by one. Units N mm, rad.
        int x=a->direction>0;
        double moment=a->arm_l*a->tl+a->arm_r*a->tr;
        double spacing=(x ? 280 : 230)-.5*(a->q+(x?.5:2));
        a->tilt=4*moment/((x?2:1)*a->station*spacing*spacing);
        a->peak_tilt=fmax(a->peak_tilt,fabs(a->tilt));
    }
    a->w+=dt*1000/.23*(force-coupling-.145*a->w);
    a->rotor+=dt*a->w;
    if(a->q!=a->prev_q) {
        a->prev_q=a->q;
        a->resistance=a->drag*(1+.06*sin(a->q*.43)+.12*exp(-pow((a->q-.5*a->limit)/5,2)));
    }
    double st=a->resistance;
    if(a->q>18 && a->q<19) st+=a->obstruction;
    double scale=dt*1000/a->mass;
    double cable=a->wire*(2*a->q/a->limit-1);
    a->v=friction(a->v,scale*(coupling-cable-nib_drag-.017*a->v),scale*st,scale*.78*st);
    a->q+=dt*a->v;
    a->low=(a->q<=(a->low?.04:0));a->high=(a->q>=a->limit-(a->high?.04:0));
}
static void pressure(Plant *p,unsigned high,double x,double y) {
    double dt=p->dt;
    if (high && !p->high) p->pulse_start=p->time;
    if (!high && p->high) {
        p->us=(p->time-p->pulse_start)*1e6;
        double wanted=(p->us+5*sin(++p->edges*2.34)-1500)*.08;
        p->setpoint=clip(p->setpoint,wanted-.75,wanted+.75);
    }
    p->high=high;
    double jam=2*p->load_mu*26/22;
    // Two compliant contact fingers above the seat. The switch reads physical travel.
    double load=.2+fmax(0,p->force)+.02*fmax(0,-p->slide-2.40);
    double torque=jam<1 ? .006*load/(1-jam) : 1;
    p->torque_max=fmax(p->torque_max,torque);
    // Approximate torque-speed limit and a captive slot with 0.1 mm play each side.
    double rate=290*clip(1-torque/.030,0,1);
    p->angle+=dt*clip((p->setpoint-p->angle)/.034,-rate,rate);
    double pin=6*sin(p->angle*PI/180);
    p->slide=clip(p->slide,pin-.10,pin+.10);
    if(p->slide>=3.7 || p->slide<=-4.4) p->at_stop=1;
    p->slide=clip(p->slide,-4.4,3.7);
    p->bridge=p->slide<=(p->bridge ? -2.40 : -2.48);
    p->drop=support(x,y,p->force);
    p->height=p->wave*(.12*sin(x*2*PI/9)+.055*sin((x+y)*2*PI/1.7)) - p->drop;
    p->height+=p->pen_offset-p->axes[1].tilt*(-125+(y+20)*.25);
    double k=dt*1000/.012;
    double net=.16+.23*(p->slide-p->z)-p->force-.0038*p->vz;
    p->vz=friction(p->vz,k*net,k*.025,k*.025);
    p->z+=p->vz*dt;
    if (p->z>p->slide) {p->z=p->slide;p->vz=fmin(0,p->vz);}
    p->force=1.30*fmax(0,p->z+p->height);
    p->peak=fmax(p->force,p->peak);
    p->compression=fmax(p->compression,p->slide-p->z);
}
void integrate(Plant *p,unsigned gpio) {
    Drive *x=p->axes,*y=x+1;
    pressure(p,gpio>>8,x->q-1,y->q-18);
    double speed=sqrt(x->v*x->v+y->v*y->v+.03*.03);
    double friction=.35*p->force/speed;
    // 3 N/mm lateral tip compliance; deflection relaxes when sliding stops.
    p->dx+=p->dt/.013*(friction*x->v/3-p->dx);
    p->dy+=p->dt/.013*(friction*y->v/3-p->dy);
    drive(x,gpio&15,p->dt,p->strength,friction*x->v);
    drive(y,(gpio>>4)&15,p->dt,p->strength,friction*y->v);
    p->time+=p->dt;
}
