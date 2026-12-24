// SPDX-License-Identifier: MIT
#pragma once
#include <limits.h>
#include "pairing.h"
#include "effect.h"
#include "cJSON.h"

typedef struct {
    char boot[17], id[33];
    int revision, rgb;
    signal_effect_t effect;
} signal_command_t;

typedef struct {
    char boot[17], last[33];
    int revision, rgb, ceiling;
    signal_effect_t effect;
    uint32_t frame_rgb;
    int64_t uptime_ms;
    bool failed;
} signal_snapshot_t;

typedef enum {
    SIGNAL_OK, SIGNAL_CONFLICT, SIGNAL_UNAVAILABLE
} signal_result_t;

/* 云端和 LAN 共用。开关只恢复旧选择，禁止在开关命令中夹带新效果。 */
static inline bool signal_parse_effect(const cJSON *object,int rgb,signal_effect_t *effect) {
    const cJSON *value=cJSON_GetObjectItemCaseSensitive(object,"effect");
    if (!value) {
        *effect=SIGNAL_LEGACY;
        return true;
    }
    if (!cJSON_IsString(value) || rgb<=0) return false;
    for (const cJSON *p=value->next;p;p=p->next)
        if (p->string && !strcmp(p->string,"effect")) return false;
    if (!strcmp(value->valuestring,"breathe")) *effect=SIGNAL_BREATHE;
    else if (!strcmp(value->valuestring,"steady")) *effect=SIGNAL_STEADY;
    else return false;
    return true;
}

/* 同时拒绝隐藏的额外字段、重复键、嵌套对象、字符串冒充数值和小数。 */
static inline bool signal_parse_command(const uint8_t *body,size_t len,signal_command_t *command) {
    if (!signal_flat_json(body,len)) return false;
    const char *end=NULL;
    cJSON *json=cJSON_ParseWithLengthOpts((const char *)body,len,&end,false);
    const char *boot=cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(json,"bootID"));
    const char *id=cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(json,"id"));
    cJSON *revision=cJSON_GetObjectItemCaseSensitive(json,"revision");
    cJSON *rgb=cJSON_GetObjectItemCaseSensitive(json,"rgb");
    bool has_effect=cJSON_GetObjectItemCaseSensitive(json,"effect")!=NULL;
    bool valid=cJSON_IsObject(json) && end==(const char *)body+len && cJSON_GetArraySize(json)==4+has_effect &&
        boot && signal_hex(boot,16) && id && signal_hex(id,32) &&
        cJSON_IsNumber(revision) && revision->valueint>=0 && revision->valueint<INT_MAX &&
        revision->valuedouble==revision->valueint &&
        cJSON_IsNumber(rgb) && rgb->valuedouble==rgb->valueint && rgb->valueint>=-1 && rgb->valueint<=0xffffff &&
        signal_parse_effect(json,rgb->valueint,&command->effect);
    if (valid) {
        memcpy(command->boot,boot,17);
        memcpy(command->id,id,33);
        command->revision=revision->valueint;
        command->rgb=rgb->valueint;
    }
    cJSON_Delete(json);
    return valid;
}

static inline bool signal_valid_binding(const char *code,const char *binding) {
    return !strncmp(code,"DIY-",4) && strlen(code)==36 &&
        strspn(code+4,"0123456789ABCDEF")==32 && signal_hex(binding,32);
}

static inline bool signal_accept_command(const signal_command_t *command,const char *boot,int revision,const char *last) {
    return !strcmp(boot,command->boot) && command->revision==revision && strcmp(command->id,last)!=0;
}

/* 只在 Wi-Fi 工作的固件中使用，主机协议测试不依赖 IDF。 */
#ifdef ESP_PLATFORM
#include "nvs.h"
typedef signal_result_t (*signal_control_t)(const signal_command_t *command,signal_snapshot_t *result);
void signal_lan_start(nvs_handle_t store,const char *secret,signal_control_t control);
void signal_lan_bind(const char *code,const char *binding);
const char *signal_lan_report(void);
bool signal_lan_ready(void);
bool signal_verify_region_mac(const char *message,const char *mac);
#endif
