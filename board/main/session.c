#include <string.h>
#include "session.h"
#include "calibration.h"

enum { USB_BLOCK = 1024 };

static bool receive(Link *link, void *data, size_t size) {
    return link->transfer(link->fd,data,size,false);
}
static bool reply(Link *link, void *frame) {
    return link->transfer(link->fd,frame,HEADER,true);
}

bool read_header(Link *link, uint8_t header[HEADER]) {
    if (!link->usb) return receive(link,header,HEADER);
    // USB has no EOF between clients. Resynchronise after noise or a torn upload.
    size_t prefix=0;
    while (prefix<4) {
        uint8_t c;
        if (!receive(link,&c,1)) return false;
        if (prefix==2 ? (c=='P' || c=='C' || c=='W') : c=="IU_3"[prefix])
            header[prefix++]=c;
        else if (c=='I') { header[0]=c; prefix=1; }
        else prefix=0;
    }
    return receive(link,header+4,HEADER-4);
}

static bool usb_body(Link *link, uint8_t *job, uint32_t size, uint32_t id) {
    // Bound outstanding data below the USB driver's RX ring capacity.
    for (uint32_t offset=HEADER;offset<size;) {
        uint32_t n=size-offset>USB_BLOCK ? USB_BLOCK : size-offset;
        if (!receive(link,job+offset,n)) return false;
        offset+=n;
        uint32_t ack[]={0,id,offset,size};
        memcpy(ack,"IUD3",4);
        if (offset<size && !reply(link,ack)) return false;
    }
    return true;
}

bool receive_job(Link *link, const uint8_t header[HEADER], uint8_t *job, uint32_t recent, Controller *next) {
    uint16_t scale[]={X_STEPS_32MM,Y_STEPS_32MM,X_LOST_STEPS,Y_LOST_STEPS};
    if (link->usb || !memcmp(header,"IRP3",4) || !memcmp(header,"IRC3",4)) {
        if (header[2]!='P') memcpy(scale,header+4,sizeof(scale));
        if (scale[0]<3900 || scale[0]>4250 || scale[1]<3900 || scale[1]>4250 ||
            scale[2]>64 || scale[3]>64) return false;
        uint8_t response[HEADER];
        memcpy(response,link->usb ? "IUA3" : "IRA3",4);
        memcpy(response+4,scale,sizeof(scale));
        memcpy(response+12,header+12,4);
        if (!reply(link,response) || header[2]!=(link->usb ? 'W' : 'C')) return false;
        if (!receive(link,job,HEADER)) return false;
    } else memcpy(job,header,HEADER);
    uint32_t count=read32(job+8), id=read32(job+4);
    if (memcmp(job,"INK2",4) || count<2 || count>MAX_POINTS || !id || id==recent) return false;
    uint32_t size=HEADER+POINT_SIZE*count;
    if (link->usb) {
        if (id!=read32(header+12) || !usb_body(link,job,size,id)) return false;
    } else if (!receive(link,job+HEADER,size-HEADER)) return false;
    if (!load_job(next,job,size) || !set_scale(next,scale[0],scale[1]) ||
        !set_backlash(next,scale[2],scale[3]) || !check_span(next)) return false;
    if (link->usb) {
        // A complete uploaded packet alone must never arm motion.
        uint32_t ready[]={0,id,size,link->challenge()},start[4];
        memcpy(ready,"IUR3",4);
        if (!reply(link,ready) || !receive(link,start,HEADER)) return false;
        memcpy(ready,"IUG3",4);
        if (memcmp(start,ready,HEADER)) return false;
    }
    return true;
}
