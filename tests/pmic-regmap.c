#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
#define BITS_TO_BYTES(n) (((n)+7)/8)
/* ACTUAL INTERFACE */
struct regmap_bus {
    int (*write)(void *, const void *, size_t);
    int (*read)(void *, const void *, size_t, void *, size_t);
    int (*reg_update_bits)(void *, unsigned int, unsigned int, unsigned int);
    size_t max_raw_read, max_raw_write;
};
struct regmap_range {unsigned int range_min, range_max;};
struct regmap_access_table {const struct regmap_range *yes_ranges, *no_ranges;unsigned int n_yes_ranges, n_no_ranges;};
struct regmap_config {unsigned int max_register;const struct regmap_access_table *rd_table, *wr_table;};
static bool regmap_reg_in_range(unsigned int reg,const struct regmap_range *range)
{return reg >= range->range_min && reg <= range->range_max;}
/* ACTUAL RANGE */
/* ACTUAL BUS */

enum opcode { READ, WRITE, BULK_READ, BULK_WRITE, UPDATE };
static struct {
    enum opcode op;
    unsigned calls, channel, type, reg, speedy, count, value, mask;
    u8 bytes[8];
    int result;
} seen;
static struct acpm_handle handle;
static int record(enum opcode op,struct acpm_handle *h,unsigned channel,u8 type,u8 reg,u8 speedy,unsigned count)
{
    assert(h==&handle);
    seen.calls++;seen.op=op;seen.channel=channel;seen.type=type;
    seen.reg=reg;seen.speedy=speedy;seen.count=count;
    return seen.result;
}
static int read_reg(struct acpm_handle *h,unsigned ch,u8 type,u8 reg,u8 speedy,u8 *out)
{
    int ret=record(READ,h,ch,type,reg,speedy,1);
    if(!ret)*out=0xfc;
    return ret;
}
static int write_reg(struct acpm_handle *h,unsigned ch,u8 type,u8 reg,u8 speedy,u8 value)
{seen.value=value;return record(WRITE,h,ch,type,reg,speedy,1);}
static int bulk_read(struct acpm_handle *h,unsigned ch,u8 type,u8 reg,u8 speedy,u8 count,u8 *out)
{
    int ret=record(BULK_READ,h,ch,type,reg,speedy,count);
    if(!ret)memset(out,0xfc,count);
    return ret;
}
static int bulk_write(struct acpm_handle *h,unsigned ch,u8 type,u8 reg,u8 speedy,u8 count,const u8 *values)
{assert(count<=8);memcpy(seen.bytes,values,count);seen.value=values[0];return record(BULK_WRITE,h,ch,type,reg,speedy,count);}
static int update_reg(struct acpm_handle *h,unsigned ch,u8 type,u8 reg,u8 speedy,u8 value,u8 mask)
{seen.value=value;seen.mask=mask;return record(UPDATE,h,ch,type,reg,speedy,1);}
static const struct acpm_ops ops={.pmic={.read_reg=read_reg,.write_reg=write_reg,
    .bulk_read=bulk_read,.bulk_write=bulk_write,.update_reg=update_reg}};
static void reset(int result){memset(&seen,0,sizeof(seen));seen.result=result;handle.ops=&ops;}
int main(void)
{
    struct sec_pmic_acpm_shared_bus_context shared={.acpm=&handle,.acpm_chan_id=2,.speedy_channel=0};
    struct sec_pmic_acpm_bus_context ctx={.shared=&shared,.type=SEC_PMIC_ACPM_ACCESSTYPE_PMIC};
    u8 reg=0x3d,value=0;
    reset(0);assert(sec_pmic_acpm_regmap_bus.read(&ctx,&reg,1,&value,1)==0);
    if(seen.op!=READ)fprintf(stderr,"count-one regmap read used opcode%d; expected READ%d\n",seen.op,READ);
    assert(seen.calls==1 && seen.op==READ && seen.channel==2 && seen.type==1 && seen.reg==0x3d && !seen.speedy && value==0xfc);
    u8 request[]={0x3d,0xfc};
    reset(0);assert(sec_pmic_acpm_regmap_bus.write(&ctx,request,sizeof(request))==0);
    if(seen.op!=WRITE)fprintf(stderr,"count-one regmap write used opcode%d; expected WRITE%d\n",seen.op,WRITE);
    assert(seen.calls==1 && seen.op==WRITE && seen.channel==2 && seen.type==1 && seen.reg==0x3d && !seen.speedy && seen.value==0xfc);
    unsigned cases=2;
    const unsigned types[]={SEC_PMIC_ACPM_ACCESSTYPE_COMMON,SEC_PMIC_ACPM_ACCESSTYPE_PMIC,
        SEC_PMIC_ACPM_ACCESSTYPE_RTC,SEC_PMIC_ACPM_ACCESSTYPE_METER};
    for(unsigned t=0;t<4;t++)for(unsigned speedy=0;speedy<2;speedy++)
    for(unsigned ch=2;ch<=5;ch+=3)for(unsigned r=0;r<256;r++){
        ctx.type=types[t];shared.speedy_channel=speedy;shared.acpm_chan_id=ch;reg=r;
        reset(0);assert(sec_pmic_acpm_regmap_bus.read(&ctx,&reg,1,&value,1)==0);
        assert(seen.calls==1 && seen.op==READ && seen.type==types[t] && seen.reg==r &&
            seen.speedy==speedy && seen.channel==ch && seen.count==1 && value==0xfc);cases++;
        request[0]=r;request[1]=255-r;
        reset(0);assert(sec_pmic_acpm_regmap_bus.write(&ctx,request,2)==0);
        assert(seen.calls==1 && seen.op==WRITE && seen.type==types[t] && seen.reg==r &&
            seen.speedy==speedy && seen.channel==ch && seen.count==1 && seen.value==255-r);cases++;
    }
    ctx.type=SEC_PMIC_ACPM_ACCESSTYPE_PMIC;shared.speedy_channel=0;shared.acpm_chan_id=2;
    reg=0x3d;u8 writebuf[9]={0x3d,1,2,3,4,5,6,7,8},out[10];
    for(unsigned n=2;n<=8;n++){
        memset(out,0x55,sizeof(out));reset(0);
        assert(sec_pmic_acpm_regmap_bus.read(&ctx,&reg,1,out+1,n)==0);
        assert(seen.calls==1 && seen.op==BULK_READ && seen.count==n && seen.reg==reg);
        assert(out[0]==0x55 && out[n+1]==0x55);
        for(unsigned j=1;j<=n;j++)assert(out[j]==0xfc);
        cases++;
        reset(0);assert(sec_pmic_acpm_regmap_bus.write(&ctx,writebuf,n+1)==0);
        assert(seen.calls==1 && seen.op==BULK_WRITE && seen.count==n && seen.reg==reg);
        assert(!memcmp(seen.bytes,writebuf+1,n));cases++;
    }
    const size_t invalid_write[]={0,1,10,SIZE_MAX};
    for(unsigned n=0;n<4;n++){
        reset(0);assert(sec_pmic_acpm_regmap_bus.write(&ctx,NULL,invalid_write[n])==-EINVAL);
        assert(!seen.calls);cases++;
    }
    for(unsigned rs=0;rs<=2;rs++)for(unsigned vs=0;vs<=9;vs++){
        if(rs==1 && vs>=1 && vs<=8)continue;
        reset(0);assert(sec_pmic_acpm_regmap_bus.read(&ctx,NULL,rs,NULL,vs)==-EINVAL);
        assert(!seen.calls);cases++;
    }
    const int errors[]={-EIO,-ETIMEDOUT,-EAGAIN,-EACCES,-EOPNOTSUPP};
    for(unsigned e=0;e<5;e++)for(unsigned n=1;n<=8;n++){
        reset(errors[e]);assert(sec_pmic_acpm_regmap_bus.read(&ctx,&reg,1,out,n)==errors[e]);
        assert(seen.calls==1 && seen.op==(n==1?READ:BULK_READ));cases++;
        reset(errors[e]);assert(sec_pmic_acpm_regmap_bus.write(&ctx,writebuf,n+1)==errors[e]);
        assert(seen.calls==1 && seen.op==(n==1?WRITE:BULK_WRITE));cases++;
    }
    for(unsigned e=0;e<6;e++){
        int result=e?errors[e-1]:0;
        reset(result);assert(sec_pmic_acpm_regmap_bus.reg_update_bits(&ctx,0x123d,0x3f,0x3c)==result);
        assert(seen.calls==1 && seen.op==UPDATE && seen.reg==0x3d && seen.type==1 &&
            seen.channel==2 && seen.speedy==0 && seen.value==0x3c && seen.mask==0x3f);cases++;
    }
    assert(sec_pmic_acpm_regmap_bus.max_raw_read==8 && sec_pmic_acpm_regmap_bus.max_raw_write==8);cases++;
    printf("PMIC regmap: %u actual-C dispatch/boundary cases pass (UBSan)\n",cases);
    return 0;
}
