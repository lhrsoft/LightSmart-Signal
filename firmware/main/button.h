// SPDX-License-Identifier: MIT
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "pair_status.h"

/* BOOT 低有效。只在启动后作为上拉输入读取，不改变芯片的启动/下载行为。 */
#if CONFIG_IDF_TARGET_ESP32S3
#define SIGNAL_BUTTON_GPIO 0
#elif CONFIG_IDF_TARGET_ESP32C3 || CONFIG_IDF_TARGET_ESP32C6
#define SIGNAL_BUTTON_GPIO 9
#elif CONFIG_IDF_TARGET_ESP32C5
#define SIGNAL_BUTTON_GPIO 28
#else
#error "Check the board BOOT pin"
#endif

typedef struct {
    bool initialized, ready, raw, down, tap_armed, held;
    uint32_t edge_at, pressed_at, pressed_generation;
} signal_button_t;

typedef enum { SIGNAL_PRESS_NONE, SIGNAL_PRESS_SHORT, SIGNAL_PRESS_LONG } signal_press_t;

/* 上电先等稳定松开。仅在放开后触发一次，以免按住 BOOT 重启误入下载模式。 */
static inline signal_press_t signal_press(signal_button_t *b, bool pressed, uint32_t now,
                                          uint32_t generation, bool can_tap) {
    if (!b->initialized || b->raw != pressed) {
        b->initialized=true;
        b->raw=pressed;
        b->edge_at=now;
        if (pressed && !b->down) {
            b->pressed_generation=generation;
            b->tap_armed=can_tap;
        }
        return SIGNAL_PRESS_NONE;
    }
    if ((uint32_t)(now-b->edge_at)<30) return SIGNAL_PRESS_NONE;
    if (!b->ready) {
        if (!pressed) b->ready=true;
        return SIGNAL_PRESS_NONE;
    }
    if (b->down==pressed) {
        if (pressed && now-b->pressed_at>=SIGNAL_PAIR_HOLD_MS) b->held=true;
        return SIGNAL_PRESS_NONE;
    }
    b->down=pressed;
    if (pressed) {
        b->pressed_at=b->edge_at;
        return SIGNAL_PRESS_NONE;
    }
    uint32_t duration=b->edge_at-b->pressed_at;
    bool pair=b->held || duration>=SIGNAL_PAIR_HOLD_MS;
    b->held=false;
    if (pair) return SIGNAL_PRESS_LONG;
    if (duration<1200 && b->tap_armed && can_tap && b->pressed_generation==generation)
        return SIGNAL_PRESS_SHORT;
    return SIGNAL_PRESS_NONE;
}

static inline bool signal_tap(signal_button_t *b, bool pressed, uint32_t now,
                              uint32_t generation, bool can_tap) {
    return signal_press(b,pressed,now,generation,can_tap)==SIGNAL_PRESS_SHORT;
}

/* 只有按键熄灭的提醒才能再按恢复。超时和松键同一刻发生时，超时优先。 */
typedef enum { SIGNAL_KEEP, SIGNAL_HIDE, SIGNAL_RECALL, SIGNAL_EXPIRE } signal_light_action_t;

static inline signal_light_action_t signal_light_action(bool lit, bool hidden, bool tap, bool expired) {
    if (lit && expired) return SIGNAL_EXPIRE;
    if (!tap) return SIGNAL_KEEP;
    if (lit) return SIGNAL_HIDE;
    return hidden ? SIGNAL_RECALL : SIGNAL_KEEP;
}
