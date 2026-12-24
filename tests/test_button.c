/* Host tests of the button, output limits and pairing state machine. */
#include <assert.h>
#include <stdio.h>
#include "../firmware/main/protocol.h"
#include "../firmware/main/button.h"
#include "../firmware/main/pairing.h"

static void down(signal_button_t *b, uint32_t t, int generation, bool lit) {
    assert(!signal_tap(b,true,t,generation,lit));
    assert(!signal_tap(b,true,t+30,generation,lit));
}
static bool release(signal_button_t *b, uint32_t t, int generation, bool lit) {
    assert(!signal_tap(b,false,t,generation,lit));
    assert(!signal_tap(b,false,t+20,generation,lit));
    return signal_tap(b,false,t+30,generation,lit);
}

static void test_short_toggle(void) {
    signal_button_t b={0};
    assert(!release(&b,0,0,false));
    assert(signal_light_action(false,false,true,false)==SIGNAL_KEEP);
    down(&b,100,1,true);
    assert(signal_light_action(true,false,release(&b,220,1,true),false)==SIGNAL_HIDE);
    down(&b,310,2,true);  /* A hidden alert still has a short-press action. */
    assert(signal_light_action(false,true,release(&b,390,2,true),false)==SIGNAL_RECALL);
    assert(signal_light_action(false,true,false,false)==SIGNAL_KEEP);
    down(&b,520,3,true);
    assert(signal_light_action(true,false,release(&b,620,3,true),true)==SIGNAL_EXPIRE);
    down(&b,730,4,true);
    assert(!release(&b,830,5,true)); /* A fresh alert supersedes a pending recall. */
    down(&b,900,6,true);
    assert(!release(&b,970,7,false)); /* Remote off cancels a pending recall. */
    down(&b,1100,8,true);
    assert(!signal_press(&b,true,6100,8,true) && b.held);
    assert(!signal_press(&b,false,6120,8,true));
    assert(signal_press(&b,false,6150,8,true)==SIGNAL_PRESS_LONG);
}

static void test_gpio(void) {
#if CONFIG_IDF_TARGET_ESP32S3
    const int allowed[]={48,38,21,47,1,2,5,6,7,8,9,10,11,12,14,15,16,17,18};
#elif CONFIG_IDF_TARGET_ESP32C3
    const int allowed[]={8,7,10,1,3,4,5,6};
#elif CONFIG_IDF_TARGET_ESP32C6
    const int allowed[]={8,2,3,10,11,18,19,20,21,22,23};
#else
    const int allowed[]={27,3,4};
#endif
    assert(allowed[0]==SIGNAL_DEFAULT_PIN);
    for (int pin=-1; pin<=64; ++pin) {
        bool valid=false;
        for (size_t j=0; j<sizeof(allowed)/sizeof(*allowed); ++j)
            if (allowed[j]==pin) valid=true;
        assert(signal_pin(pin)==valid && signal_limits(pin,3,0)==valid);
        signal_pair_t pair={.window_end=300000};
        assert(signal_arm(&pair,1,"0123456789abcdef0123456789abcdef",pin,100)==valid);
        if (valid) assert(pair.pin==pin);
    }
}

static void test_color(void) {
    const struct {uint32_t rgb; int cap; uint8_t grb[3];} examples[]={
        {0xff3b30,3,{0,3,0}}, {0xff0000,3,{0,3,0}}, {0x00ff00,3,{3,0,0}},
        {0x0000ff,3,{0,0,3}}, {0x000000,3,{0,0,0}}, {0xffffff,3,{3,3,3}},
        {0x808080,3,{2,2,2}}, {0x010101,3,{1,1,1}}, {0xff0080,3,{0,3,1}},
        {0xff0080,32,{0,32,7}}, {0x800040,32,{0,16,3}}, {0x010000,3,{0,1,0}},
        {0x000001,1,{0,0,1}}, {0xfe0100,1,{0,1,0}}, {0x00ffff,32,{32,0,32}}
    };
    uint8_t out[3];
    for (size_t i=0;i<sizeof(examples)/sizeof(*examples);++i) {
        signal_grb(examples[i].rgb,examples[i].cap,out);
        assert(!memcmp(out,examples[i].grb,3));
    }
}

static void test_long_press(void) {
    signal_button_t b={0};
    down(&b,0,0,false);
    assert(!release(&b,5100,0,false)); /* held at boot never arms */
    down(&b,5500,0,false);
    assert(!signal_press(&b,false,10499,0,false));
    assert(!signal_press(&b,false,10529,0,false));
    assert(!b.held);
    down(&b,11000,1,true);
    assert(!signal_press(&b,true,15999,2,false) && !b.held);
    assert(!signal_press(&b,true,16000,2,false)); /* wait for release */
    assert(b.held);
    assert(!signal_press(&b,false,16000,2,false));
    assert(signal_press(&b,false,16030,2,false)==SIGNAL_PRESS_LONG);
    assert(!b.held);
    assert(!signal_press(&b,false,16100,2,false));
    down(&b,UINT32_MAX-3000u,2,false);
    assert(!signal_press(&b,false,2010,2,false));
    assert(signal_press(&b,false,2040,2,false)==SIGNAL_PRESS_LONG);
}

static void test_pairing_start(void) {
    for (unsigned i=0;i<2;++i) {
        signal_start_t normal=i?SIGNAL_RECONNECT:SIGNAL_WAIT;
        uint32_t marker=SIGNAL_PAIR_BOOT;
        assert(signal_start(false,&marker,i)==normal && !marker);
        assert(signal_start(true,&marker,i)==normal);
        marker=SIGNAL_PAIR_BOOT;
        assert(signal_start(true,&marker,i)==SIGNAL_PAIR && !marker);
        assert(signal_start(true,&marker,i)==normal); /* request consumed once */
    }
    assert(SIGNAL_PAIR_HOLD_MS==5000 && SIGNAL_PAIR_WINDOW_MS==180000);
    assert(signal_wait_frame(0)==SIGNAL_NEEDS_SETUP_RGB);
    assert(signal_wait_frame(1600)==0x010101);
    for (unsigned t=0;t<3200;++t) {
        unsigned frame=signal_wait_frame(t);
        assert(frame>=0x010101 && frame<=0x0a0a0a);
        assert(frame==(frame&255u)*0x010101u);
        assert(frame==signal_wait_frame(3200-t) && frame==signal_wait_frame(t+3200));
        if (t<1600) assert(frame>=signal_wait_frame(t+1));
    }
    assert(signal_pair_frame(PAIR_IDLE,0)==1);
    assert(signal_pair_frame(PAIR_IDLE,1200)==48);
    for (unsigned t=0;t<2400;++t) {
        unsigned frame=signal_pair_frame(PAIR_IDLE,t);
        assert(frame>=1 && frame<=48);
        assert(frame==signal_pair_frame(PAIR_ARMED,t));
        assert(frame==signal_pair_frame(PAIR_CONFIRMED,t+2400));
        assert(frame==signal_pair_frame(PAIR_IDLE,2400-t));
    }
    assert(signal_pair_frame(PAIR_JOINING,249)==0x181000);
    assert(!signal_pair_frame(PAIR_JOINING,250));
    assert(signal_pair_frame(PAIR_WIFI_ERROR,0)==0x200000);
    assert(!signal_pair_frame(PAIR_WIFI_ERROR,150));
    assert(signal_pair_frame(PAIR_WIFI_ERROR,300)==0x200000);
    assert(!signal_pair_frame(PAIR_WIFI_ERROR,450));
    signal_pair_t p={.window_end=SIGNAL_PAIR_WINDOW_MS};
    const char *nonce="0123456789abcdef0123456789abcdef";
    assert(signal_arm(&p,1,nonce,SIGNAL_DEFAULT_PIN,179900));
    assert(signal_phone_confirm(&p,1,nonce,179950));
    assert(signal_may_join(&p,1,nonce,179999));
    assert(!signal_may_join(&p,1,nonce,180000));
}

static int component(uint32_t rgb,unsigned index) {
    return (rgb>>(8*index))&255;
}

static void test_intro(void) {
    assert(signal_intro_start(SIGNAL_WAIT,false,false)==INTRO_COLOR_TO_WAIT);
    assert(signal_intro_start(SIGNAL_RECONNECT,false,false)==INTRO_COLOR);
    assert(signal_intro_start(SIGNAL_PAIR,true,false)==INTRO_OFF);
    assert(signal_intro_start(SIGNAL_PAIR,true,true)==INTRO_OFF);
    assert(signal_intro_start(SIGNAL_WAIT,true,false)==INTRO_WAIT);
    assert(signal_intro_start(SIGNAL_RECONNECT,true,false)==INTRO_OFF);
    assert(signal_intro_start(SIGNAL_REGISTER,true,false)==INTRO_REGISTER);
    assert(signal_intro_start(SIGNAL_RECONNECT,false,true)==INTRO_REGISTER);
    assert(SIGNAL_INTRO_MS==60000 && SIGNAL_FADE_MS==10000);
    /* Both power-on paths start immediately. Bound every PWM step and compare
       the five cycles up to the point where the last one starts to fade. */
    for (uint32_t t=0;t<60000;t++) {
        uint32_t normal=signal_intro_frame(INTRO_COLOR,t);
        uint32_t fresh=signal_intro_frame(INTRO_COLOR_TO_WAIT,t);
        uint32_t next=signal_intro_frame(INTRO_COLOR,t+1);
        uint32_t next_fresh=signal_intro_frame(INTRO_COLOR_TO_WAIT,t+1);
        assert(normal && fresh && !signal_intro_frame(INTRO_OFF,t));
        if (t<=50000) {
            assert(normal==fresh && normal==signal_intro_frame(INTRO_COLOR,t%12000));
            assert(normal!=signal_intro_frame(INTRO_COLOR,(t+2000)%12000));
        }
        for (unsigned c=0;c<3;c++) {
            assert(component(normal,c)<=26 && component(fresh,c)<=26);
            int a=component(next,c)-component(normal,c);
            int b=component(next_fresh,c)-component(fresh,c);
            assert(a>=-2 && a<=2 && b>=-2 && b<=2);
        }
    }
    assert(signal_intro_frame(INTRO_COLOR,60000)==0);
    assert(signal_intro_frame(INTRO_COLOR,UINT64_C(1)<<32)==0);
    for (unsigned t=0;t<3200;t++) {
        assert(signal_intro_frame(INTRO_COLOR_TO_WAIT,60000+t)==signal_wait_frame(t));
        assert(signal_intro_frame(INTRO_WAIT,t)==signal_wait_frame(t));
    }
}

static void test_registration(void) {
    uint32_t mark=SIGNAL_REGISTER_BOOT;
    assert(signal_start(false,&mark,true)==SIGNAL_RECONNECT && !mark);
    mark=SIGNAL_REGISTER_BOOT;
    assert(signal_start(true,&mark,false)==SIGNAL_WAIT && !mark);
    mark=SIGNAL_REGISTER_BOOT;
    assert(signal_start(true,&mark,true)==SIGNAL_REGISTER && !mark);
    assert(signal_start(true,&mark,true)==SIGNAL_RECONNECT);
    assert(signal_pair_frame(PAIR_JOINED,0)==0x001419);
    assert(signal_pair_frame(PAIR_JOINED,1000)==0x000405);
    assert(SIGNAL_JOIN_GRACE_MS==6000 && SIGNAL_REGISTRATION_MS==45000);
    for (uint32_t t=0;t<45000;t++) {
        uint32_t frame=signal_pair_frame(PAIR_JOINED,t);
        assert(frame==signal_pair_frame(PAIR_JOINED,t%2000));
        assert(frame==signal_pair_frame(PAIR_JOINED,2000-t%2000));
        assert(component(frame,2)==0);
        assert(component(frame,1)>=4 && component(frame,1)<=20);
        assert(component(frame,0)>=5 && component(frame,0)<=25);
        if (t>=6000) assert(signal_intro_frame(INTRO_REGISTER,t-6000)==frame);
    }
    assert(!signal_intro_frame(INTRO_REGISTER,39000));
    assert(!signal_intro_frame(INTRO_REGISTER,UINT64_C(1)<<32));
}

static void test_pairing(void) {
    const char *a="0123456789abcdef0123456789abcdef";
    const char *b="ba9876543210fedcba9876543210fedc";
    int pin=SIGNAL_DEFAULT_PIN;
    assert(signal_pin(pin));
    assert(signal_ble_endpoint("proto-ver") && signal_ble_endpoint("prov-session"));
    assert(signal_ble_endpoint("prov-scan") && signal_ble_endpoint("lightsmart"));
    assert(!signal_ble_endpoint("prov-config") && !signal_ble_endpoint("prov-ctrl"));
    assert(!signal_ble_endpoint("unknown"));
    signal_pair_t p={.window_end=300000};
    assert(!signal_confirm(&p,0));
    assert(!signal_arm(&p,1,"123",pin,1));
    assert(!signal_arm(&p,1,"0123456789ABCDEF0123456789abcdef",pin,1));
    assert(!signal_arm(&p,1,a,SIGNAL_BUTTON_GPIO,1));
    assert(signal_arm(&p,1,a,pin,100));
    assert(!signal_may_join(&p,1,a,101));
    signal_pair_t phone=p;
    assert(!signal_phone_confirm(&phone,2,a,102));
    assert(!signal_phone_confirm(&phone,1,b,103));
    assert(signal_phone_confirm(&phone,1,a,104));
    assert(signal_may_join(&phone,1,a,105));
    assert(signal_phone_confirm(&phone,1,a,106) && phone.deadline==180104);
    assert(!signal_phone_confirm(&phone,1,a,180104));
    signal_disconnect(&phone);
    assert(!signal_phone_confirm(&phone,1,a,107));
    assert(signal_arm(&p,1,a,pin,1000) && p.deadline==60100 && p.generation==1);
    assert(!signal_arm(&p,2,a,pin,2000));
    assert(!signal_confirm(&p,60100));
    assert(!signal_phone_confirm(&p,1,a,60100));
    signal_disconnect(&p);
    assert(!signal_confirm(&p,60200));
    assert(signal_arm(&p,1,a,pin,60300));
    signal_button_t key={0};
    assert(!release(&key,60400,p.generation,true));
    down(&key,60500,p.generation,true);
    assert(signal_arm(&p,1,b,pin,60600));
    assert(!release(&key,60700,p.generation,true)); /* arm changed while pressed */
    assert(!signal_authorized(&p,1,a));
    assert(signal_confirm(&p,60800));
    assert(!signal_arm(&p,1,a,pin,60801));
#if CONFIG_IDF_TARGET_ESP32S3 || CONFIG_IDF_TARGET_ESP32C3
    signal_pair_t changed=p;
    assert(signal_arm(&changed,1,a,pin==48?38:7,60801));
    assert(!signal_may_join(&changed,1,b,60802));
    assert(!signal_may_join(&changed,1,a,60802));
    assert(signal_confirm(&changed,60803));
    assert(signal_may_join(&changed,1,a,60804));
#endif
    assert(signal_may_join(&p,1,b,60801));
    assert(!signal_may_join(&p,2,b,60801));
    assert(!signal_may_join(&p,1,a,60801));
    assert(!signal_may_join(&p,1,b,240800));
    p.phase=PAIR_JOINING;
    assert(!signal_may_join(&p,1,b,61000));
    p.phase=PAIR_WIFI_ERROR;
    assert(signal_may_join(&p,1,b,62000));
    signal_disconnect(&p);
    assert(!signal_may_join(&p,1,b,63000)); /* reused BLE connection handle */
    assert(signal_arm(&p,1,a,pin,280000));
    assert(signal_confirm(&p,281000));
    assert(!signal_may_join(&p,1,a,300000));
    p.phase=PAIR_QUEUED;
    signal_disconnect(&p);
    assert(p.phase==PAIR_QUEUED && !signal_authorized(&p,1,a));
    assert(!signal_arm(&p,1,a,pin,300000));
}

static void test_fields(void) {
    const char *ssid="家庭网络",*pw="testpass",*ticket="ABCD01234567";
    assert(signal_network(ssid,pw,"cn",ticket,false,false));
    assert(signal_network(ssid,pw,"us",ticket,false,false));
    assert(!signal_network(ssid,pw,"uk",ticket,false,false));
    assert(!signal_network("",pw,"cn",ticket,false,false));
    assert(!signal_network("家庭网络家庭网络家庭网络",pw,"cn",ticket,false,false));
    assert(!signal_network(ssid,"test","cn",ticket,false,false));
    assert(!signal_network(ssid,"0123456789012345678901234567890123456789012345678901234567890123","us",ticket,false,false));
    assert(!signal_network(ssid,pw,"cn","",false,false));
    assert(!signal_network(ssid,pw,"cn","abcd01234567",false,false));
    assert(!signal_network(ssid,pw,"cn","ABCD0123456Z",false,false));
    assert(!signal_network(ssid,pw,"cn",ticket,true,false));
    assert(!signal_network(ssid,pw,"cn","",true,true));
    assert(signal_network(ssid,pw,"us","",true,true));
    assert(signal_network(ssid,pw,"cn","",true,false));
#define FLAT(s) signal_flat_json((const uint8_t *)(s),sizeof(s)-1)
    assert(FLAT("{\"get\":\"identity\"}"));
    assert(FLAT("{\"ssid\":\"\\\"[{\\\"\"}"));
    assert(FLAT("{\"ssid\":\"\\\\u0000\"}"));
    assert(!FLAT("{\"ssid\":\"\\u0000\"}"));
    assert(!FLAT("{\"ssid\":\"\0\"}"));
    assert(!FLAT("{\"set\":{\"a\":\"b\"}}"));
    assert(!FLAT("{\"set\":[]}"));
    assert(!FLAT("{\"ssid\":\"abc\\"));
    assert(!signal_flat_json((const uint8_t *)"{}",513));
#undef FLAT
}

int main(void) {
    test_gpio();
    test_color();
    test_long_press();
    test_short_toggle();
    test_pairing_start();
    test_intro();
    test_registration();
    test_pairing();
    test_fields();
    signal_button_t b={0};
    down(&b,0,1,true);
    assert(!release(&b,200,1,true)); /* held at reset */
    assert(!signal_tap(&b,true,300,1,true));
    assert(!release(&b,320,1,true)); /* bounce */
    down(&b,400,1,true);
    assert(!signal_tap(&b,false,471,1,true));
    assert(!signal_tap(&b,true,481,1,true));
    assert(release(&b,500,1,true));
    assert(!signal_tap(&b,false,600,1,true));
    down(&b,700,2,false);
    assert(!release(&b,790,2,false)); /* already dark */
    down(&b,900,3,true);
    assert(!release(&b,1000,4,true)); /* a new alert arrived while held */
    down(&b,1100,4,true);
    assert(!release(&b,2300,4,true)); /* no long press command */
    down(&b,2400,5,true);
    assert(!release(&b,2600,5,false)); /* timeout */
    down(&b,2800,6,true);
    assert(release(&b,2930,6,true));
    down(&b,UINT32_MAX-50,7,true);
    assert(release(&b,60,7,true)); /* elapsed time across a tick wrap */
    assert(!signal_pin(SIGNAL_BUTTON_GPIO));
    for(int limit=1;limit<=32;++limit)
        for(int value=0;value<=255;++value){
            int output=signal_scale(value,value,limit);
            assert(output<=limit && ((output!=0)==(value!=0)));
        }
    printf("%s BOOT GPIO%d, debounce, limits, power-on, pairing and registration passed\n",SIGNAL_CHIP,SIGNAL_BUTTON_GPIO);
    return 0;
}
