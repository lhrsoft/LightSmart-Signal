// SPDX-License-Identifier: MIT
/* Build with the cJSON headers and cJSON.c from ESP-IDF. */
#include <assert.h>
#include <stdio.h>
#include "../firmware/main/lan.h"

#define BOOT "0123456789abcdef"
#define ID "0123456789abcdef0123456789abcdef"
#define BASE "{\"bootID\":\"" BOOT "\",\"id\":\"" ID "\","
#define CMD(rev,color) BASE "\"revision\":" rev ",\"rgb\":" color "}"
#define EFFECT(color,mode) BASE "\"revision\":2,\"rgb\":" color ",\"effect\":" mode "}"
#define PARSE(data) signal_parse_command((const uint8_t *)(data),sizeof(data)-1,&command)

int main(void) {
    signal_command_t command;
    assert(signal_valid_binding("DIY-0123456789ABCDEF0123456789ABCDEF",ID));
    assert(!signal_valid_binding("DIY-" ID,ID));
    assert(!signal_valid_binding("DIY-0123456789ABCDEF0123456789ABCDEF",BOOT));
    assert(PARSE(CMD("0","-1")) && command.rgb==-1);
    assert(PARSE(CMD("1","0")) && command.rgb==0);
    assert(PARSE(EFFECT("10027008","\"breathe\"")) && command.rgb==0x990000 && command.effect==SIGNAL_BREATHE);
    assert(PARSE(EFFECT("1","\"steady\"")) && command.effect==SIGNAL_STEADY);
    assert(!PARSE(EFFECT("-1","\"breathe\"")));
    assert(!PARSE(EFFECT("0","\"steady\"")));
    assert(!PARSE(EFFECT("42","true")));
    assert(!PARSE(EFFECT("42","1")));
    assert(!PARSE(EFFECT("42","null")));
    assert(!PARSE(EFFECT("42","\"\"")));
    assert(!PARSE(EFFECT("42","\"BREATHE\"")));
    assert(!PARSE(EFFECT("42","\"breathe\\u0000bad\"")));
    assert(!PARSE(EFFECT("42","\"breathe\",\"effect\":\"steady\"")));
    assert(!PARSE(EFFECT("42","\"breathe\",\"extra\":true")));
    assert(PARSE(CMD("2","16777215")) && command.rgb==0xffffff && command.effect==SIGNAL_LEGACY);
    assert(!strcmp(command.boot,BOOT) && !strcmp(command.id,ID) && command.revision==2);
    assert(signal_accept_command(&command,BOOT,2,""));
    assert(!signal_accept_command(&command,"deadbeefdeadbeef",2,""));
    assert(!signal_accept_command(&command,BOOT,3,""));
    assert(!signal_accept_command(&command,BOOT,2,ID));
    assert(!PARSE(CMD("-1","1")));
    assert(!PARSE(CMD("2147483647","1")));
    assert(!PARSE(CMD("0","-2")));
    assert(!PARSE(CMD("0","16777216")));
    assert(!PARSE(CMD("0","0.25")));
    assert(!PARSE(CMD("0","true")));
    assert(!PARSE(CMD("0","\"1\"")));
    assert(!PARSE(CMD("0","1") "x"));
    assert(!PARSE(CMD("0","1") "\0"));
    assert(!PARSE(CMD("0","[1]")));
    assert(!PARSE(BASE "\"revision\":0,\"rgb\":1,\"rgb\":2}"));
    assert(!PARSE(BASE "\"revision\":0,\"rgb\":1,\"model\":\"extra\"}"));
    assert(!PARSE(BASE "\"revision\":0}"));
    assert(!PARSE("{\"id\":\"" BOOT "\",\"bootID\":\"" BOOT "\",\"revision\":1,\"rgb\":1}"));
    assert(!PARSE("{\"id\":\"" ID "\\u0000x\",\"bootID\":\"" BOOT "\",\"revision\":1,\"rgb\":1}"));
    puts("Signal local command schema, account binding, revision and replay checks passed");
}
