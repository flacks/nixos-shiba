#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>

typedef uint32_t u32;
typedef unsigned long long u64;
typedef uint64_t resource_size_t;
#define __iomem
#define __init
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define BIT(n) (1U << (n))
#define NSEC_PER_SEC 1000000000ULL
#define NSEC_PER_MSEC 1000000ULL
#define min(a,b) ((a) < (b) ? (a) : (b))
#define IORESOURCE_MEM 0x200
#define late_initcall(fn)
struct resource { resource_size_t start, end; unsigned long flags; };
struct device_node { unsigned id; };
static struct device_node nodes[2] = {{0}, {1}};
static u32 cmu[0x8000 / 4], mbox[0x1000 / 4];
static bool held[2], mapped[2], machine, irq_off, guarded_status, guarded_time;
static unsigned refs, reads, cmu_reads, box_reads, prints, sleeps, cases;
static unsigned fault, stop_after, expire_after, checks, checked;
static u64 now, wdt;
static const unsigned cmu_offsets[] = {0x800,0x1000,0x1004,0x1808,0x20d4,0x211c,0x30c8};
static const unsigned box_offsets[] = {0x28,0x2c,0x30,0x28};

static void output(const char *fmt, ...)
{ assert(!held[0] && !held[1] && !mapped[0] && !mapped[1] && !refs && !irq_off); prints++; }
#define pr_info(...) output(__VA_ARGS__)
#define pr_warn(...) output(__VA_ARGS__)
static bool of_machine_is_compatible(const char *s)
{ assert(!strcmp(s,"google,ZUMA SHIBA")); return machine; }
static struct device_node *of_find_node_by_path(const char *s)
{
    unsigned id;
    if (!strcmp(s,"/clock-controller@26040000")) id=0;
    else { assert(!strcmp(s,"/acpm_ipc")); id=1; }
    if (fault==1+id*10) return NULL;
    refs++; return &nodes[id];
}
static void of_node_put(struct device_node *n) { assert(refs); refs--; }
static bool of_device_is_available(struct device_node *n) { return fault!=2+n->id*10; }
static bool of_device_is_compatible(struct device_node *n,const char *s)
{
    assert(!strcmp(s,n->id?"google,gs-acpm-ipc":"samsung,zuma-clock"));
    return fault!=3+n->id*10;
}
static int of_address_to_resource(struct device_node *n,unsigned index,struct resource *r)
{
    assert(index==0); r->start=n->id?0x15110000:0x26040000;
    r->end=r->start+(n->id?0x1000:0x8000)-1; r->flags=IORESOURCE_MEM;
    if (fault==4+n->id*10) return -ERANGE;
    if (fault==5+n->id*10) r->start+=4;
    if (fault==6+n->id*10) r->end++;
    if (fault==7+n->id*10) r->flags=0x100;
    return 0;
}
static unsigned long resource_type(const struct resource *r) { return r->flags&0x1f00; }
static resource_size_t resource_size(const struct resource *r) { return r->end-r->start+1; }
static unsigned region(resource_size_t start,resource_size_t size)
{
    if(start==0x15400000) { assert(size==0x8000); return 0; }
    assert(start==0x15110000 && size==0x1000); return 1;
}
static void *request_mem_region(resource_size_t start,resource_size_t size,const char *name)
{
    unsigned id=region(start,size); assert(!refs && !reads && !held[id]);
    if(fault==21+id*2) return NULL;
    held[id]=true; return id?mbox:cmu;
}
static void release_mem_region(resource_size_t start,resource_size_t size)
{ unsigned id=region(start,size); assert(held[id] && !mapped[id]); held[id]=false; }
static void *ioremap(resource_size_t start,resource_size_t size)
{
    unsigned id=region(start,size); assert(held[0] && held[1] && !mapped[id] && !reads);
    if(fault==22+id*2) return NULL;
    mapped[id]=true; return id?mbox:cmu;
}
static void iounmap(void *p)
{ unsigned id=p==mbox; assert(p==mbox || p==cmu); assert(mapped[id]); mapped[id]=false; }
#define local_irq_save(flags) do { flags=irq_off; irq_off=true; guarded_status=guarded_time=false; } while(0)
#define local_irq_restore(flags) do { irq_off=flags; guarded_status=guarded_time=false; } while(0)
static u64 shiba_boot_wdt_deadline_ns(void)
{ checks++; if(irq_off) guarded_status=true; return stop_after && reads>=stop_after?0:wdt; }
static u64 ktime_get_boottime_ns(void)
{ checked=checks; if(irq_off && guarded_status) guarded_time=true; return expire_after && reads>=expire_after?2*NSEC_PER_SEC:now; }
static u32 readl(const void *p)
{
    uintptr_t a=(uintptr_t)p;
    assert(held[0] && held[1] && mapped[0] && mapped[1] && !prints && irq_off);
    assert(guarded_status && guarded_time && checked==checks && checks>reads);
    reads++; now+=1000;
    if(a>=(uintptr_t)cmu && a<(uintptr_t)(cmu+ARRAY_SIZE(cmu))) {
        assert(a-(uintptr_t)cmu==cmu_offsets[cmu_reads%7]); cmu_reads++;
    } else {
        assert(a>=(uintptr_t)mbox && a<(uintptr_t)(mbox+ARRAY_SIZE(mbox)));
        assert(a-(uintptr_t)mbox==box_offsets[box_reads%4]); box_reads++;
        if(fault==26) mbox[0x2c/4]^=0x20; /* An ordinary arrival between status reads. */
    }
    return *(const u32 *)p;
}
static void msleep(unsigned n)
{
    assert(n==100 && sleeps==0 && reads==18 && !prints && !irq_off); sleeps++; now+=n*NSEC_PER_MSEC;
    if(fault==25) cmu[0x1000/4]^=1;
    if(fault==27) mbox[0x28/4]^=8;
}

/* ACTUAL SOURCE */

static void reset(unsigned f)
{
    assert(!held[0] && !held[1] && !mapped[0] && !mapped[1] && !refs && !irq_off);
    memset(cmu,0,sizeof(cmu)); memset(mbox,0,sizeof(mbox));
    cmu[0x800/4]=BIT(28)|BIT(29);cmu[0x1000/4]=1;
    cmu[0x20d4/4]=cmu[0x211c/4]=BIT(21);cmu[0x30c8/4]=2;
    mbox[0x28/4]=0x4797;
    fault=f;machine=true;reads=cmu_reads=box_reads=prints=sleeps=checks=checked=0;
    stop_after=expire_after=0;now=10*NSEC_PER_MSEC;wdt=60*NSEC_PER_SEC;
}
int main(void)
{
    reset(0); assert(shiba_mailbox_handoff_init()==0);
    assert(reads==36 && cmu_reads==28 && box_reads==8 && prints && sleeps==1); cases++;
    reset(0);machine=false;assert(shiba_mailbox_handoff_init()==0 && !reads && !prints);cases++;
    const unsigned faults[]={1,2,3,4,5,6,7,11,12,13,14,15,16,17,21,22,23,24};
    for(unsigned i=0;i<ARRAY_SIZE(faults);i++) {
        reset(faults[i]);assert(shiba_mailbox_handoff_init()<0 && !reads);
        assert(!held[0] && !held[1] && !mapped[0] && !mapped[1] && !refs);cases++;
    }
    reset(0);wdt=0;assert(shiba_mailbox_handoff_init()<0 && !reads);cases++;
    reset(0);wdt=5*NSEC_PER_SEC;assert(shiba_mailbox_handoff_init()<0 && !reads);cases++;
    for(unsigned i=1;i<=36;i++) {
        reset(0);stop_after=i;assert(shiba_mailbox_handoff_init()<0 && reads==i);cases++;
        reset(0);expire_after=i;assert(shiba_mailbox_handoff_init()<0 && reads==i);cases++;
    }
    const u32 invalid[]={BIT(29),1,1,1,BIT(21),BIT(21),1};
    for(unsigned i=0;i<7;i++) {
        reset(0);cmu[cmu_offsets[i]/4]^=invalid[i];assert(shiba_mailbox_handoff_init()<0 && !box_reads);cases++;
    }
    reset(25);assert(shiba_mailbox_handoff_init()<0 && box_reads==4);cases++;
    reset(26);assert(shiba_mailbox_handoff_init()==0 && box_reads==8);cases++;
    reset(27);assert(shiba_mailbox_handoff_init()==0 && box_reads==8);cases++;
    printf("Mailbox handoff observer: %u cases passed (UBSan)\n",cases);
    return 0;
}
