// SPDX-License-Identifier: MIT
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <time.h>
#include <sys/time.h>
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "driver/gpio.h"
#include "driver/rmt_tx.h"
#include "driver/uart.h"
#include "esp_attr.h"
#include "esp_crt_bundle.h"
#include "esp_event.h"
#include "esp_http_client.h"
#include "esp_mac.h"
#include "esp_netif.h"
#include "esp_random.h"
#include "esp_sntp.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "protocomm_ble.h"
#include "protocomm_security.h"
#include "wifi_provisioning/manager.h"
#include "wifi_provisioning/scheme_ble.h"
#include "cJSON.h"
#include "protocol.h"
#include "button.h"
#include "pairing.h"
#include "lan.h"
#include "region.h"
#include "user_light.h"

#define UART_PORT UART_NUM_0
typedef struct {
    char ssid[33], password[64], secret[65], ticket[13];
    int pin, ceiling, seconds;
    bool us;
} settings_t;
static settings_t cfg;
static nvs_handle_t storage;
static SemaphoreHandle_t guard;
static rmt_channel_handle_t tx;
static rmt_encoder_handle_t encoder;
static char boot[17], last_id[33];
static int version, revision;
static signal_choice_t selected=SIGNAL_DEFAULT_CHOICE;
static uint8_t peak_grb[3];
static uint32_t frame_rgb;
static int64_t animation_start_us;
static esp_timer_handle_t animation_timer;
static bool lit, failed, connected;
/* 只记录本次通电期间的按键熄灯。selected 持有原色及模式，不缓存呼吸的瞬时帧。 */
static bool hidden_by_button;
static int64_t until_ms;
static uint32_t light_generation;
static signal_intro_t intro;
static int64_t intro_start_ms;
static volatile bool wifi_ready;
static int64_t now_ms(void) { return esp_timer_get_time()/1000; }

/* 配网与云任务分开启动，避免 BLE 跟 TLS 同时占用内存。软件复位只消费一次标记。 */
static __NOINIT_ATTR volatile uint32_t next_boot;
static signal_pair_t pairing;
static settings_t original, candidate;
static bool provisioning, rejoin, secure, holding_pair;
static char ble_name[10];
static int64_t retry_until, restart_at;
static volatile bool wifi_disconnected;

static bool save(const settings_t *s) {
    return nvs_set_blob(storage,"config",s,sizeof(*s))==ESP_OK && nvs_commit(storage)==ESP_OK;
}

static signal_region_t route;
static int64_t route_deadline;

static bool save_route(const signal_region_t *next) {
    return nvs_set_blob(storage,"region-v1",next,sizeof(*next))==ESP_OK && nvs_commit(storage)==ESP_OK;
}

static void read_route(void) {
    size_t size=sizeof(route);
    if (!cfg.secret[0] || cfg.ticket[0] || nvs_get_blob(storage,"region-v1",&route,&size)!=ESP_OK ||
        size!=sizeof(route) || !signal_region_valid(&route)) {
        route=signal_region_initial(cfg.us);
        return;
    }
    if (signal_region_timeout(&route,0,0)) save_route(&route);
    cfg.us=route.current_us;
}

/* 首轮维持九字段上报，等已绑定的服务端声明支持新协议后再发送扩展字段。 */
typedef struct {
    char code[37], binding[33];
    bool regional;
} peer_t;

static void learn_peer(peer_t *peer,const char *code,const char *binding,bool regional) {
    if (!signal_valid_binding(code,binding)) {
        *peer=(peer_t){0};
        return;
    }
    strcpy(peer->code,code);
    strcpy(peer->binding,binding);
    peer->regional=regional;
}

/* 首次配对密钥与单次轮询编号均由板端生成，调用时 Wi-Fi 或蓝牙已启动。 */
static void random_hex(char *out,size_t count) {
    uint8_t random[32];
    static const char digits[]="0123456789abcdef";
    assert(count<=sizeof(random));
    esp_fill_random(random,count);
    for (size_t i=0;i<count;i++) {
        out[2*i]=digits[random[i]>>4];
        out[2*i+1]=digits[random[i]&15];
    }
    out[count*2]=0;
}

static bool transmit_frame(const uint8_t grb[3]) {
    if (!tx) return false;
    static rmt_symbol_word_t symbols[25];
    for (unsigned i=0; i<3; ++i) {
        uint8_t v=grb[i];
        for (unsigned b=0; b<8; ++b) {
            bool one=(v & (0x80u>>b))!=0;
            symbols[8*i+b]=(rmt_symbol_word_t){.level0=1,.duration0=one?14:7,.level1=0,.duration1=one?11:18};
        }
    }
    symbols[24]=(rmt_symbol_word_t){.level0=0,.duration0=6100,.level1=0,.duration1=1};
    rmt_transmit_config_t params={.loop_count=0};
    if (rmt_transmit(tx,encoder,symbols,sizeof(symbols),&params)!=ESP_OK || rmt_tx_wait_all_done(tx,100)!=ESP_OK)
        return false;
    frame_rgb=signal_frame_rgb(grb);
    return true;
}

/* 指示灯不改变逻辑开关、用户的颜色、自动熄灭计时或命令回执。 */
static bool indicator_frame(uint32_t rgb) {
    if (frame_rgb==rgb) return true;
    const uint8_t grb[3]={rgb>>8,rgb>>16,rgb};
    return transmit_frame(grb);
}

static bool intro_tick(int64_t now) {
    uint32_t rgb=signal_intro_frame(intro,now-intro_start_ms);
    if (!indicator_frame(rgb)) return false;
    if (!rgb) intro=INTRO_OFF;
    return true;
}

static void dismiss_intro(void) {
    if (indicator_frame(0)) intro=INTRO_OFF;
}

static void animation_tick(int64_t now) {
    if (!lit || selected.effect!=SIGNAL_BREATHE || restart_at || holding_pair) return;
    uint8_t frame[3];
    signal_breathe(peak_grb,now-animation_start_us,frame);
    if (signal_frame_rgb(frame)!=frame_rgb && !transmit_frame(frame)) {
        failed=true;
        esp_timer_stop(animation_timer);
    }
}

/* 定时回调不等待外设。任务繁忙时合并积压的通知，只发送此刻需要的帧。 */
static void animation_notify(void *task) { xTaskNotifyGive((TaskHandle_t)task); }

static void animation_worker(void *unused) {
    for (;;) {
        ulTaskNotifyTake(pdTRUE,portMAX_DELAY);
        if (xSemaphoreTake(guard,0)) {
            animation_tick(esp_timer_get_time());
            xSemaphoreGive(guard);
        }
    }
}

static void prepare_animation(void) {
    TaskHandle_t task;
    if (xTaskCreate(animation_worker,"sg_frame",3072,NULL,3,&task)!=pdPASS) return;
    const esp_timer_create_args_t params={.callback=animation_notify,.arg=task,
        .name="sg_breathe",.skip_unhandled_events=true};
    if (esp_timer_create(&params,&animation_timer)!=ESP_OK) vTaskDelete(task);
}

static bool apply_color(int rgb,signal_effect_t effect) {
    signal_choice_t next=signal_choice(selected,rgb,effect);
    int color=rgb?(int)(user_light((uint32_t)next.rgb)&0xffffffu):0;
    bool animate=color && next.effect==SIGNAL_BREATHE;
    bool running=animation_timer && esp_timer_is_active(animation_timer);
    if (animate && !running &&
        (!animation_timer || esp_timer_start_periodic(animation_timer,SIGNAL_FRAME_US)!=ESP_OK)) return false;
    uint8_t peak[3];
    signal_grb(color,signal_ceiling(next.effect,cfg.ceiling),peak);
    if (!transmit_frame(peak)) {
        if (animate && !running) esp_timer_stop(animation_timer);
        return false;
    }
    if (!animate && running) esp_timer_stop(animation_timer);
    selected=next;
    if (animate) {
        memcpy(peak_grb,peak,sizeof(peak_grb));
        animation_start_us=esp_timer_get_time();
    }
    ++light_generation;
    lit=color!=0;
    until_ms=lit && cfg.seconds?now_ms()+1000LL*cfg.seconds:0;
    return true;
}

static bool show(int rgb) { return apply_color(rgb,SIGNAL_LEGACY); }

/* 真实指令（包括关灯）接管后不再恢复启动提示。普通配置同步不打断提示。 */
static bool user_color(int rgb,signal_effect_t effect) {
    if (!apply_color(rgb,effect)) return false;
    hidden_by_button=false;
    intro=INTRO_OFF;
    return true;
}

static void reminder_tick(bool tap,int64_t now) {
    signal_light_action_t action=signal_light_action(lit,hidden_by_button,tap,until_ms && now>=until_ms);
    if (action==SIGNAL_KEEP) return;
    // 开关复用现有输出路径。成功后才更新开关状态，保留 last_id 防止重复执行。
    if (!show(action==SIGNAL_RECALL?-1:0)) return;
    hidden_by_button=action==SIGNAL_HIDE && cfg.secret[0] && !cfg.ticket[0] && intro==INTRO_OFF;
    ++revision;
}

static bool output(int pin, int ceiling, int seconds) {
    if (!signal_limits(pin,ceiling,seconds)) return false;
    bool changed=cfg.pin!=pin || cfg.ceiling!=ceiling || cfg.seconds!=seconds;
    if (tx && !changed) return true;
    bool restore=lit;
    int64_t old_until=until_ms;
    if (tx && pin!=cfg.pin) {
        if (!show(0)) return false;
        ESP_ERROR_CHECK(rmt_disable(tx));
        ESP_ERROR_CHECK(rmt_del_channel(tx));
        tx=NULL;
        gpio_reset_pin(cfg.pin);
    }
    if (!tx) {
        rmt_tx_channel_config_t channel={.gpio_num=pin,.clk_src=RMT_CLK_SRC_DEFAULT,
            .resolution_hz=20000000,.mem_block_symbols=48,.trans_queue_depth=1};
        if (rmt_new_tx_channel(&channel,&tx)!=ESP_OK) return false;
        ESP_ERROR_CHECK(rmt_enable(tx));
    }
    cfg.pin=pin; cfg.ceiling=ceiling; cfg.seconds=seconds;
    if (!restore && intro!=INTRO_OFF) return intro_tick(now_ms());
    if (!show(restore?-1:0)) return false;
    if (restore && old_until && until_ms && old_until<until_ms) until_ms=old_until;
    return true;
}

/* 云命令和局域网命令都在同一把锁下执行，直接回读本次写入的状态。 */
static signal_result_t local_request(const signal_command_t *command,signal_snapshot_t *result) {
    if (!xSemaphoreTake(guard,pdMS_TO_TICKS(600))) return SIGNAL_UNAVAILABLE;
    signal_result_t status=SIGNAL_UNAVAILABLE;
    if (restart_at || !tx || !signal_lan_ready() || cfg.ticket[0]) goto done;
    if (command) {
        if (!signal_accept_command(command,boot,revision,last_id)) {
            status=SIGNAL_CONFLICT;
            goto done;
        }
        failed=!user_color(command->rgb,command->effect);
        memcpy(last_id,command->id,sizeof(last_id));
        ++revision;
    }
    *result=(signal_snapshot_t){.revision=revision,.rgb=lit?selected.rgb:0,
        .ceiling=signal_ceiling(selected.effect,cfg.ceiling),.effect=selected.effect,
        .frame_rgb=frame_rgb,.uptime_ms=now_ms(),.failed=failed};
    memcpy(result->boot,boot,sizeof(boot));
    memcpy(result->last,last_id,sizeof(last_id));
    status=SIGNAL_OK;
done:
    xSemaphoreGive(guard);
    return status;
}

static const char *strval(cJSON *obj,const char *key) {
    const char *s=cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(obj,key));
    return s?s:"";
}
static int number(cJSON *obj,const char *key,int fallback) {
    cJSON *n=cJSON_GetObjectItemCaseSensitive(obj,key);
    return cJSON_IsNumber(n) && n->valuedouble==n->valueint?n->valueint:fallback;
}
static void wifi_event(void *arg,esp_event_base_t base,int32_t event,void *data) {
    if (base==IP_EVENT && event==IP_EVENT_STA_GOT_IP) wifi_ready=true;
    else if (base==WIFI_EVENT && event==WIFI_EVENT_STA_DISCONNECTED) {
        wifi_ready=false;
        wifi_disconnected=true;
    }
}

static void init_wifi(void) {
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    wifi_init_config_t init=WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_DISCONNECTED,wifi_event,NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT,IP_EVENT_STA_GOT_IP,wifi_event,NULL));
}

static esp_err_t apply_wifi(const settings_t *s) {
    wifi_config_t sta={0};
    memcpy(sta.sta.ssid,s->ssid,strlen(s->ssid));
    memcpy(sta.sta.password,s->password,strlen(s->password));
    sta.sta.scan_method=WIFI_ALL_CHANNEL_SCAN;
    sta.sta.threshold.authmode=WIFI_AUTH_WPA2_PSK;
    sta.sta.pmf_cfg.capable=true;
    esp_err_t rc=esp_wifi_set_storage(WIFI_STORAGE_RAM);
    if (rc==ESP_OK) rc=esp_wifi_set_config(WIFI_IF_STA,&sta);
    return rc;
}

static void set_wifi(void) {
    init_wifi();
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(apply_wifi(&cfg));
    ESP_ERROR_CHECK(esp_wifi_start());
    esp_sntp_setoperatingmode(SNTP_OPMODE_POLL);
    esp_sntp_setservername(0,cfg.us?"time.google.com":"ntp.aliyun.com");
#if CONFIG_LWIP_SNTP_MAX_SERVERS > 1
    esp_sntp_setservername(1,"pool.ntp.org");
#endif
    esp_sntp_init();
}

typedef struct { char bytes[1536]; size_t len; bool overflow; } response_t;
static esp_err_t receive(esp_http_client_event_t *e) {
    if (e->event_id==HTTP_EVENT_ON_DATA) {
        response_t *r=e->user_data;
        if (e->data_len<0 || e->data_len>=sizeof(r->bytes)-r->len) {r->overflow=true;return ESP_FAIL;}
        memcpy(r->bytes+r->len,e->data,e->data_len);
        r->len+=e->data_len;
    }
    return ESP_OK;
}

/* 每个响应都带配置。只在输出通道就绪且本机已保存时确认版本。 */
static int consume(cJSON *p,int64_t elapsed,int sent_revision) {
    int pin=number(p,"pin",-1), cap=number(p,"ceiling",0), sec=number(p,"seconds",-1), v=number(p,"version",0);
    if (v<1 || !signal_limits(pin,cap,sec)) return -1;
    if (v!=version) {
        bool persist=version==0 || cfg.ticket[0] || cfg.pin!=pin || cfg.ceiling!=cap || cfg.seconds!=sec;
        if (!output(pin,cap,sec)) return -1;
        if (persist) {
            settings_t next=cfg;
            memset(next.ticket,0,sizeof(next.ticket));
            if (!save(&next)) {version=0;return -1;}
            cfg=next;
        }
        version=v;
    }
    connected=true;
    /* 在途时发生局域网指令、短按或定时熄灯，立即回报新状态，旧云命令不覆盖。 */
    if (revision!=sent_revision) return 1;
    cJSON *cmd=cJSON_GetObjectItemCaseSensitive(p,"command");
    if (!cJSON_IsObject(cmd)) return 0;
    const char *id=strval(cmd,"id");
    int rgb=number(cmd,"rgb",-2), ttl=number(cmd,"validForMs",0);
    if (!signal_hex(id,32) || !strcmp(id,last_id) || elapsed>=ttl || ttl>60000 || rgb< -1 || rgb>0xffffff) return 0;
    signal_effect_t effect;
    if (!signal_parse_effect(cmd,rgb,&effect)) return 0;
    failed=!user_color(rgb,effect);
    memcpy(last_id,id,sizeof(last_id)); ++revision;
    return 1;
}

static void cloud(void *unused) {
    set_wifi();
    signal_lan_start(storage,cfg.secret,local_request);
    response_t reply;
    esp_http_client_config_t http={
        .url=signal_region_url(cfg.us),
        .crt_bundle_attach=esp_crt_bundle_attach,.timeout_ms=6000,.disable_auto_redirect=true,
        .method=HTTP_METHOD_POST,.event_handler=receive,.user_data=&reply,.keep_alive_enable=true
    };
    esp_http_client_handle_t client=esp_http_client_init(&http);
    if (!client) {vTaskDelete(NULL);return;}
    char header[92];
    snprintf(header,sizeof(header),"Bearer ls_signal_%s",cfg.secret);
    bool client_us=cfg.us;
    peer_t peer={0};
    int delay=2000;
    for (;;) {
        if (signal_region_timeout(&route,route_deadline,now_ms())) save_route(&route);
        if (!wifi_ready) {
            esp_wifi_connect();
            vTaskDelay(pdMS_TO_TICKS(3000));
            continue;
        }
        if (time(NULL)<1735689600) {vTaskDelay(pdMS_TO_TICKS(1000));continue;}
        bool trial=route.state==REGION_TRYING;
        bool us=signal_region_us(&route);
        if (us!=client_us) {
            esp_http_client_close(client);
            if (esp_http_client_set_url(client,signal_region_url(us))!=ESP_OK) {
                vTaskDelay(pdMS_TO_TICKS(1000));
                continue;
            }
            client_us=us;
        }
        if (esp_http_client_set_header(client,"Authorization",header)!=ESP_OK ||
            esp_http_client_set_header(client,"Content-Type","application/json")!=ESP_OK) {
            vTaskDelay(pdMS_TO_TICKS(1000));
            continue;
        }
        char body[768],extra[208]={0},poll[33]={0};
        if (peer.regional) {
            random_hex(poll,16);
            if (!signal_region_report(&route,poll,extra,sizeof(extra))) {
                vTaskDelay(pdMS_TO_TICKS(1000));
                continue;
            }
        }
        xSemaphoreTake(guard,portMAX_DELAY);
        int sent_revision=revision;
        int n=snprintf(body,sizeof(body),
            "{\"chip\":\"%s\",\"ticket\":\"%s\",\"bootID\":\"%s\",\"revision\":%d,\"lastID\":\"%s\",\"failed\":%s,\"on\":%s,\"appliedVersion\":%d,\"firmwareVersion\":\"" FW_VERSION "\"%s%s}",
            SIGNAL_CHIP,cfg.ticket,boot,revision,last_id,failed?"true":"false",lit?"true":"false",version,
            peer.code[0]?signal_lan_report():"",extra);
        xSemaphoreGive(guard);
        if (n<=0 || n>=sizeof(body)) {vTaskDelay(pdMS_TO_TICKS(2000));continue;}
        reply=(response_t){0};
        if (esp_http_client_set_post_field(client,body,n)!=ESP_OK) {
            vTaskDelay(pdMS_TO_TICKS(1000));
            continue;
        }
        int64_t started=now_ms();
        esp_err_t result=esp_http_client_perform(client);
        int status=result==ESP_OK?esp_http_client_get_status_code(client):0;
        cJSON *p=((status==200 || status==401) && !reply.overflow)?cJSON_Parse(reply.bytes):NULL;
        xSemaphoreTake(guard,portMAX_DELAY);
        if (restart_at) {
            xSemaphoreGive(guard);
            cJSON_Delete(p);
            vTaskDelete(NULL);
            return;
        }
        /* 只有可信的原区服务明确撤销设备凭据时才清除历史网络；断网或代理错误不解绑。 */
        const char *error=strval(p,"error");
        bool revoked=!strcmp(error,"Signal credential unavailable");
        bool expired=cfg.ticket[0] && !strcmp(error,"Pairing unavailable");
        if (!trial && status==401 && (revoked || expired) && nvs_erase_all(storage)==ESP_OK &&
            nvs_commit(storage)==ESP_OK) {
            if (tx) show(0);
            esp_restart();
        }
        const char *code=strval(p,"deviceCode"),*binding=strval(p,"bindingID");
        bool regional=number(p,"regionVersion",0)==1;
        bool changed=false;
        /* 候选区域不能解绑、换主人或输出灯光。仅校验当前轮询对应的签名回执。 */
        if (signal_region_timeout(&route,route_deadline,now_ms())) {
            save_route(&route);
            changed=true;
        } else if (status==200 && regional && peer.regional &&
                   !strcmp(code,peer.code) && !strcmp(binding,peer.binding)) {
            signal_region_t next;
            if (signal_region_next(&route,cJSON_GetObjectItemCaseSensitive(p,"region"),
                    code,binding,poll,signal_verify_region_mac,&next) && save_route(&next)) {
                route=next;
                route_deadline=route.state==REGION_TRYING?now_ms()+SIGNAL_REGION_TIMEOUT_MS:0;
                cfg.us=route.current_us;
                changed=true;
            }
        }
        if (trial && !(changed && route.state==REGION_READY)) {
            xSemaphoreGive(guard);
            cJSON_Delete(p);
            vTaskDelay(pdMS_TO_TICKS(changed?150:1500));
            continue;
        }
        if (status==400 && peer.code[0]) peer=(peer_t){0};
        int state=(status==200 && p)?consume(p,now_ms()-started,sent_revision):-1;
        if (state>=0 && intro==INTRO_REGISTER) dismiss_intro();
        if (state<0) {
            connected=false;
            if (status==401 || status==403 || status==410) {
                hidden_by_button=false;
                if (lit) show(0);
                delay=60000;
            }
            else delay=delay<15000?delay*2:30000;
        } else delay=state==1?150:2000;
        if (changed) delay=150;
        bool bind=state>=0 && !cfg.ticket[0];
        if (bind) learn_peer(&peer,code,binding,regional);
        xSemaphoreGive(guard);
        if (bind) {
            bool ready=signal_lan_ready();
            signal_lan_bind(code,binding);
            if (!ready && signal_lan_ready()) delay=150;
        }
        cJSON_Delete(p);
        vTaskDelay(pdMS_TO_TICKS(delay));
    }
}

static esp_err_t ble_endpoint(void *config,const char *name,uint16_t uuid) {
    /* IDF 内部仍会初始化默认处理器，但不为其分配任何 GATT 特征。 */
    if (!strcmp(name,"prov-config") || !strcmp(name,"prov-ctrl")) return ESP_OK;
    if (!signal_ble_endpoint(name)) return ESP_ERR_NOT_SUPPORTED;
    return wifi_prov_scheme_ble.set_config_endpoint(config,name,uuid);
}

static void session_event(void *arg,esp_event_base_t base,int32_t event,void *data) {
    xSemaphoreTake(guard,portMAX_DELAY);
    signal_disconnect(&pairing);
    secure=base==PROTOCOMM_SECURITY_SESSION_EVENT && event==PROTOCOMM_SECURITY_SESSION_SETUP_OK;
    xSemaphoreGive(guard);
}

/* 所有请求都是一层字符串字典，不接受多余字段、重复键或数值类型转换。 */
static int string_fields(cJSON *p) {
    if (!cJSON_IsObject(p)) return -1;
    int count=0;
    cJSON *field;
    cJSON_ArrayForEach(field,p) {
        if (!cJSON_IsString(field) || cJSON_GetObjectItemCaseSensitive(p,field->string)!=field) return -1;
        ++count;
    }
    return count;
}

static int pin_value(const char *value) {
    if (value[0]<'1' || value[0]>'9' || strlen(value)>2 || strspn(value,"0123456789")!=strlen(value)) return -1;
    return atoi(value);
}

static const char *provision_command(cJSON *p,uint32_t session,char identity[160]) {
    int64_t now=now_ms();
    if (!provisioning || !secure) return "{\"error\":\"session\"}";
    const char *get=strval(p,"get"),*set=strval(p,"set"),*nonce=strval(p,"nonce");
    int n=string_fields(p);
    if (n==1 && !strcmp(get,"identity")) {
        int pin=signal_pin(original.pin)?original.pin:SIGNAL_DEFAULT_PIN;
        snprintf(identity,160,
            "{\"model\":\"LS-SG01\",\"chip\":\"%s\",\"name\":\"%s\",\"version\":2,\"pin\":%d,\"rejoin\":%s,\"region\":\"%s\"}",
            SIGNAL_CHIP,ble_name,pin,rejoin?"true":"false",rejoin?(original.us?"us":"cn"):"");
        return identity;
    }
    if (n==3 && !strcmp(set,"arm")) {
        int pin=pin_value(strval(p,"pin"));
        if ((rejoin && pin!=original.pin) || !signal_arm(&pairing,session,nonce,pin,now))
            return "{\"armed\":false}";
        return "{\"armed\":true}";
    }
    if (n==2 && !strcmp(set,"confirm"))
        return signal_phone_confirm(&pairing,session,nonce,now)?"{\"confirmed\":true}":"{\"confirmed\":false}";
    if (n==2 && !strcmp(get,"confirm"))
        return signal_may_join(&pairing,session,nonce,now)?"{\"confirmed\":true}":"{\"confirmed\":false}";
    if (n==6 && !strcmp(set,"join") && cJSON_GetObjectItemCaseSensitive(p,"ticket")) {
        const char *ssid=strval(p,"ssid"),*password=strval(p,"password"),
            *region=strval(p,"region"),*ticket=strval(p,"ticket");
        if (!signal_may_join(&pairing,session,nonce,now) ||
            !signal_network(ssid,password,region,ticket,rejoin,original.us)) return "{\"accepted\":false}";
        candidate=rejoin?original:(settings_t){.pin=pairing.pin,.ceiling=3,.seconds=0,.us=!strcmp(region,"us")};
        memset(candidate.ssid,0,sizeof(candidate.ssid));
        memset(candidate.password,0,sizeof(candidate.password));
        strcpy(candidate.ssid,ssid);
        strcpy(candidate.password,password);
        strcpy(candidate.ticket,ticket);
        pairing.phase=PAIR_QUEUED;
        return "{\"accepted\":true}";
    }
    if (n==2 && !strcmp(get,"status") && signal_authorized(&pairing,session,nonce)) {
        switch (pairing.phase) {
            case PAIR_QUEUED:
            case PAIR_JOINING: return "{\"state\":\"joining\"}";
            case PAIR_JOINED: return "{\"state\":\"joined\"}";
            case PAIR_WIFI_ERROR: return "{\"state\":\"wifi_error\"}";
            default: break;
        }
    }
    return "{\"error\":\"invalid\"}";
}

static esp_err_t provision_request(uint32_t session,const uint8_t *in,ssize_t size,
                                   uint8_t **out,ssize_t *len,void *arg) {
    char identity[160];
    const char *end=NULL,*response="{\"error\":\"invalid\"}";
    cJSON *p=NULL;
    if (size>0 && signal_flat_json(in,(size_t)size)) {
        p=cJSON_ParseWithLengthOpts((const char *)in,size,&end,false);
        if (p && end==(const char *)in+size && xSemaphoreTake(guard,pdMS_TO_TICKS(400))) {
            response=provision_command(p,session,identity);
            xSemaphoreGive(guard);
        }
    }
    cJSON_Delete(p);
    *out=(uint8_t *)strdup(response);
    if (!*out) return ESP_ERR_NO_MEM;
    *len=strlen(response);
    return ESP_OK;
}

static void start_pairing(void) {
    init_wifi();
    uint8_t mac[6];
    ESP_ERROR_CHECK(esp_read_mac(mac,ESP_MAC_WIFI_STA));
    snprintf(ble_name,sizeof(ble_name),"LS_%02X%02X%02X",mac[3],mac[4],mac[5]);
    /* 5ACB0000-8DB5-46DD-92C9-46BC53473031，ESP-IDF 按低位在前。 */
    static uint8_t uuid[]={0x31,0x30,0x47,0x53,0xbc,0x46,0xc9,0x92,0xdd,0x46,0xb5,0x8d,0,0,0xcb,0x5a};
    wifi_prov_mgr_config_t manager={.scheme=wifi_prov_scheme_ble,
        .scheme_event_handler=WIFI_PROV_EVENT_HANDLER_NONE};
    manager.scheme.set_config_endpoint=ble_endpoint;
    ESP_ERROR_CHECK(esp_event_handler_register(PROTOCOMM_TRANSPORT_BLE_EVENT,ESP_EVENT_ANY_ID,session_event,NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(PROTOCOMM_SECURITY_SESSION_EVENT,ESP_EVENT_ANY_ID,session_event,NULL));
    ESP_ERROR_CHECK(wifi_prov_mgr_init(manager));
    ESP_ERROR_CHECK(wifi_prov_mgr_disable_auto_stop(1000));
    ESP_ERROR_CHECK(wifi_prov_scheme_ble_set_service_uuid(uuid));
    ESP_ERROR_CHECK(wifi_prov_mgr_endpoint_create("lightsmart"));
    original=cfg;
    rejoin=original.secret[0] && !original.ticket[0];
    provisioning=true;
    ESP_ERROR_CHECK(wifi_prov_mgr_start_provisioning(WIFI_PROV_SECURITY_1,NULL,ble_name,NULL));
    /* manager 启动成功后会恢复 FLASH 设置，先切回 RAM，再开放自定义端点。 */
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    wifi_prov_mgr_endpoint_unregister("prov-config");
    wifi_prov_mgr_endpoint_unregister("prov-ctrl");
    ESP_ERROR_CHECK(wifi_prov_mgr_endpoint_register("lightsmart",provision_request,NULL));
    pairing.window_end=now_ms()+SIGNAL_PAIR_WINDOW_MS;
}

/* 只用保存的灯脚、首次默认脚或手机明确选择的脚，不扫描 GPIO。 */
static bool pairing_light(signal_phase_t phase,int64_t now) {
    int pin=signal_pin(cfg.pin)?cfg.pin:SIGNAL_DEFAULT_PIN;
    if (phase!=PAIR_IDLE) pin=pairing.pin;
    if ((!tx || cfg.pin!=pin) && !output(pin,3,0)) return false;
    if (phase==PAIR_JOINED) now-=restart_at-SIGNAL_JOIN_GRACE_MS;
    return indicator_frame(signal_pair_frame(phase,(uint32_t)now));
}

static void join_error(void) {
    esp_wifi_disconnect();
    wifi_config_t blank={0};
    esp_wifi_set_config(WIFI_IF_STA,&blank);
    memset(&candidate,0,sizeof(candidate));
    pairing.phase=pairing.nonce[0]?PAIR_WIFI_ERROR:PAIR_IDLE;
}

/* 只在拿到目标网络的地址后一次保存。旧绑定仅可换网，绝不换密钥、区域或主人。 */
static void pairing_tick(int64_t now) {
    if (pairing.phase==PAIR_QUEUED) {
        wifi_ready=false;
        wifi_disconnected=false;
        if (apply_wifi(&candidate)!=ESP_OK || esp_wifi_connect()!=ESP_OK) join_error();
        else {
            pairing.phase=PAIR_JOINING;
            retry_until=now+25000;
        }
    } else if (pairing.phase==PAIR_JOINING) {
        if (wifi_ready) {
            wifi_ap_record_t ap;
            if (esp_wifi_sta_get_ap_info(&ap)!=ESP_OK ||
                strncmp((const char *)ap.ssid,candidate.ssid,sizeof(candidate.ssid))) {
                join_error();
                return;
            }
            if (!rejoin) random_hex(candidate.secret,32);
            if (!save(&candidate)) {
                join_error();
                return;
            }
            memset(&candidate,0,sizeof(candidate));
            pairing.phase=PAIR_JOINED;
            restart_at=now+SIGNAL_JOIN_GRACE_MS;
        } else if (wifi_disconnected || now>=retry_until) join_error();
    } else if (pairing.phase!=PAIR_JOINED) {
        if (now>=pairing.deadline || now>=pairing.window_end) signal_disconnect(&pairing);
        if (now>=pairing.window_end) {
            provisioning=false;
            if (tx) show(0);
            restart_at=now; /* 已绑定恢复原网络，未绑定回到白色呼吸。 */
            return;
        }
    }
    if (!pairing_light(pairing.phase,now) && pairing.phase==PAIR_ARMED)
        signal_disconnect(&pairing);
}

/* 串口仅供查询、未配对时试色及本机清除。不得经此写入网络、票据或设备密钥。 */
static bool serial_command(cJSON *p) {
    const char *op=strval(p,"op");
    if (!strcmp(op,"info")) {
        bool paired=cfg.secret[0]&&!cfg.ticket[0];
        printf("SIGNAL {\"chip\":\"%s\",\"firmware\":\"" FW_VERSION "\",\"paired\":%s,\"connected\":%s,\"pin\":%d,\"on\":%s,\"region\":\"%s\",\"provisioning\":%s,\"frameRGB\":%lu}\n",
            SIGNAL_CHIP,paired?"true":"false",connected?"true":"false",cfg.pin,lit?"true":"false",paired?(cfg.us?"us":"cn"):"",
            provisioning?"true":"false",(unsigned long)frame_rgb);
        return false;
    }
    if (restart_at || pairing.phase!=PAIR_IDLE) { puts("SIGNAL ERROR"); return false; }
    if (!strcmp(op,"erase")) {
        if (nvs_erase_all(storage)==ESP_OK && nvs_commit(storage)==ESP_OK) {
            if (tx) show(0);
            puts("SIGNAL OK"); return true;
        }
    }
    if (!strcmp(op,"preview") && !cfg.secret[0] && !provisioning && !holding_pair) {
        int pin=number(p,"pin",-1),cap=number(p,"ceiling",3),rgb=number(p,"rgb",-1);
        if (rgb>=0 && rgb<=0xffffff && output(pin,cap,60) && user_color(rgb,SIGNAL_LEGACY)) {
            /* 非零试色结束后恢复未配网白灯，不重播上电动画。显式熄灯仍然优先。 */
            if (rgb) {
                intro=INTRO_WAIT;
                intro_start_ms=now_ms();
            }
            puts("SIGNAL OK"); return false;
        }
    }
    puts("SIGNAL ERROR");return false;
}

void app_main(void) {
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(nvs_open("signal",NVS_READWRITE,&storage));
    guard=xSemaphoreCreateMutex();
    assert(guard);
    rmt_copy_encoder_config_t copy={};
    ESP_ERROR_CHECK(rmt_new_copy_encoder(&copy,&encoder));
    const gpio_config_t key={.pin_bit_mask=1ULL<<SIGNAL_BUTTON_GPIO,.mode=GPIO_MODE_INPUT,
        .pull_up_en=GPIO_PULLUP_ENABLE,.pull_down_en=GPIO_PULLDOWN_DISABLE,.intr_type=GPIO_INTR_DISABLE};
    ESP_ERROR_CHECK(gpio_config(&key));
    signal_button_t button={0};
    ESP_ERROR_CHECK(uart_driver_install(UART_PORT,2048,0,0,NULL,0));
    setvbuf(stdout,NULL,_IONBF,0);
    size_t size=sizeof(cfg);
    if (nvs_get_blob(storage,"config",&cfg,&size)!=ESP_OK || size!=sizeof(cfg)) cfg=(settings_t){0};
    bool software_reset=esp_reset_reason()==ESP_RST_SW;
    signal_start_t mode=signal_start(software_reset,&next_boot,cfg.secret[0]!=0);
    read_route();
    intro=signal_intro_start(mode,software_reset,cfg.ticket[0]!=0);
    intro_start_ms=now_ms();
    if (signal_limits(cfg.pin,cfg.ceiling,cfg.seconds)) output(cfg.pin,cfg.ceiling,cfg.seconds);
    if (mode==SIGNAL_WAIT && !tx) output(SIGNAL_DEFAULT_PIN,3,0);
    printf("SIGNAL READY %s\n",SIGNAL_CHIP);
    if (mode==SIGNAL_PAIR) start_pairing();
    else if (mode==SIGNAL_RECONNECT || mode==SIGNAL_REGISTER) {
        prepare_animation();
        snprintf(boot,sizeof(boot),"%08lx%08lx",(unsigned long)esp_random(),(unsigned long)esp_random());
        xTaskCreate(cloud,"signal_cloud",16384,NULL,4,NULL);
    }
    char line[768];
    size_t used=0;
    bool discard=false;
    for (;;) {
        uint8_t c;
        if (uart_read_bytes(UART_PORT,&c,1,pdMS_TO_TICKS(10))>0) {
            if (c=='\n') {
                line[used]=0;
                cJSON *p=discard?NULL:cJSON_Parse(line);
                bool restart=false;
                if (p) {
                    xSemaphoreTake(guard,portMAX_DELAY);
                    restart=serial_command(p);
                    if (restart) {
                        restart_at=now_ms()+300;
                        provisioning=false;
                    }
                    xSemaphoreGive(guard);
                    cJSON_Delete(p);
                }
                memset(line,0,sizeof(line)); used=0; discard=false;
                if (restart) {vTaskDelay(pdMS_TO_TICKS(300));esp_restart();}
            } else if (used<sizeof(line)-1 && c) line[used++]=(char)c;
            else discard=true;
        }
        xSemaphoreTake(guard,portMAX_DELAY);
        int64_t now=now_ms();
        if (provisioning) pairing_tick(now);
        bool colorful=(intro==INTRO_COLOR || intro==INTRO_COLOR_TO_WAIT) && now-intro_start_ms<SIGNAL_INTRO_MS;
        signal_press_t press=signal_press(&button,gpio_get_level(SIGNAL_BUTTON_GPIO)==0,(uint32_t)now,
                                          light_generation,!provisioning && !restart_at && (lit || hidden_by_button || colorful));
        bool can_pair=!restart_at && pairing.phase!=PAIR_QUEUED && pairing.phase!=PAIR_JOINING;
        holding_pair=button.held && can_pair;
        if (holding_pair && !provisioning) pairing_light(PAIR_IDLE,now);
        if (press==SIGNAL_PRESS_LONG && can_pair) {
            next_boot=SIGNAL_PAIR_BOOT;
            restart_at=now;
        }
        if (!provisioning && !holding_pair && !restart_at)
            reminder_tick(press==SIGNAL_PRESS_SHORT,now);
        if (intro!=INTRO_OFF && tx && !lit && !holding_pair && !restart_at) {
            if (colorful && press==SIGNAL_PRESS_SHORT) dismiss_intro();
            else intro_tick(now);
        }
        bool restart=restart_at && now>=restart_at;
        if (restart && pairing.phase==PAIR_JOINED) next_boot=SIGNAL_REGISTER_BOOT;
        xSemaphoreGive(guard);
        if (restart) esp_restart();
    }
}
