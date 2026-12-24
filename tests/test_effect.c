// SPDX-License-Identifier: MIT
/* Standalone host tests of the PWM envelope, channel order and selection semantics. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../firmware/main/effect.h"

static void test_choice(void) {
    signal_choice_t s=SIGNAL_DEFAULT_CHOICE;
    assert(s.rgb==0x993400 && s.effect==SIGNAL_STEADY);
    assert(signal_ceiling(s.effect,3)==255);
    for (int i=0;i<3;i++) {
        signal_effect_t effect=(signal_effect_t)i;
        s=signal_choice(s,0x990000,effect);
        assert(s.effect==effect && s.rgb==0x990000);
        assert(signal_ceiling(effect,3)==(i==0?3:255));
        assert(!strcmp(signal_effect_name(effect),i==2?"breathe":"steady"));
        s=signal_choice(s,0,SIGNAL_LEGACY);
        assert(s.rgb==0x990000 && s.effect==effect);
        s=signal_choice(s,-1,SIGNAL_LEGACY);
        assert(s.rgb==0x990000 && s.effect==effect);
    }
    s=signal_choice(s,0xff3b30,SIGNAL_LEGACY);
    assert(s.effect==SIGNAL_LEGACY && signal_ceiling(s.effect,32)==32);
}

static void test_frames(void) {
    uint8_t peak[3],frame[3],next[3];
    signal_grb(0x990000,255,peak);
    assert(signal_frame_rgb(peak)==0x990000);
    signal_breathe(peak,0,frame);
    assert(signal_frame_rgb(frame)==0x990000);
    signal_breathe(peak,2000000,frame);
    assert(signal_frame_rgb(frame)==0);
    int previous=153*8;
    for (int ms=0;ms<4000;ms+=10) {
        int sum=0;
        for (int i=0;i<8;i++) {
            uint64_t when=(uint64_t)ms*1000+i*SIGNAL_FRAME_US;
            signal_breathe(peak,when,frame);
            assert(!frame[0] && !frame[2] && frame[1]<=153);
            signal_breathe(peak,when+1000000ULL*SIGNAL_PERIOD_US,next);
            assert(!memcmp(frame,next,3));
            sum+=frame[1];
        }
        /* One sample of tolerance for the dither phase near a threshold. */
        if (ms<2000) assert(sum<=previous+1);
        else assert(sum>=previous-1);
        if (ms==1000 || ms==3000) assert(sum>=605 && sum<=619);
        previous=sum;
    }
    signal_grb(0x123456,255,peak);
    assert(signal_frame_rgb(peak)==(((uint32_t)peak[1]<<16)|((uint32_t)peak[0]<<8)|peak[2]));
    for (int i=0;i<3;i++) {
        signal_grb(0xffu<<(8*i),255,peak);
        signal_breathe(peak,SIGNAL_PERIOD_US,frame);
        assert(signal_frame_rgb(frame)==(0xffu<<(8*i)));
    }
    /* Fractional output at the lowest nonzero setting must remain neutral. */
    signal_grb(0x010101,255,peak);
    int total=0;
    for (int i=0;i<8;i++) {
        signal_breathe(peak,1000000+i*SIGNAL_FRAME_US,frame);
        assert(frame[0]<=1 && frame[0]==frame[1] && frame[1]==frame[2]);
        total+=frame[0];
    }
    assert(total==4);
    signal_grb(0xffffff,255,peak);
    for (int i=0;i<SIGNAL_PERIOD_US;i+=SIGNAL_FRAME_US) {
        signal_breathe(peak,i,frame);
        assert(frame[0]==frame[1] && frame[1]==frame[2]);
    }
}

int main(void) {
    test_choice();
    test_frames();
    puts("Effect selection, power restore, 4 s PWM, low-light dithering and color purity passed");
}
