/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <limits.h>
#include <stdio.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint64_t u64;
#define BIT(n) (1U<<(n))
#define GENMASK(h,l) ((UINT32_MAX>>(31-(h))) & (UINT32_MAX<<(l)))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
static u64 div_u64(u64 value, u32 divisor) { return value/divisor; }
/* ACTUAL */
static struct shiba_hsi0_clock_state captured(void)
{
    struct shiba_hsi0_clock_state s={.pll={0xa0c80401,0},.mux_alt=0x10,
        .mux_noc=1,.mux_ref=0,.div_usb=31,.div_eusb=1};
    for(unsigned int i=0;i<ARRAY_SIZE(s.gate);i++)s.gate[i]=BIT(21);
    for(unsigned int i=0;i<ARRAY_SIZE(s.qch);i++)s.qch[i]=2;
    return s;
}
int main(void)
{
    struct shiba_hsi0_clock_state s=captured();
    unsigned long rates[SHIBA_HSI0_USB2_CLOCK_COUNT];
    unsigned int cases=0;
    assert(!shiba_hsi0_clock_rates(&s,24576000,217000000,rates));
    assert(rates[SHIBA_HSI0_USB2_REF]==19200000);
    assert(rates[SHIBA_HSI0_USB2_LINK]==217000000);
    assert(rates[SHIBA_HSI0_EUSB_APB]==108500000);
    assert(rates[SHIBA_HSI0_BUS]==217000000);cases++;
    /* Different real inputs must change reported rates: no fixed aliases. */
    assert(!shiba_hsi0_clock_rates(&s,26000000,123456000,rates));
    assert(rates[SHIBA_HSI0_USB2_REF]==20312500 && rates[SHIBA_HSI0_BUS]==123456000);cases++;
    for(unsigned int usb=0;usb<64;usb++)
    for(unsigned int eusb=0;eusb<4;eusb++){
        s=captured();s.div_usb=usb;s.div_eusb=eusb;
        assert(!shiba_hsi0_clock_rates(&s,24576000,217000000,rates));
        assert(rates[SHIBA_HSI0_USB2_REF]==614400000UL/(usb+1));
        assert(rates[SHIBA_HSI0_EUSB_APB]==217000000UL/(eusb+1));cases++;
    }
    for(unsigned int gate=0;gate<11;gate++)
    for(unsigned int mode=0;mode<8;mode++){
        s=captured();s.gate[gate]=((mode&1)?BIT(21):0)|((mode&2)?BIT(20):0)|((mode&4)?BIT(28):0);
        bool expected=(mode&1) && ((mode&2)||!(mode&4));
        assert((shiba_hsi0_clock_rates(&s,24576000,217000000,rates)==0)==expected);cases++;
    }
    for(unsigned int qch=0;qch<5;qch++)
    for(unsigned int bits=0;bits<8;bits++){
        s=captured();s.qch[qch]=bits;
        assert((shiba_hsi0_clock_rates(&s,24576000,217000000,rates)==0)==(bits==2));cases++;
    }
    for(unsigned int phase=0;phase<17;phase++){
        s=captured();unsigned long osc=24576000,alt=217000000;
        switch(phase){
        case 0:osc=0;break;case 1:alt=0;break;
        case 2:s.mux_alt=0;break;case 3:s.mux_noc=0;break;case 4:s.mux_ref=1;break;
        case 5:s.mux_alt|=BIT(16);break;case 6:s.mux_noc|=BIT(16);break;
        case 7:s.mux_ref|=BIT(16);break;case 8:s.div_usb|=BIT(16);break;
        case 9:s.div_eusb|=BIT(16);break;case 10:s.pll[0]&=~BIT(31);break;
        case 11:s.pll[0]&=~BIT(29);break;case 12:s.pll[1]=1;break;
        case 13:s.pll[0]&=~GENMASK(13,8);break;case 14:s.pll[0]&=~GENMASK(25,16);break;
        case 15:s.pll[0]|=7;break;case 16:osc=ULONG_MAX;break;
        }
        assert(shiba_hsi0_clock_rates(&s,osc,alt,rates)<0);cases++;
    }
    printf("HSI0 actual-C rate/route cases: %u passed (UBSan)\n",cases);
}
