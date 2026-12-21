#pragma once
// Physical units: kg, mm, s, N. This module has no access to the command packet or planner.
typedef struct {
    double q,v,rotor,w,datum,amp[2],demand,phase_peak,limit,drag,lash,mass,wire,ratio,obstruction;
    double ea,pretension,span,left0,direction,ecc,extra_l,extra_r,half_wrap,t_min,t_max,radial_max;
    double tl,tr,arm_l,arm_r,station,tilt,peak_tilt;
    // Exact memoization: the other arguments are constants for the entire run.
    double wrap_sin,wrap_cos,prev_rotor,phase_sin,phase_cos,runout,prev_q,resistance;
    int single,field,low,high,slipped;
} Drive;
typedef struct {
    Drive axes[2];
    double time,dt,strength,wave,angle,setpoint,slide,z,vz,force,height,drop,peak;
    double pen_offset,dx,dy,torque_max,load_mu,pulse_start,us,compression;
    unsigned high,edges,at_stop,bridge;
} Plant;
int load_support(const char *name);
void init(Plant *p,double ratio,double drag_x,double strength,double wave,double mu,double ppm);
unsigned switches(const Plant *p);
void integrate(Plant *p,unsigned gpio);
