// SPDX-License-Identifier: MIT
#pragma once
#include "protocol.h"

/* 老协议只给颜色，仍受低亮配置约束。显式选效果的请求已合成最终 sRGB 亮度。 */
typedef enum {
    SIGNAL_LEGACY, SIGNAL_STEADY, SIGNAL_BREATHE
} signal_effect_t;

typedef struct {
    int rgb;
    signal_effect_t effect;
} signal_choice_t;

#define SIGNAL_DEFAULT_CHOICE ((signal_choice_t){.rgb=0x993400,.effect=SIGNAL_STEADY})
#define SIGNAL_FRAME_US 1250
#define SIGNAL_PERIOD_US 4000000

static inline const char *signal_effect_name(signal_effect_t effect) {
    return effect==SIGNAL_BREATHE?"breathe":"steady";
}

static inline int signal_ceiling(signal_effect_t effect,int legacy_ceiling) {
    return effect==SIGNAL_LEGACY?legacy_ceiling:255;
}

static inline signal_choice_t signal_choice(signal_choice_t previous,int rgb,signal_effect_t effect) {
    return rgb>0?(signal_choice_t){.rgb=rgb,.effect=effect}:previous;
}

static inline uint32_t signal_frame_rgb(const uint8_t grb[3]) {
    return ((uint32_t)grb[1]<<16)|((uint32_t)grb[0]<<8)|grb[2];
}

/* 镜像 smoothstep 每 4 秒呼吸一次。用真实经过时间代替帧计数，忙时丢帧不拖慢。
 * 峰值已经线性化，只对 PWM 强度调制。8 相有序抖动共用相位，低亮时保持灰阶中性，
 * 每组 10 ms。零分量始终为零，谷底允许全暗，逻辑开关由命令单独管理。 */
static inline void signal_breathe(const uint8_t peak[3],uint64_t elapsed_us,uint8_t frame[3]) {
    static const uint8_t threshold[8]={0,4,2,6,1,5,3,7};
    uint32_t position=(uint32_t)(elapsed_us%SIGNAL_PERIOD_US);
    uint32_t ms=position/1000;
    uint32_t t=ms<2000?2000-ms:ms-2000;
    /* 0..2000 -> 0..10000，乘积最大 4,000,000,000。 */
    uint32_t intensity=(t*t*(3000u-t)+200000u)/400000u;
    uint32_t phase=threshold[(position/SIGNAL_FRAME_US)%8];
    for (int i=0;i<3;i++) {
        uint32_t eighths=(peak[i]*intensity*8u+5000u)/10000u;
        frame[i]=(uint8_t)((eighths>>3)+((eighths&7u)>phase));
    }
}
