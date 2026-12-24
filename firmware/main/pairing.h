// SPDX-License-Identifier: MIT
#pragma once
#include <string.h>
#include "protocol.h"
#include "pair_status.h"

/* 长按松手后才写入一次性标记。冷启动、断电、异常复位和解绑均不开放广播。 */
#define SIGNAL_PAIR_BOOT 0x53473142u
typedef enum { SIGNAL_WAIT, SIGNAL_PAIR, SIGNAL_RECONNECT } signal_start_t;
static inline signal_start_t signal_start(bool software_reset,volatile uint32_t *marker,bool configured) {
    bool requested=software_reset && *marker==SIGNAL_PAIR_BOOT;
    *marker=0;
    return requested?SIGNAL_PAIR:configured?SIGNAL_RECONNECT:SIGNAL_WAIT;
}

/* GATT 构建前只注册这四个特征。默认的写凭据、重置端点不应出现在广播服务里。 */
static inline bool signal_ble_endpoint(const char *name) {
    return !strcmp(name,"proto-ver") || !strcmp(name,"prov-session") ||
           !strcmp(name,"prov-scan") || !strcmp(name,"lightsmart");
}

typedef enum {
    PAIR_IDLE, PAIR_ARMED, PAIR_CONFIRMED, PAIR_QUEUED, PAIR_JOINING, PAIR_WIFI_ERROR, PAIR_JOINED
} signal_phase_t;

/* 未配网时从白光峰值开始，谷底也能看出通电。不会改变用户的提醒状态。 */
static inline uint32_t signal_wait_frame(uint32_t ms) {
    const unsigned half=SIGNAL_NEEDS_SETUP_PERIOD_MS/2;
    unsigned t=ms%SIGNAL_NEEDS_SETUP_PERIOD_MS;
    unsigned peak=SIGNAL_NEEDS_SETUP_RGB&255u;
    unsigned level=1+((peak-1)*(t<half?half-t:t-half)+half/2)/half;
    return level*0x010101u;
}

/* 复用窗帘灯的相位和取整方式。配网灯独立于用户自定义颜色、亮度和自动熄灭。 */
static inline uint32_t signal_pair_frame(signal_phase_t phase,uint32_t ms) {
    if (phase==PAIR_JOINED) return 0;
    if (phase==PAIR_QUEUED || phase==PAIR_JOINING)
        return ms%SIGNAL_CONNECTING_PERIOD_MS<SIGNAL_CONNECTING_PERIOD_MS/2?SIGNAL_CONNECTING_RGB:0;
    if (phase==PAIR_WIFI_ERROR) {
        unsigned t=ms%SIGNAL_WIFI_ERROR_PERIOD_MS;
        return t<150 || (t>=300 && t<450)?SIGNAL_WIFI_ERROR_RGB:0;
    }
    unsigned t=ms%SIGNAL_PAIRING_PERIOD_MS;
    unsigned gain=4+96*(t<SIGNAL_PAIRING_PERIOD_MS/2?t:SIGNAL_PAIRING_PERIOD_MS-t)/(SIGNAL_PAIRING_PERIOD_MS/2);
    return SIGNAL_PAIRING_RGB*gain/100; /* 纯蓝，只有低字节有效 */
}

typedef struct {
    signal_phase_t phase;
    uint32_t session, generation;
    char nonce[33];
    int pin;
    int64_t deadline, window_end;
} signal_pair_t;

/* 已授权且已被接收的连接请求可继续完成；断线后禁止新的写入和状态读取。 */
static inline void signal_disconnect(signal_pair_t *p) {
    memset(p->nonce,0,sizeof(p->nonce));
    if (p->phase!=PAIR_QUEUED && p->phase!=PAIR_JOINING && p->phase!=PAIR_JOINED)
        p->phase=PAIR_IDLE;
}

static inline bool signal_authorized(const signal_pair_t *p,uint32_t session,const char *nonce) {
    return p->nonce[0] && p->session==session && !strcmp(nonce,p->nonce);
}

static inline bool signal_arm(signal_pair_t *p,uint32_t session,const char *nonce,int pin,int64_t now) {
    if (now>=p->window_end || !signal_pin(pin) || !signal_hex(nonce,32)) return false;
    if (p->phase!=PAIR_IDLE) {
        if (p->session!=session || now>=p->deadline) return false;
        /* 确认后、手机收到回复前仍可换脚；新请求必须撤销上一次确认。 */
        if (p->phase!=PAIR_ARMED && !(p->phase==PAIR_CONFIRMED && p->pin!=pin)) return false;
        /* 重发不延长授权。改选引脚时必须重新确认。 */
        if (p->pin==pin && signal_authorized(p,session,nonce)) return true;
    }
    p->phase=PAIR_ARMED;
    p->session=session;
    ++p->generation;
    memcpy(p->nonce,nonce,sizeof(p->nonce));
    p->pin=pin;
    p->deadline=now+60000;
    return true;
}

static inline bool signal_confirm(signal_pair_t *p,int64_t now) {
    if (p->phase!=PAIR_ARMED || now>=p->deadline || now>=p->window_end) return false;
    p->phase=PAIR_CONFIRMED;
    p->deadline=now+180000;
    return true;
}

static inline bool signal_may_join(const signal_pair_t *p,uint32_t session,const char *nonce,int64_t now) {
    return (p->phase==PAIR_CONFIRMED || p->phase==PAIR_WIFI_ERROR) &&
        now<p->window_end && now<p->deadline && signal_authorized(p,session,nonce);
}

static inline bool signal_phone_confirm(signal_pair_t *p,uint32_t session,const char *nonce,int64_t now) {
    if (!signal_authorized(p,session,nonce)) return false;
    return signal_confirm(p,now) || signal_may_join(p,session,nonce,now);
}

static inline bool signal_network(const char *ssid,const char *password,const char *region,
                                  const char *ticket,bool rejoin,bool was_us) {
    if (!ssid[0] || strlen(ssid)>32 || strlen(password)<8 || strlen(password)>63) return false;
    if (rejoin) return !ticket[0] && !strcmp(region,was_us?"us":"cn");
    return (!strcmp(region,"cn") || !strcmp(region,"us")) && strlen(ticket)==12 &&
           strspn(ticket,"0123456789ABCDEF")==12;
}

/* 本协议只有一层对象。先拒绝递归结构、截断和解码后的内嵌 NUL，再交给 JSON 解析器。 */
static inline bool signal_flat_json(const uint8_t *s,size_t len) {
    bool quoted=false, object=false;
    if (!s || !len || len>512) return false;
    for (size_t i=0;i<len;i++) {
        if (!s[i]) return false;
        if (quoted && s[i]=='\\') {
            if (++i==len || !s[i] || (len-i>=5 && !memcmp(s+i,"u0000",5))) return false;
        } else if (s[i]=='"') quoted=!quoted;
        else if (!quoted) {
            if (s[i]=='[' || s[i]==']' || (s[i]=='{' && object)) return false;
            if (s[i]=='{') object=true;
        }
    }
    return object && !quoted;
}
