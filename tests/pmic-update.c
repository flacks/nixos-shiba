#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <stdarg.h>

typedef uint32_t u32;
typedef unsigned long long u64;
typedef uint64_t resource_size_t;
#define __iomem
#define __init
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define BIT(n) (1U << (n))
#define NSEC_PER_SEC 1000000000ULL
#define NSEC_PER_MSEC 1000000ULL
#define min(a,b) ((a)<(b)?(a):(b))
#define IORESOURCE_MEM 0x200
/* Match the kernel namespace even though kernel includes are extracted out. */
#define current mock_get_current()
static void *mock_get_current(void){return NULL;}
#define late_initcall(fn)
#define wmb() do { assert(writes%8==4);barriers++; } while(0)
#define mb() do { assert(writes%8==6);barriers++; } while(0)
struct resource { resource_size_t start,end; unsigned long flags; };
struct device_node { unsigned id; };
static struct device_node nodes[2]={{0},{1}};
static u32 cmu[0x8000/4],mbox[0x1000/4],sram[0x58000/4];
static bool held[3],mapped[3],machine,irq_off,status_checked,time_checked;
static unsigned refs,ops,reads,writes,prints,barriers,cases,fault,stop_after,expire_after,change_after;
static unsigned tx_start,rx_start,polls,delay_response;
static u64 now,wdt;
static char last_output[1024],transaction_output[1024],write_output[1024];
static const unsigned co[]={0x800,0x1000,0x1004,0x1808,0x20d4,0x211c,0x30c8};
static const u32 cv[]={0xf11ff03f,1,0,0,0x200000,0x200000,2};
static const u32 descriptor[]={2,4,8,1,0x3c2e8,0x3c2ec,0x3c2f0,0,0,0,
    0x3c288,0x3c28c,0x3c290,5,16,2,0xa5100000,1};
static void output(const char *fmt,...)
{
    assert(!refs && !irq_off);
    for(unsigned i=0;i<3;i++) assert(!held[i] && !mapped[i]);
    va_list args;va_start(args,fmt);vsnprintf(last_output,sizeof(last_output),fmt,args);va_end(args);prints++;
    if(!strncmp(last_output,"transaction ",12))strcpy(transaction_output,last_output);
    if(!strncmp(last_output,"sample_complete sample=1 ",25))strcpy(write_output,last_output);
}
#define pr_info(...) output(__VA_ARGS__)
#define pr_warn(...) output(__VA_ARGS__)
static bool of_machine_is_compatible(const char *s)
{ assert(!strcmp(s,"google,ZUMA SHIBA"));return machine; }
static struct device_node *of_find_node_by_path(const char *s)
{
    unsigned id=!strcmp(s,"/acpm_ipc");
    assert(id || !strcmp(s,"/clock-controller@26040000"));
    if(fault==1+id*10)return NULL;
    refs++;return &nodes[id];
}
static void of_node_put(struct device_node *n){assert(refs);refs--;}
static bool of_device_is_available(struct device_node *n){return fault!=2+n->id*10;}
static bool of_device_is_compatible(struct device_node *n,const char *s)
{assert(!strcmp(s,n->id?"google,gs-acpm-ipc":"samsung,zuma-clock"));return fault!=3+n->id*10;}
static int of_property_read_u32(struct device_node *n,const char *s,u32 *v)
{assert(n->id && !strcmp(s,"initdata-base"));*v=fault==19?0xa004:0xa000;return fault==18?-EINVAL:0;}
static int of_address_to_resource(struct device_node *n,unsigned index,struct resource *r)
{
    assert(index<2 && (n->id || !index));
    r->start=!n->id?0x26040000:index?0x15700000:0x15110000;
    r->end=r->start+(!n->id?0x8000:index?0x58000:0x1000)-1;r->flags=IORESOURCE_MEM;
    if(fault==4+n->id*10)return -ERANGE;
    if(fault==5+n->id*10)r->start+=4;
    if(fault==6+n->id*10)r->end++;
    if(fault==7+n->id*10)r->flags=0x100;
    return 0;
}
static unsigned long resource_type(const struct resource *r){return r->flags&0x1f00;}
static resource_size_t resource_size(const struct resource *r){return r->end-r->start+1;}
static unsigned region(resource_size_t a,resource_size_t n)
{
    if(a==0x15400000){assert(n==0x8000);return 0;}
    if(a==0x15110000){assert(n==0x1000);return 1;}
    assert(a==0x15700000 && n==0x58000);return 2;
}
static void *base(unsigned i){return i==0?(void*)cmu:i==1?(void*)mbox:(void*)sram;}
static void *request_mem_region(resource_size_t a,resource_size_t n,const char *s)
{unsigned i=region(a,n);assert(!refs && !ops && !held[i]);if(fault==21+i*2)return NULL;held[i]=true;return base(i);}
static void release_mem_region(resource_size_t a,resource_size_t n)
{unsigned i=region(a,n);assert(held[i] && !mapped[i]);held[i]=false;}
static void *ioremap(resource_size_t a,resource_size_t n)
{unsigned i=region(a,n);assert(held[0]&&held[1]&&held[2]&&!mapped[i]&&!ops);if(fault==22+i*2)return NULL;mapped[i]=true;return base(i);}
static void iounmap(void *p)
{for(unsigned i=0;i<3;i++)if(p==base(i)){assert(mapped[i]);mapped[i]=false;return;}assert(false);}
#define local_irq_save(f) do {f=irq_off;irq_off=true;status_checked=time_checked=false;} while(0)
#define local_irq_restore(f) do {irq_off=f;status_checked=time_checked=false;} while(0)
static u64 shiba_boot_wdt_deadline_ns(void)
{if(irq_off)status_checked=true;return stop_after&&ops>=stop_after?0:change_after&&ops>=change_after?wdt+1:wdt;}
static void between_requests(void);
static u64 ktime_get_boottime_ns(void)
{if(irq_off&&status_checked)time_checked=true;if(!irq_off)between_requests();return expire_after&&ops>=expire_after?2*NSEC_PER_SEC:now;}
static void access_check(void)
{
    for(unsigned i=0;i<3;i++)assert(held[i]&&mapped[i]);
    assert(irq_off && status_checked && time_checked && !prints);ops++;now+=1000;
}

#define CONFIG_SHIBA_PMIC_LDO19_REWRITE 1
#define CONFIG_SHIBA_PMIC_LDO19_UPDATE 1
static const u32 commands[]={0x0035013d,0x0036013d,0x0037013d};
static u32 pmic_value, mismatch_value, ack_fault;
static unsigned pmic_writes;
static unsigned requests, fault_sample, boundary_change;
static bool boundary_done;
static u64 response_cost;
static void between_requests(void)
{
    if(writes!=8 || !boundary_change || boundary_done)return;
    boundary_done=true;
    if(boundary_change==1)mbox[0x28/4]^=0x80;
    if(boundary_change==2)cmu[0x800/4]^=1;
    if(boundary_change==3)mbox[0x2c/4]|=4;
    if(boundary_change==4)pmic_value=0xfd;
    if(boundary_change==5)pmic_value=0x3c;
}
static void read_response(void)
{
    assert(requests<3);
    unsigned sample=requests++;
    u32 *tx=sram+0x3c2f0/4+tx_start*4,*rx=sram+0x3c290/4+rx_start*4;
    assert(tx[0]==commands[sample] && tx[1]==(sample==1?0x3f3c02:0) && !tx[2] && tx[3]);
    now+=response_cost;
    if(sample==1){pmic_writes++;assert(pmic_writes==1);pmic_value=(pmic_value&~0x3f)|0x3c;}
    if(sample==fault_sample && fault==30)return;
    if((sample==0 && fault==60)||(sample==2 && fault==61))pmic_value=mismatch_value;
    memcpy(rx,tx,16);rx[1]=sample==1?0:pmic_value<<8;
    if(sample==1 && fault==62)rx[1]|=1;
    if(sample==1 && fault==63)rx[1]^=0x100;
    if(sample==1 && fault==64)rx[1]|=0x10000;
    if(sample==1 && fault==65)rx[1]=ack_fault;
    sram[0x3c2e8/4]=sram[0x3c2ec/4];sram[0x3c28c/4]=(rx_start+1)%5;mbox[0x2c/4]|=4;
    if(sample!=fault_sample)return;
    if(fault==31)rx[0]^=1;
    if(fault==32)rx[3]^=1;
    if(fault==34)rx[1]|=0x01000000;
    if(fault==35)rx[1]^=2;
    if(fault==36)sram[0x3c28c/4]=(rx_start+2)%5;
    if(fault==37)sram[0x3c2e8/4]=5;
    if(fault==38)mbox[0x28/4]^=0x80;
    if(fault==39)cmu[0x1000/4]^=1;
}
static u32 readl(const void *p)
{
    access_check();reads++;
    if(writes/8==fault_sample && writes%8==6 && p==sram+0x3c290/4+rx_start*4){
        if(fault==47)mbox[0x28/4]^=0x80;
        if(fault==48)mbox[0x2c/4]&=~4;
    }
    if(fault==43 && writes/8==fault_sample && writes%8==5 && p==sram+0x3c2ec/4)return 99;
    return *(const u32*)p;
}
static void writel(u32 v,void *p)
{
    access_check();unsigned sample=writes/8,step=writes++%8;
    if(step<4){assert(p==sram+0x3c2f0/4+tx_start*4+step);*(u32*)p=v;
        if(step==3 && sample==fault_sample && fault==46)mbox[0x2c/4]|=4;}
    else if(step==4){assert(p==sram+0x3c2ec/4 && v==(tx_start+1)%5 && barriers);*(u32*)p=v;}
    else if(step==5){assert(p==mbox+0x40/4 && v==4);*(u32*)p=v;read_response();}
    else if(step==6){assert(p==sram+0x3c288/4 && v==(rx_start+1)%5);*(u32*)p=v;}
    else {assert(step==7 && p==mbox+0x24/4 && v==4);mbox[0x2c/4]&=~v;
        if(sample==fault_sample && (fault==41||fault==42))sram[0x3c28c/4]=(rx_start+2)%5;
        if(sample==fault_sample && fault==41)mbox[0x2c/4]|=4;
        tx_start=(tx_start+1)%5;rx_start=(rx_start+1)%5;}
}
static void usleep_range(unsigned low,unsigned high)
{assert(!irq_off && low==20 && high==40);now+=low*1000;}

/* ACTUAL SOURCE */
static void reset(unsigned f)
{
    for(unsigned i=0;i<3;i++)assert(!held[i]&&!mapped[i]);
    assert(!refs&&!irq_off);
    memset(cmu,0,sizeof(cmu));memset(mbox,0,sizeof(mbox));memset(sram,0,sizeof(sram));
    for(unsigned i=0;i<7;i++)cmu[co[i]/4]=cv[i];
    sram[0xa008/4]=0x9224;sram[0xa018/4]=16;memcpy(sram+0x92b4/4,descriptor,sizeof(descriptor));
    fault=f;machine=true;ops=reads=writes=prints=barriers=polls=0;stop_after=expire_after=change_after=delay_response=0;
    now=10*NSEC_PER_MSEC;wdt=60*NSEC_PER_SEC;tx_start=rx_start=0;
    last_output[0]=transaction_output[0]=write_output[0]=0;
    requests=fault_sample=boundary_change=pmic_writes=0;boundary_done=false;response_cost=0;pmic_value=0xfc;mismatch_value=0xfd;ack_fault=0;
}
int main(void)
{
    reset(0);int actual_status_only=shiba_pmic_id_init();
    if(actual_status_only)fprintf(stderr,"fixed selector UPDATE ACK: ret=%d requests=%u stores=%u pmic_writes=%u; expected0/3/24/1\n",actual_status_only,requests,writes,pmic_writes);
    assert(actual_status_only==0);
    assert(requests==3 && writes==24 && !(mbox[0x2c/4]&4));
    assert(strstr(last_output,"requested=3 attempted=3 completed=3 writes=24"));cases++;
    unsigned normal_ops=ops;assert(pmic_writes==1 && pmic_value==0xfc);
    assert(strstr(write_output,"ack_valid=1 requested_value=3c requested_mask=3f firmware_return=00") && !strstr(write_output,"value_valid="));cases++;
    for(unsigned v=0;v<256;v++)if(v!=0xfc){
        reset(60);mismatch_value=v;assert(shiba_pmic_id_init()==-ERANGE && requests==1 && writes==8 && !pmic_writes);cases++;
        reset(61);mismatch_value=v;assert(shiba_pmic_id_init()==-ERANGE && requests==3 && writes==24 && pmic_writes==1);cases++;
    }
    for(unsigned f=62;f<=64;f++){
        reset(f);assert(shiba_pmic_id_init()==-EPROTO && requests==2 && writes==14 && pmic_writes==1);cases++;
    }
    for(unsigned bit=0;bit<24;bit++){
        reset(65);ack_fault=1U<<bit;
        assert(shiba_pmic_id_init()==-EPROTO && requests==2 && writes==14 && pmic_writes==1);
        assert(strstr(write_output,"ack_valid=0 requested_value=3c requested_mask=3f"));cases++;
    }
    reset(65);ack_fault=0x3f3c02;
    assert(shiba_pmic_id_init()==-EPROTO && requests==2 && writes==14 && pmic_writes==1);cases++;
    /* Selected bits may change after the read; no compare-and-swap is claimed. */
    reset(0);boundary_change=4;assert(shiba_pmic_id_init()==0 && pmic_value==0xfc && pmic_writes==1);cases++;
    /* Mode changes outside the mask survive; mismatched readback stops without repair. */
    reset(0);boundary_change=5;
    assert(shiba_pmic_id_init()==-ERANGE && pmic_value==0x3c && pmic_writes==1 && requests==3 && writes==24);cases++;
    reset(0);response_cost=90*NSEC_PER_MSEC;
    assert(shiba_pmic_id_init()==-ETIME && requests==3 && writes==22);cases++;
    for(unsigned b=1;b<=3;b++){
        reset(0);boundary_change=b;
        assert(shiba_pmic_id_init()<0 && requests==1 && writes==8 && boundary_done);cases++;
    }
    for(unsigned k=0;k<3;k++){
        const unsigned malformed[]={31,32,35,36,37,38,39,47,48};
        for(unsigned i=0;i<ARRAY_SIZE(malformed);i++){
            reset(malformed[i]);fault_sample=k;
            assert(shiba_pmic_id_init()<0 && requests==k+1 && writes==k*8+6);cases++;
        }
        reset(30);fault_sample=k;
        assert(shiba_pmic_id_init()==-ETIME && requests==k+1 && writes==k*8+6 && ops<30000);cases++;
        reset(34);fault_sample=k;
        assert(shiba_pmic_id_init()==-EACCES && requests==k+1 && writes==(k+1)*8);cases++;
        for(unsigned f=41;f<=42;f++){
            reset(f);fault_sample=k;
            assert(shiba_pmic_id_init()==-EAGAIN && requests==k+1 && writes==(k+1)*8);cases++;
        }
        reset(43);fault_sample=k;
        assert(shiba_pmic_id_init()==-EIO && requests==k && writes==k*8+5);cases++;
        reset(46);fault_sample=k;
        assert(shiba_pmic_id_init()<0 && requests==k && writes==k*8+4);cases++;
    }
    for(unsigned i=1;i<=normal_ops;i++){
        reset(0);stop_after=i;assert(shiba_pmic_id_init()<0 && ops==i);cases++;
        reset(0);expire_after=i;assert(shiba_pmic_id_init()<0 && ops==i);cases++;
        reset(0);change_after=i;assert(shiba_pmic_id_init()<0 && ops==i);cases++;
    }
    for(unsigned tx=0;tx<5;tx++)for(unsigned rx=0;rx<5;rx++){
        reset(0);tx_start=tx;rx_start=rx;sram[0x3c2e8/4]=sram[0x3c2ec/4]=tx;
        sram[0x3c288/4]=sram[0x3c28c/4]=rx;
        int ret=shiba_pmic_id_init();
        if((tx+2)%5==rx)assert(ret==-EBUSY && !writes && !requests);
        else assert(ret==0 && writes==24 && requests==3);
        cases++;
    }
    reset(0);mbox[0x28/4]=0x4797;mbox[0x2c/4]=0x20;
    assert(shiba_pmic_id_init()==0 && writes==24 && mbox[0x28/4]==0x4797 && mbox[0x2c/4]==0x20);cases++;
    printf("PMIC LDO19 selector update: %u actual-C cases pass (UBSan)\n",cases);
    return 0;
}
