// SPDX-License-Identifier: MIT
/* Host protocol tests. Signature callbacks check the exact bytes the firmware signs. */
#include <assert.h>
#include "../firmware/main/region.h"

#define CODE "DIY-0123456789ABCDEF0123456789ABCDEF"
#define OWNER "abcdefff00112233abcdefff00112233"
#define REQUEST "aaaa0000111122223333444455556666"
#define POLL "0123456789abcdef0123456789abcdef"
#define MOCK_MAC POLL POLL
#define CONFIG(region,generation,owner) \
    "{\"version\":1,\"receipt\":null,\"configuration\":{\"region\":\"" region "\",\"generation\":" generation \
    ",\"requestID\":\"" REQUEST "\",\"bindingID\":\"" owner "\",\"signature\":\"" MOCK_MAC "\"}}"
#define RECEIPT(region,generation,request) \
    "{\"version\":1,\"configuration\":null,\"receipt\":{\"region\":\"" region "\",\"generation\":" generation \
    ",\"requestID\":\"" request "\",\"signature\":\"" MOCK_MAC "\"}}"
#define CONFIG_MSG "lightsmart-region-v1|" CODE "|" OWNER "|1|us|" REQUEST "|" POLL
#define RECEIPT_MSG "lightsmart-region-ack-v1|" CODE "|" OWNER "|1|us|" REQUEST "|" POLL
#define SUPERSEDE_MSG "lightsmart-region-v1|" CODE "|" OWNER "|2|cn|" REQUEST "|" POLL

static bool mac_matches(const char *message,const char *mac) {
    return !strcmp(mac,MOCK_MAC) && (!strcmp(message,CONFIG_MSG) || !strcmp(message,RECEIPT_MSG) ||
                                     !strcmp(message,SUPERSEDE_MSG));
}

static bool update(signal_region_t *r,const char *json,const char *poll) {
    cJSON *root=cJSON_Parse(json);
    assert(root);
    signal_region_t next;
    bool ok=signal_region_next(r,root,CODE,OWNER,poll,mac_matches,&next);
    if (ok) *r=next;
    cJSON_Delete(root);
    return ok;
}

int main(void) {
    signal_region_t r=signal_region_initial(false);
    assert(signal_region_valid(&r));
    assert(!signal_region_us(&r));
    assert(!strcmp(signal_region_url(false),"https://smart.c2345.com/api/v1/hardware/signal"));
    assert(!strcmp(signal_region_url(true),"https://smart-us.c2345.com/api/v1/hardware/signal"));
    char report[208];
    assert(signal_region_report(&r,POLL,report,sizeof(report)));
    assert(strstr(report,"\"generation\":0,\"requestID\":\"\",\"state\":\"ready\""));
    assert(!signal_region_report(&r,"",report,sizeof(report)));
    assert(!signal_region_report(&r,POLL,report,8));
    assert(!update(&r,"{}",POLL)); /* prior server versions */
    assert(!update(&r,CONFIG("us","1",REQUEST),POLL));
    assert(!update(&r,CONFIG("us","1",OWNER),REQUEST)); /* stale poll */
    assert(!update(&r,CONFIG("us","0",OWNER),POLL));
    assert(!update(&r,CONFIG("us","1.1",OWNER),POLL));
    assert(!update(&r,CONFIG("us","2147483647",OWNER),POLL));
    assert(!update(&r,CONFIG("eu","1",OWNER),POLL));
    assert(!update(&r,RECEIPT("us","1",REQUEST),POLL)); /* unsolicited receipt */
    assert(update(&r,CONFIG("us","1",OWNER),POLL));
    assert(r.state==REGION_TRYING && signal_region_us(&r) && !r.current_us);
    assert(signal_region_report(&r,POLL,report,sizeof(report)) && strstr(report,"\"state\":\"trying\""));
    assert(!update(&r,CONFIG("us","1",OWNER),POLL));
    assert(!update(&r,RECEIPT("cn","1",REQUEST),POLL));
    assert(!update(&r,RECEIPT("us","2",REQUEST),POLL));
    assert(!update(&r,RECEIPT("us","1",OWNER),POLL));
    assert(!update(&r,RECEIPT("us","1",REQUEST),REQUEST));
    signal_region_t reboot=r,timeout=r,newer=r;
    assert(signal_region_timeout(&reboot,0,0) && reboot.state==REGION_FAILED && !signal_region_us(&reboot));
    assert(!signal_region_timeout(&timeout,30000,29999));
    assert(signal_region_timeout(&timeout,30000,30000) && timeout.state==REGION_FAILED && !signal_region_us(&timeout));
    assert(signal_region_report(&timeout,POLL,report,sizeof(report)) && strstr(report,"\"state\":\"failed\""));
    assert(strstr(report,"\"region\":\"cn\",\"generation\":1,\"requestID\":\"" REQUEST "\""));
    assert(!update(&timeout,RECEIPT("us","1",REQUEST),POLL));
    assert(!update(&timeout,CONFIG("us","1",OWNER),POLL));
    assert(update(&newer,CONFIG("cn","2",OWNER),POLL) && newer.generation==2 && !signal_region_us(&newer));
    assert(!update(&newer,RECEIPT("us","1",REQUEST),POLL));
    assert(update(&r,RECEIPT("us","1",REQUEST),POLL));
    assert(signal_region_valid(&r) && r.state==REGION_READY && r.current_us && signal_region_us(&r));
    assert(!signal_region_timeout(&r,0,0));
    assert(!update(&r,CONFIG("us","1",OWNER),POLL));
    r.generation=SIGNAL_REGION_MAX;
    assert(signal_region_report(&r,POLL,report,sizeof(report)));
    r.magic=0;
    assert(!signal_region_valid(&r));
    puts("Signal region config, target receipt, supersession, timeout, reboot and stale response checks passed");
}
