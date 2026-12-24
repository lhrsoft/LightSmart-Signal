// SPDX-License-Identifier: MIT
#pragma once
#include <string.h>
#include "protocol.h"
#include "pair_status.h"

/* 软件重启只消费一次标记。只有长按松手才会写入配网标记，登记标记不开放广播。 */
#define SIGNAL_PAIR_BOOT 0x53473142u
#define SIGNAL_REGISTER_BOOT 0x53473152u
typedef enum { SIGNAL_WAIT, SIGNAL_PAIR, SIGNAL_RECONNECT, SIGNAL_REGISTER } signal_start_t;
static inline signal_start_t signal_start(bool software_reset,volatile uint32_t *marker,bool configured) {
    uint32_t requested=software_reset?*marker:0;
    *marker=0;
    if (requested==SIGNAL_PAIR_BOOT) return SIGNAL_PAIR;
    if (!configured) return SIGNAL_WAIT;
    return requested==SIGNAL_REGISTER_BOOT?SIGNAL_REGISTER:SIGNAL_RECONNECT;
}

/* GATT 构建前只注册这四个特征。默认的写凭据、重置端点不应出现在广播服务里。 */
static inline bool signal_ble_endpoint(const char *name) {
    return !strcmp(name,"proto-ver") || !strcmp(name,"prov-session") ||
           !strcmp(name,"prov-scan") || !strcmp(name,"lightsmart");
}

typedef enum {
    PAIR_IDLE, PAIR_ARMED, PAIR_CONFIRMED, PAIR_QUEUED, PAIR_JOINING, PAIR_WIFI_ERROR, PAIR_JOINED
} signal_phase_t;

/* 未配网待机从白光峰值开始，谷底也能看出通电。不会改变用户的提醒状态。 */
static inline uint32_t signal_wait_frame(uint32_t ms) {
    const unsigned half=SIGNAL_NEEDS_SETUP_PERIOD_MS/2;
    unsigned t=ms%SIGNAL_NEEDS_SETUP_PERIOD_MS;
    unsigned peak=SIGNAL_NEEDS_SETUP_RGB&255u;
    unsigned level=1+((peak-1)*(t<half?half-t:t-half)+half/2)/half;
    return level*0x010101u;
}

/* 线性混合各个 PWM 通道，不在打包后的颜色之间做进位运算。 */
static inline uint32_t signal_mix(uint32_t first,uint32_t last,int step,int span) {
    uint32_t rgb=0;
    for (unsigned shift=0;shift<24;shift+=8) {
        int from=(first>>shift)&255, to=(last>>shift)&255;
        rgb|=(uint32_t)(from+(to-from)*step/span)<<shift;
    }
    return rgb;
}

#define SIGNAL_JOIN_GRACE_MS 6000u
#define SIGNAL_REGISTRATION_MS 45000u
/* 青色呼吸从峰值开始，周期 2 秒。最暗仍保留 20%，不会被误认为断电。 */
static inline uint32_t signal_register_frame(uint32_t ms) {
    unsigned t=ms%2000;
    t=t<1000?1000-t:t-1000;
    unsigned gain=(t*t*(3000-2*t)+500000)/1000000;
    return signal_mix(0x000405,0x001419,gain,1000);
}

/* 上电动画只占用空闲灯珠。配网、换网、解绑导致的软件重启不重播彩色。 */
#define SIGNAL_INTRO_MS 60000u
#define SIGNAL_FADE_MS 10000u
typedef enum { INTRO_OFF, INTRO_COLOR, INTRO_COLOR_TO_WAIT, INTRO_WAIT, INTRO_REGISTER } signal_intro_t;
static inline signal_intro_t signal_intro_start(signal_start_t mode,bool software_reset,bool ticket) {
    if (mode==SIGNAL_PAIR) return INTRO_OFF;
    if (mode==SIGNAL_REGISTER || (mode==SIGNAL_RECONNECT && ticket)) return INTRO_REGISTER;
    if (mode==SIGNAL_WAIT) return software_reset?INTRO_WAIT:INTRO_COLOR_TO_WAIT;
    return software_reset?INTRO_OFF:INTRO_COLOR;
}

/* 六种柔和颜色，每段两秒，亮度总量接近，避免整颗灯突然闪白。
 * 用单调时钟判断终点。离线也按时退场，长时间待机不会随 32 位计数回绕重播。 */
static inline uint32_t signal_intro_frame(signal_intro_t intro,uint64_t ms) {
    if (intro==INTRO_OFF) return 0;
    if (intro==INTRO_WAIT) return signal_wait_frame((uint32_t)(ms%SIGNAL_NEEDS_SETUP_PERIOD_MS));
    if (intro==INTRO_REGISTER)
        return ms<SIGNAL_REGISTRATION_MS-SIGNAL_JOIN_GRACE_MS?signal_register_frame((uint32_t)ms):0;
    bool wait=intro==INTRO_COLOR_TO_WAIT;
    if (ms>=SIGNAL_INTRO_MS)
        return wait?signal_wait_frame((uint32_t)((ms-SIGNAL_INTRO_MS)%SIGNAL_NEEDS_SETUP_PERIOD_MS)):0;
    static const uint32_t palette[]={0x1a0800,0x190108,0x0c0016,0x010a17,0x00180a,0x0c1600};
    unsigned count=sizeof(palette)/sizeof(*palette);
    unsigned t=(unsigned)ms,i=t/2000%count;
    uint32_t rgb=signal_mix(palette[i],palette[(i+1)%count],t%2000,2000);
    unsigned fade_at=SIGNAL_INTRO_MS-SIGNAL_FADE_MS;
    if (t<=fade_at) return rgb;
    return signal_mix(rgb,wait?SIGNAL_NEEDS_SETUP_RGB:0,t-fade_at,SIGNAL_FADE_MS);
}

/* 复用窗帘灯的相位和取整方式。配网灯独立于用户自定义颜色、亮度和自动熄灭。 */
static inline uint32_t signal_pair_frame(signal_phase_t phase,uint32_t ms) {
    if (phase==PAIR_JOINED) return signal_register_frame(ms);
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
