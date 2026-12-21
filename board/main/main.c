#include <string.h>
#include <stdio.h>
#include "driver/gpio.h"
#include "driver/gptimer.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "esp_event.h"
#include "esp_wifi.h"
#include "nvs_flash.h"
#include "lwip/sockets.h"
#include "motion.h"
#include "session.h"
#include "driver/usb_serial_jtag.h"
#include "freertos/semphr.h"

#if CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG || CONFIG_ESP_CONSOLE_SECONDARY_USB_SERIAL_JTAG
#error "Select UART0 and disable the secondary console: USB carries binary jobs"
#endif

static SemaphoreHandle_t owner;

static const int outputs[]={4,5,6,7,15,16,17,18,9}, inputs[]={10,11,12,13,14,8};
static uint8_t job[MAX_BYTES];
static Controller machine;
static portMUX_TYPE lock=portMUX_INITIALIZER_UNLOCKED;
static bool active;
static uint8_t halt;
static uint32_t last;
static uint16_t previous;

static bool timer_alarm(gptimer_handle_t timer,const gptimer_alarm_event_data_t *e,void *user) {
    uint32_t now=(uint32_t)esp_timer_get_time();
    uint8_t in=0;
    for (int i=0;i<6;i++) in|=gpio_get_level(inputs[i])<<i;
    portENTER_CRITICAL_ISR(&lock);
    uint32_t dt=now-last;
    last=now;
    if (active && (dt>90 || dt<10)) halt=TIMING;
    uint16_t out=tick(&machine,in,halt);
    if (machine.state>=DONE) active=false;
    for (int i=0;i<9;i++) if ((out^previous)&(1<<i)) gpio_set_level(outputs[i],(out>>i)&1);
    previous=out;
    portEXIT_CRITICAL_ISR(&lock);
    return false;
}
static void pins(void) {
    gpio_config_t o={.pin_bit_mask=0x782f0,.mode=GPIO_MODE_OUTPUT};
    gpio_config_t i={.pin_bit_mask=0x7d00,.mode=GPIO_MODE_INPUT,.pull_up_en=GPIO_PULLUP_ENABLE};
    ESP_ERROR_CHECK(gpio_config(&o)); ESP_ERROR_CHECK(gpio_config(&i));
    machine.pwm_width=21;
    gptimer_handle_t t;
    gptimer_config_t cfg={.clk_src=GPTIMER_CLK_SRC_DEFAULT,.direction=GPTIMER_COUNT_UP,.resolution_hz=1000000,.intr_priority=3};
    gptimer_event_callbacks_t cb={.on_alarm=timer_alarm};
    gptimer_alarm_config_t alarm={.alarm_count=50,.flags.auto_reload_on_alarm=true};
    ESP_ERROR_CHECK(gptimer_new_timer(&cfg,&t));
    ESP_ERROR_CHECK(gptimer_register_event_callbacks(t,&cb,NULL));
    ESP_ERROR_CHECK(gptimer_set_alarm_action(t,&alarm));
    ESP_ERROR_CHECK(gptimer_enable(t)); ESP_ERROR_CHECK(gptimer_start(t));
}
static bool transfer(int fd,void *data,size_t n,bool sending) {
    uint8_t *p=data;
    while(n>0) {
        int k;
        if (fd<0) {
            TickType_t timeout=pdMS_TO_TICKS(2000);
            k=sending ? usb_serial_jtag_write_bytes(p,n,timeout) : usb_serial_jtag_read_bytes(p,n,timeout);
        } else k=sending ? send(fd,p,n,0) : recv(fd,p,n,0);
        if (k<=0) return false;
        p+=k; n-=k;
    }
    return true;
}
static void run_job(Link *link, const uint8_t *header) {
    Controller next;
    static uint32_t recent;
    if (!receive_job(link,header,job,recent,&next)) return;
    int fd=link->fd;
    uint32_t id=read32(job+4);
    portENTER_CRITICAL(&lock);
    machine=next; active=true; halt=0; recent=id;
    portEXIT_CRITICAL(&lock);
    for (;;) {
        uint8_t cmd;
        if (!transfer(fd,&cmd,1,false) || (cmd!='?' && cmd!='!' && cmd!='p' && cmd!='r')) break;
        portENTER_CRITICAL(&lock);
        if (cmd=='!') halt=CANCELLED;
        if (cmd=='p' || cmd=='r') machine.hold=(cmd=='p');
        bool paused=machine.hold && machine.held && !machine.lift_ticks;
        uint32_t ack[]={0x314b4341,id,machine.index,machine.state | (machine.error<<8) | (paused<<16)};
        portEXIT_CRITICAL(&lock);
        if (!transfer(fd,ack,sizeof(ack),true) || (ack[3]&255)>=DONE) break;
    }
    portENTER_CRITICAL(&lock);
    if (active && !halt) halt=LINK_LOST;
    portEXIT_CRITICAL(&lock);
    // Never reuse the packet buffer until the ISR has left the job.
    while (true) {
        portENTER_CRITICAL(&lock);
        bool busy=active;
        portEXIT_CRITICAL(&lock);
        if (!busy) break;
        vTaskDelay(1);
    }
}
static void session(int fd) {
    Link link={.fd=fd,.usb=fd<0,.transfer=transfer,.challenge=esp_random};
    uint8_t header[HEADER];
    if (!read_header(&link,header) || !xSemaphoreTake(owner,0)) return;
    run_job(&link,header);
    xSemaphoreGive(owner);
}
static void usb_worker(void *arg) {
    for (;;) session(-1);
}
void app_main(void) {
    pins();
    owner=xSemaphoreCreateMutex();
    if (!owner) abort();
    usb_serial_jtag_driver_config_t usb={.rx_buffer_size=4096,.tx_buffer_size=512};
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&usb));
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_ap();
    wifi_init_config_t init=WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_AP));
    wifi_config_t ap={.ap={.ssid="InkRail-S3",.authmode=WIFI_AUTH_WPA2_PSK,.max_connection=1,.channel=6}};
    uint8_t rnd[10]; esp_fill_random(rnd,sizeof(rnd));
    for(int i=0;i<10;i++) snprintf((char*)ap.ap.password+2*i,3,"%02x",rnd[i]);
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP,&ap));
    ESP_ERROR_CHECK(esp_wifi_start());
    if (xTaskCreate(usb_worker,"ink_usb",4096,NULL,5,NULL)!=pdPASS) abort();
    printf("InkRail-S3 local pairing: %s\n",(char*)ap.ap.password);
    int s=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);
    struct sockaddr_in a={.sin_family=AF_INET,.sin_port=htons(9231),.sin_addr.s_addr=htonl(INADDR_ANY)};
    if (s<0 || bind(s,(struct sockaddr*)&a,sizeof(a)) || listen(s,1)) abort();
    while (true) {
        int fd=accept(s,NULL,NULL);
        if (fd<0) { vTaskDelay(10); continue; }
        struct timeval tv={.tv_sec=2};
        setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof(tv));
        setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&tv,sizeof(tv));
        session(fd); close(fd);
    }
}
