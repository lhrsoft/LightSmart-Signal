// SPDX-License-Identifier: MIT
#pragma once
#include <stdint.h>

/* 可改这里。输入为 0xRRGGBB。黑色、超时熄灯和亮度上限仍由驱动处理。
 * 例：只让红色通知亮灯，可把 return rgb 改为
 * return (rgb & 0xff0000u) ? 0xff3800u : 0;
 */
static inline uint32_t user_light(uint32_t rgb) {
    return rgb;
}
