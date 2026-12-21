// Binary pipes stand in for the USB driver. Each open handles one session.
#include "fixture.h"
#include "session.h"
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

static bool transfer(int fd, void *data, size_t length, bool sending) {
    (void)fd;
    if (sending) return fwrite(data,1,length,stdout)==length && !fflush(stdout);
    return fread(data,1,length,stdin)==length;
}
static uint32_t challenge(void) { return 0x763ac821; }

int main(int argc, char **argv) {
    (void)argv;
#ifdef _WIN32
    _setmode(_fileno(stdin),_O_BINARY);
    _setmode(_fileno(stdout),_O_BINARY);
#endif
    Link link={.usb=argc==1,.transfer=transfer,.challenge=challenge};
    static uint8_t job[MAX_BYTES];
    uint8_t header[HEADER];
    Controller c;
    if (!read_header(&link,header) || !receive_job(&link,header,job,0,&c)) return 0;
    Fixture f={.x=17000,.y=13900,.ticks_mm=128};
    for (;;) {
        int cmd=getchar();
        if (cmd==EOF) return 2; // Accepted a job, then lost the client.
        if (cmd=='p' || cmd=='r') c.hold=cmd=='p';
        for (unsigned i=0; i<HZ*10 && c.state<DONE; i++) {
            unsigned pins=tick(&c,switches(&f),cmd=='!' ? CANCELLED : 0);
            observe(&f,pins,c.clock);
        }
        bool paused=c.held && !c.lift_ticks;
        uint32_t ack[]={0x314b4341,read32(job+4),c.index,c.state | (c.error<<8) | (paused<<16)};
        if (!transfer(0,ack,sizeof(ack),true)) return 3;
        if (c.state>=DONE) return 0;
    }
}
