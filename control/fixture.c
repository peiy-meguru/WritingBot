// Host-only connector fixture. No writes to hardware, no access to controller state.
#include "fixture.h"

int main(int argc, char **argv) {
    if (argc!=6) return 1;
    FILE *job=fopen(argv[1],"rb"), *log=fopen(argv[2],"w");
    if (!job || !log) return 1;
    static uint8_t frame[MAX_BYTES+1];
    size_t n=fread(frame,1,sizeof(frame),job);
    fclose(job);
    Controller machine;
    if (!load_job(&machine,frame,n)) return 2;
    if (!set_scale(&machine,atoi(argv[4]),atoi(argv[5]))) return 5;
    Fixture f={.x=17000,.y=13900,.ticks_mm=atof(argv[3])/32.};
    unsigned off=0,prev=0;
    fprintf(log,"time_us,outputs,inputs,x_count,y_count\n");
    for (unsigned i=0;i<HZ*600u;i++) {
        unsigned in=switches(&f),last=f.last;
        unsigned pins=tick(&machine,in,0);
        observe(&f,pins,i);
        if (last!=pins || in!=prev) fprintf(log,"%u,%u,%u,%d,%d\n",i*50,pins,in,f.x,f.y);
        prev=in;
        off=(pins&255) ? 0:off+1;
        if (off==HZ/2) return fclose(log)!=0;
    }
    return 4;
}
