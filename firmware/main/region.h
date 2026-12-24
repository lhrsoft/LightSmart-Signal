// SPDX-License-Identifier: MIT
#pragma once
#include <stdio.h>
#include "lan.h"

#define SIGNAL_REGION_TIMEOUT_MS 30000
#define SIGNAL_REGION_MAGIC 0x53475231u
#define SIGNAL_REGION_MAX 2147483646
enum { REGION_READY, REGION_TRYING, REGION_FAILED };

/* 独立于 0.3.0 的配置，写入候选入口时仍保留最后确认过的地区。 */
typedef struct {
    uint32_t magic;
    int32_t generation;
    uint8_t current_us, target_us, state;
    char request[33];
} signal_region_t;

typedef bool (*signal_check_mac_t)(const char *message,const char *mac);

static inline signal_region_t signal_region_initial(bool us) {
    return (signal_region_t){.magic=SIGNAL_REGION_MAGIC,.current_us=us,.target_us=us};
}

static inline bool signal_region_valid(const signal_region_t *r) {
    return r->magic==SIGNAL_REGION_MAGIC && r->generation>=0 && r->generation<=SIGNAL_REGION_MAX &&
        r->current_us<=1 && r->target_us<=1 && r->state<=REGION_FAILED &&
        r->request[32]==0 && (r->generation?signal_hex(r->request,32):!r->request[0] && r->state==REGION_READY) &&
        (r->state!=REGION_READY || r->target_us==r->current_us);
}

static inline bool signal_region_us(const signal_region_t *r) {
    return r->state==REGION_TRYING?r->target_us:r->current_us;
}

static inline const char *signal_region_url(bool us) {
    return us ? "https://smart-us.c2345.com/api/v1/hardware/signal"
              : "https://smart.c2345.com/api/v1/hardware/signal";
}

static inline bool signal_region_timeout(signal_region_t *r,int64_t deadline,int64_t now) {
    if (r->state!=REGION_TRYING || (deadline>0 && now<deadline)) return false;
    /* 中途断电也回到已确认地区，不在重启后无限延长试连接。 */
    r->state=REGION_FAILED;
    return true;
}

static inline bool signal_region_report(const signal_region_t *r,const char *poll,char *out,size_t size) {
    if (!signal_hex(poll,32) || !signal_region_valid(r)) return false;
    int n=snprintf(out,size,
        ",\"pollID\":\"%s\",\"region\":{\"version\":1,\"region\":\"%s\",\"generation\":%d,\"requestID\":\"%s\",\"state\":\"%s\"}",
        poll,signal_region_us(r)?"us":"cn",(int)r->generation,r->request,
        r->state==REGION_TRYING?"trying":r->state==REGION_FAILED?"failed":"ready");
    return n>0 && (size_t)n<size;
}

static inline const char *signal_region_text(const cJSON *p,const char *key) {
    const char *v=cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(p,key));
    return v?v:"";
}

/* 云端配置和目标回执使用不同的签名域，均绑定设备、当前用户、代数、地区和单次轮询。 */
static inline bool signal_region_next(const signal_region_t *r,const cJSON *root,const char *code,
                                      const char *binding,const char *poll,signal_check_mac_t verify,
                                      signal_region_t *next) {
    const cJSON *version=cJSON_GetObjectItemCaseSensitive(root,"version");
    if (!cJSON_IsObject(root) || !cJSON_IsNumber(version) || version->valuedouble!=1 ||
        !signal_valid_binding(code,binding) || !signal_hex(poll,32)) return false;
    const cJSON *p=cJSON_GetObjectItemCaseSensitive(root,"configuration");
    bool config=cJSON_IsObject(p);
    if (!config) {
        if (r->state!=REGION_TRYING || !cJSON_IsNull(p)) return false;
        p=cJSON_GetObjectItemCaseSensitive(root,"receipt");
    }
    if (!cJSON_IsObject(p) || cJSON_GetArraySize(p)!=(config?5:4)) return false;
    const char *region=signal_region_text(p,"region"),*request=signal_region_text(p,"requestID");
    const char *mac=signal_region_text(p,"signature");
    const cJSON *g=cJSON_GetObjectItemCaseSensitive(p,"generation");
    if (!cJSON_IsNumber(g) || g->valuedouble!=g->valueint || g->valueint<1 || g->valueint>SIGNAL_REGION_MAX ||
        (strcmp(region,"cn") && strcmp(region,"us")) || !signal_hex(request,32) || !signal_hex(mac,64)) return false;
    bool us=!strcmp(region,"us");
    if (config) {
        if (g->valueint<=r->generation || strcmp(signal_region_text(p,"bindingID"),binding)) return false;
    } else if (g->valueint!=r->generation || strcmp(r->request,request) || us!=r->target_us) return false;
    char message[224];
    int n=snprintf(message,sizeof(message),"%s|%s|%s|%d|%s|%s|%s",
        config?"lightsmart-region-v1":"lightsmart-region-ack-v1",code,binding,g->valueint,region,request,poll);
    if (n<=0 || (size_t)n>=sizeof(message) || !verify(message,mac)) return false;
    *next=*r;
    if (config) {
        next->state=REGION_TRYING;
        next->target_us=us;
        next->generation=g->valueint;
        memcpy(next->request,request,33);
    } else {
        next->state=REGION_READY;
        next->current_us=us;
    }
    return true;
}
