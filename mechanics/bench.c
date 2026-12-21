// Observer and connector only. Neither the plant nor the switch model reads the controller.
#include "../control/motion.h"
#include "plant.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// Ephemeral, same executable only. No command bytes or process pointers in the snapshot.
typedef struct {
    Controller controller;
    Plant plant;
    unsigned previous, old, mask;
} Origin;
int main(int argc,char **argv) {
    if ((argc!=19 && argc!=31 && argc!=33 && argc!=34) || !load_support(argv[1])) return 1;
    int binary=argc>=33, resume=binary && !strcmp(argv[31],"resume"),
        capture=binary && !strcmp(argv[31],"capture");
    const char *mode=resume?"ab":binary?"wb":"w";
    FILE *job=fopen(argv[2],"rb"), *trace=fopen(argv[3],mode), *edges=fopen(argv[4],mode);
    if(!job || !trace || !edges) return 2;
    static uint8_t packet[MAX_BYTES+1];
    size_t n=fread(packet,1,sizeof packet,job);fclose(job);
    Controller c;
    if(!load_job(&c,packet,n) || !set_scale(&c,atoi(argv[6]),atoi(argv[6])) ||
       !set_backlash(&c,atoi(argv[7]),atoi(argv[8]))) return 3;
    if(atoi(argv[18]) && !check_span(&c)) return 3;
    Plant p;
    init(&p,atof(argv[5]),atof(argv[9]),atof(argv[10]),atof(argv[11]),atof(argv[12]),atof(argv[13]));
    if(argc>=31) for(int i=0;i<2;i++) {
        Drive *a=p.axes+i;
        a->ea=atof(argv[19]);a->pretension=atof(argv[20]);a->ecc=atof(argv[21]);a->extra_l=atof(argv[22]);
        a->extra_r=atof(argv[23]);a->half_wrap=atof(argv[24]);a->station=atof(argv[25]);p.pen_offset=atof(argv[26]);
        a->arm_l=atof(argv[27+2*i]);a->arm_r=atof(argv[28+2*i]);
        a->wrap_sin=sin(a->half_wrap); a->wrap_cos=cos(a->half_wrap);
        a->single=a->extra_l!=a->extra_r;
        if(a->ea<=0 || a->pretension<=0 || a->ecc<0 || a->extra_l<0 || a->extra_r<0 || a->station<=0) return 6;
        a->t_min=a->t_max=a->pretension;
        a->span=i?350:400;a->left0=i?298:50.5;a->direction=i?-1:1;
        if(a->single) {a->span-=40;a->left0-=20;}
        a->mass+=i?.035:.025;
        a->drag+=a->single?.04:.06; // idlers and reverse bends, estimated resistance
    }
    int steps=atoi(argv[15]);
    if (steps<1 || steps>8) return 5;
    p.dt/=steps;
    p.axes[0].obstruction=atof(argv[16]);
    int contact_fault=atoi(argv[17]);
    unsigned off=0,halt=0,previous=0,old=0,mask=0;
    double abort_at=atof(argv[14]);
    FILE *marks=NULL;
    if (argc==34) {
        if (!resume || !(marks=fopen(argv[33],"ab"))) return 7;
    }
    if (resume) {
        FILE *file=fopen(argv[32],"rb");
        Origin start;
        if (!file || fread(&start,sizeof start,1,file)!=1 || fclose(file)) return 7;
        if (start.controller.state!=MOVE || start.controller.index>c.count || (!marks && start.controller.index) || start.controller.remaining) return 7;
        start.controller.packet=packet;
        start.controller.count=c.count;
        c=start.controller; p=start.plant;
        previous=start.previous; old=start.old; mask=start.mask;
    }
    if (!binary) {
        fprintf(trace,"t,x,y,tip_x,tip_y,force,clear,us,angle,slide,drop,vx,vy,index,state\n");
        fprintf(edges,"tick,pins,switches\n");
    }
    // The host may suspend wall time at a lifted pen without changing any
    // simulated ticks, pin edges or observer samples.
    int interactive=binary && !strcmp(argv[31],"player");
    const unsigned resumed=c.index;
    unsigned next_mark=resumed+16;
    for(unsigned i=c.clock;i<3601u*HZ;i++) {
        if (capture && c.state==MOVE) {
            // Tick has not read the first segment yet. Include every prior observer sample.
            FILE *file=fopen(argv[32],"wb");
            c.packet=NULL; c.count=0;
            Origin start={c,p,previous,old,mask};
            if (!file || fwrite(&start,sizeof start,1,file)!=1 || fclose(file)) return 7;
            return fclose(trace) || fclose(edges) ? 7 : 0;
        }
        // Record the state *before* the first read of the next waypoint.
        // Never snapshot a pressure transition that used a later instruction.
        if (marks && c.index==next_mark && c.state==MOVE && !c.remaining) {
            Origin mark={c,p,previous,old,mask};
            mark.controller.packet=NULL; mark.controller.count=0;
            long rows=ftell(trace), events=ftell(edges);
            uint32_t meta[]={c.index,(uint32_t)rows,(uint32_t)events,sizeof mark};
            if (rows<0 || events<0 || fwrite(meta,sizeof meta,1,marks)!=1 ||
                fwrite(&mark,sizeof mark,1,marks)!=1) return 7;
            next_mark+=16;
        }
        if (interactive && c.state==MOVE && !c.down && !c.remaining && c.index<c.count &&
            c.packet[HEADER+c.index*POINT_SIZE+4]) {
            if (fflush(trace) || puts("@")<0 || fflush(stdout) || getchar()!='+') return 7;
        }
        unsigned sw=switches(&p);
        if(contact_fault==1) sw|=Z_OPEN;
        if(contact_fault==2) sw&=~Z_OPEN;
        if(abort_at>0 && p.time>=abort_at) sw|=ESTOP;
        if(abort_at<0 && p.time>=-abort_at) halt=LINK_LOST;
        unsigned pins=tick(&c,sw,halt);
        if(pins!=previous || sw!=old) {
            if (binary) {
                uint32_t event[]={i,pins,sw};
                if(fwrite(event,sizeof event,1,edges)!=1) return 7;
            } else fprintf(edges,"%u,%u,%u\n",i,pins,sw);
        }
        previous=pins;old=sw;mask|=sw;
        for(int sub=0;sub<steps;sub++) integrate(&p,pins);
        double x=p.axes[0].q-1,y=p.axes[1].q-18;
        if(i%80==0 || (c.state>=DONE && !off)) {
            if (binary) {
                double row[]={p.time,x,y,x-p.dx+(y-105)*p.axes[0].tilt,y-p.dy+40.9*p.axes[1].tilt,
                    p.force,-p.z-p.height,p.us,p.angle,p.slide,p.drop,p.axes[0].v,p.axes[1].v,c.index,c.state};
                if(fwrite(row,sizeof row,1,trace)!=1) return 7;
            } else fprintf(trace,"%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.2f,%.4f,%.5f,%.6f,%.4f,%.4f,%u,%u\n",
                p.time,x,y,x-p.dx+(y-105)*p.axes[0].tilt,y-p.dy+40.9*p.axes[1].tilt,p.force,-p.z-p.height,p.us,p.angle,p.slide,p.drop,
                p.axes[0].v,p.axes[1].v,c.index,c.state);
        }
        if(c.state>=DONE && ++off>HZ/2+10) break;
    }
    if(marks && fclose(marks)) return 7;
    if(fclose(trace) || fclose(edges) || capture) return 7;
    printf("{");
    if(marks) printf("\"resumed\":%u,",resumed);
    printf("\"state\":%u,\"error\":%u,\"switch_mask\":%u,\"t_s\":%.5f,\"slip\":[%d,%d],"
           "\"span_error_steps\":[%d,%d],\"return_counts\":[%d,%d],\"max_phase_rad\":[%.4f,%.4f],\"max_force_N\":%.6f,\"max_spring_mm\":%.5f,"
           "\"max_torque_Nm\":%.5f,\"hard_stop\":%u,\"final_clear_mm\":%.5f,"
           "\"min_tension_N\":[%.5f,%.5f],\"peak_tension_N\":[%.5f,%.5f],\"shaft_N\":[%.5f,%.5f],\"tilt_mrad\":[%.5f,%.5f]}\n",
           c.state,c.error,mask,p.time,p.axes[0].slipped,p.axes[1].slipped,
           c.span_error[0],c.span_error[1],c.x,c.y,p.axes[0].phase_peak,p.axes[1].phase_peak,p.peak,p.compression,p.torque_max,p.at_stop,-p.z-p.height,
           p.axes[0].t_min,p.axes[1].t_min,p.axes[0].t_max,p.axes[1].t_max,p.axes[0].radial_max,p.axes[1].radial_max,1000*p.axes[0].peak_tilt,1000*p.axes[1].peak_tilt);
    return c.state<DONE ? 4 : 0;
}
