// SPDX-License-Identifier: MIT
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <math.h>

/* 只在应用启动后驱动选中的灯，不扫描引脚。部分原厂板载灯使用启动脚，
 * 新增的自定义范围避开启动、存储、USB、串口和 S3 窗帘灯的两个数据脚。 */
#if CONFIG_IDF_TARGET_ESP32S3
#define SIGNAL_CHIP "s3"
#define SIGNAL_DEFAULT_PIN 48
static inline bool signal_pin(int p) {
    return p == 48 || p == 38 || p == 21 || p == 47 ||
           p == 1 || p == 2 || (p >= 5 && p <= 12) || (p >= 14 && p <= 18);
}
#elif CONFIG_IDF_TARGET_ESP32C3
#define SIGNAL_CHIP "c3"
#define SIGNAL_DEFAULT_PIN 8
static inline bool signal_pin(int p) {
    return p == 8 || p == 7 || p == 10 || p == 1 || (p >= 3 && p <= 6);
}
#elif CONFIG_IDF_TARGET_ESP32C6
#define SIGNAL_CHIP "c6"
#define SIGNAL_DEFAULT_PIN 8
static inline bool signal_pin(int p) {
    return p == 8 || p == 2 || p == 3 || p == 10 || p == 11 || (p >= 18 && p <= 23);
}
#elif CONFIG_IDF_TARGET_ESP32C5
#define SIGNAL_CHIP "c5"
#define SIGNAL_DEFAULT_PIN 27
static inline bool signal_pin(int p) { return p == 27 || p == 3 || p == 4; }
#else
#error "Unsupported target. Select esp32s3, esp32c3, esp32c6 or esp32c5."
#endif

static inline bool signal_limits(int pin, int ceiling, int seconds) {
    return signal_pin(pin) && ceiling >= 1 && ceiling <= 32 &&
           (seconds == 0 || seconds == 15 || seconds == 60 || seconds == 300 || seconds == 900);
}

/* 和 LightColorTransfer.rgb 一致，保留 sRGB 的峰值亮度，只线性化相对色彩。
 * 在最后一步应用硬件上限并取整，非零峰值至少保留一级。 */
static inline uint8_t signal_scale(uint8_t v, int peak, int ceiling) {
    if (!v || !peak) return 0;
    if (v==peak) {
        int n=(peak*ceiling+127)/255;
        return n ? n : 1;
    }
    double relative=(double)v/peak;
    double linear=relative<=0.04045 ? relative/12.92 : pow((relative+0.055)/1.055,2.4);
    return (uint8_t)(linear*peak*ceiling/255.0+0.5);
}

static inline void signal_grb(uint32_t rgb,int ceiling,uint8_t grb[3]) {
    uint8_t red=rgb>>16,green=rgb>>8,blue=rgb;
    uint8_t peak=red>green?red:green;
    if (blue>peak) peak=blue;
    grb[0]=signal_scale(green,peak,ceiling);
    grb[1]=signal_scale(red,peak,ceiling);
    grb[2]=signal_scale(blue,peak,ceiling);
}
static inline bool signal_hex(const char *s, unsigned size) {
    for (unsigned i=0; i<size; ++i) {
        if (!((s[i]>='0' && s[i]<='9') || (s[i]>='a' && s[i]<='f'))) return false;
    }
    return !s[size];
}
