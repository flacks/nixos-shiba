/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
#define __iomem
#define BIT(n) (1U<<(n))
#define GENMASK(h,l) ((UINT32_MAX>>(31-(h))) & (UINT32_MAX<<(l)))
#define FIELD_PREP(m,v) (((u32)(v)<<__builtin_ctz(m)) & (m))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define IS_ERR_OR_NULL(p) (!(p)||IS_ERR(p))
#define EPROBE_DEFER 517
#define GFP_KERNEL 0
#define IORESOURCE_MEM 0
#define PSY_EVENT_PROP_CHANGED 1
#define POWER_SUPPLY_PROP_PRESENT 1
#define NOTIFY_DONE 0
#define NOTIFY_OK 1
#define USB_DR_MODE_PERIPHERAL 1
#define USB_SPEED_HIGH 3
#define dev_err log_error
enum usb_role {USB_ROLE_NONE,USB_ROLE_HOST,USB_ROLE_DEVICE};
struct device_node {int unused;};
struct device {struct device_node *of_node;void *pm_domain,*fwnode,*data;struct device *parent;};
struct resource {unsigned long start,end;};
struct platform_device {struct device dev;};
struct clk {int unused;};
struct clk_bulk_data {const char *id;struct clk *clk;};
struct mutex {bool held;};
struct work_struct {void (*fn)(struct work_struct *);bool pending;};
struct notifier_block {int (*notifier_call)(struct notifier_block *,unsigned long,void *);};
struct power_supply {struct device dev;};
union power_supply_propval {int intval;};
struct usb_gadget {bool vbus;};
struct usb_role_switch {void *data;bool live;};
struct usb_role_switch_desc {
    void *fwnode,*driver_data;
    int (*set)(struct usb_role_switch *,enum usb_role);
    enum usb_role (*get)(struct usb_role_switch *);
    bool allow_userspace_control;
};
struct dwc3 {struct device *dev;struct usb_gadget *gadget;struct clk *ref_clk;};
struct dwc3_properties {u32 gsbuscfg0_reqinfo;bool gadget_fail_closed;};
struct dwc3_probe_data {struct dwc3 *dwc;struct resource *res;bool ignore_clocks_and_resets;struct dwc3_properties properties;};
#define DWC3_DEFAULT_PROPERTIES ((struct dwc3_properties){.gsbuscfg0_reqinfo=UINT32_MAX})
static struct device_node node,tcpc_node;
static struct device tcpc_dev;
static struct resource resources[2];
static struct clk clock;
static struct usb_gadget gadget;
static struct usb_role_switch sw;
static struct usb_role_switch_desc sw_desc;
static struct notifier_block *notifier;
static u32 regs[0x200/4],initial[0x200/4];
static unsigned int writes,reads,delay_sum,delays[8],ndelay,corrupt_write;
static bool corrupt_read,provider_live;
static int pm,bulk,exclusive,core_live,node_refs,errors,udc_calls,psu_reads;
static void log_error(struct device *d,const char *format,...){errors++;}
static int alloc_error,clk_get_error,rate_error,enable_error,core_error,notifier_error,role_error;
static int action_error,udc_error,udc_error_on,phys_count,vbus_count,names_count,match_index,dr_mode,speed;
static bool missing_node,missing_map,extra_resource,missing_clock;
static const char *bad_property,*absent_property;
static void (*during_udc)(void);
static void (*actions[8])(void *);static void *action_data[8];static unsigned int action_count;
static unsigned char allocated[8192];
static struct work_struct *current_work;
static void mutex_init(struct mutex *m){m->held=false;}
static void mutex_lock(struct mutex *m){assert(!m->held);m->held=true;}
static void mutex_unlock(struct mutex *m){assert(m->held);m->held=false;}
#define INIT_WORK(w,f) ((w)->fn=(f),current_work=(w))
static bool schedule_work(struct work_struct *w){w->pending=true;current_work=w;return true;}
static void cancel_work_sync(struct work_struct *w){w->pending=false;}
static unsigned int offset(const void *p){assert((const char *)p>=(char *)regs && (const char *)p<(char *)regs+sizeof(regs));return ((const char *)p-(char *)regs)/4;}
static u32 readl(const void *p){reads++;u32 v=regs[offset(p)];if(corrupt_read){corrupt_read=false;return ~v;}return v;}
static void writel(u32 v,void *p){writes++;regs[offset(p)]=v;if(writes==corrupt_write)corrupt_read=true;}
static void udelay(unsigned int n){assert(ndelay<ARRAY_SIZE(delays));delays[ndelay++]=n;delay_sum+=n;}
static unsigned long resource_size(struct resource *r){return r->end-r->start+1;}
static void *dev_fwnode(struct device *d){return d->fwnode;}
static void *of_fwnode_handle(struct device_node *n){return n;}
static bool of_property_read_bool(struct device_node *n,const char *s){return strcmp(s,"power-domains")==0;}
static bool device_property_read_bool(struct device *d,const char *s){if(absent_property&&!strcmp(s,absent_property))return false;return !strcmp(s,"usb-role-switch") || !strcmp(s,"snps,usb2-gadget-lpm-disable") || !strcmp(s,"snps,dis_u2_susphy_quirk") || !strcmp(s,"snps,dis_enblslpm_quirk") || (bad_property&&!strcmp(s,bad_property));}
static int of_count_phandle_with_args(struct device_node *n,const char *p,const char *c){return !strcmp(p,"google,vbus-source")?vbus_count:phys_count;}
static int of_property_count_strings(struct device_node *n,const char *p){return names_count;}
static int of_property_match_string(struct device_node *n,const char *p,const char *s){return match_index;}
static int usb_get_dr_mode(struct device *d){return dr_mode;}
static int usb_get_maximum_speed(struct device *d){return speed;}
static struct device_node *of_parse_phandle(struct device_node *n,const char *p,int i){assert(!strcmp(p,"google,vbus-source"));if(missing_node)return NULL;node_refs++;return &tcpc_node;}
static void of_node_put(void *n){assert(n==&tcpc_node && node_refs==1);node_refs--;}
static int devm_add_action_or_reset(struct device *d,void (*fn)(void *),void *data){if(action_error){fn(data);return action_error;}actions[action_count]=fn;action_data[action_count++]=data;return 0;}
static struct resource *platform_get_resource_byname(struct platform_device *p,int type,const char *n){return !strcmp(n,"dwc3")?&resources[0]:&resources[1];}
static struct resource *platform_get_resource(struct platform_device *p,int type,int n){assert(n==2);return extra_resource?&resources[0]:NULL;}
static void *devm_kzalloc(struct device *d,size_t n,int flags){assert(n<=sizeof(allocated));if(alloc_error)return NULL;memset(allocated,0,n);return allocated;}
static void *devm_ioremap_resource(struct device *d,struct resource *r){assert(r==&resources[1]);return missing_map?ERR_PTR(-ENOMEM):regs;}
static int devm_clk_bulk_get(struct device *d,unsigned int n,struct clk_bulk_data *c){assert(n==3);for(unsigned int i=0;i<n;i++)c[i].clk=missing_clock?NULL:&clock;return clk_get_error;}
static int clk_rate_exclusive_get(struct clk *c){if(rate_error)return rate_error;exclusive++;return 0;}
static void clk_rate_exclusive_put(struct clk *c){assert(exclusive==1);exclusive--;}
static int clk_bulk_prepare_enable(unsigned int n,struct clk_bulk_data *c){assert(exclusive==1 && pm==1);if(enable_error)return enable_error;bulk++;return 0;}
static void clk_bulk_disable_unprepare(unsigned int n,struct clk_bulk_data *c){assert(bulk==1);bulk--;}
static void pm_runtime_get_noresume(struct device *d){pm++;}
static void pm_runtime_put_noidle(struct device *d){assert(pm==1);pm--;}
static void dev_set_drvdata(struct device *d,void *v){d->data=v;}
static void *platform_get_drvdata(struct platform_device *p){return p->dev.data;}
static int dwc3_core_probe(const struct dwc3_probe_data *c){assert(c->res==&resources[0] && c->ignore_clocks_and_resets && c->properties.gadget_fail_closed && c->dwc->ref_clk==&clock);assert(pm==1 && bulk==1 && !(regs[3]&1) && !(regs[4]&3));dev_set_drvdata(c->dwc->dev,c->dwc);if(core_error)return core_error;core_live++;gadget.vbus=false;c->dwc->gadget=&gadget;return 0;}
static void dwc3_core_remove(struct dwc3 *d){assert(core_live==1 && pm==1 && bulk==1);core_live--;d->dev->data=NULL;}
static int power_supply_reg_notifier(struct notifier_block *n){assert(core_live==1 && !sw.live);if(notifier_error)return notifier_error;notifier=n;return 0;}
static void power_supply_unreg_notifier(struct notifier_block *n){assert(notifier==n);notifier=NULL;}
static struct usb_role_switch *usb_role_switch_register(struct device *d,const struct usb_role_switch_desc *desc){assert(notifier && !desc->allow_userspace_control);if(role_error){schedule_work(current_work);return ERR_PTR(role_error);}sw.data=desc->driver_data;sw.live=true;sw_desc=*desc;return &sw;}
static void usb_role_switch_unregister(struct usb_role_switch *s){assert(s==&sw && sw.live);sw.live=false;}
static void *usb_role_switch_get_drvdata(struct usb_role_switch *s){return s->data;}
static int power_supply_get_property(struct power_supply *p,int prop,union power_supply_propval *v);
static int usb_udc_vbus_handler_sync(struct usb_gadget *g,bool on);

/* ACTUAL_DRIVER */

static int sample;
static int power_supply_get_property(struct power_supply *p,int prop,union power_supply_propval *v){assert(provider_live);psu_reads++;if(sample<0)return sample;v->intval=sample;return 0;}
static int usb_udc_vbus_handler_sync(struct usb_gadget *g,bool on){struct dwc3_zuma *z=(void *)allocated;assert(!z->state_lock.held && core_live==1 && bulk==1 && pm==1);udc_calls++;if(during_udc){void (*hook)(void)=during_udc;during_udc=NULL;hook();}if(udc_error && on==!!udc_error_on)return udc_error;g->vbus=on;return 0;}
static void drain(void){for(int i=0;current_work && current_work->pending;i++){assert(i<10);current_work->pending=false;current_work->fn(current_work);}}
static void emit(int value){struct power_supply p={.dev.parent=&tcpc_dev};sample=value;provider_live=true;assert(notifier);assert(notifier->notifier_call(notifier,PSY_EVENT_PROP_CHANGED,&p)==NOTIFY_OK);provider_live=false;}
static void devres(void){while(action_count){action_count--;actions[action_count](action_data[action_count]);}}
static struct platform_device pdev;
static void setup(void){
    memset(allocated,0,sizeof(allocated));memset(&pdev,0,sizeof(pdev));memset(&sw,0,sizeof(sw));
    pdev.dev.of_node=&node;pdev.dev.fwnode=&node;pdev.dev.pm_domain=&node;tcpc_dev.fwnode=&tcpc_node;
    resources[0]=(struct resource){0x11210000,0x1121ffff};resources[1]=(struct resource){0x11100000,0x111001ff};
    for(unsigned int i=0;i<ARRAY_SIZE(regs);i++)regs[i]=initial[i]=0xa5a5cc33;
    writes=reads=delay_sum=ndelay=corrupt_write=0;corrupt_read=provider_live=false;
    pm=bulk=exclusive=core_live=node_refs=errors=udc_calls=psu_reads=0;
    alloc_error=clk_get_error=rate_error=enable_error=core_error=notifier_error=role_error=action_error=udc_error=udc_error_on=0;
    phys_count=vbus_count=names_count=1;match_index=0;dr_mode=USB_DR_MODE_PERIPHERAL;speed=USB_SPEED_HIGH;
    missing_node=missing_map=extra_resource=missing_clock=false;bad_property=absent_property=NULL;during_udc=NULL;action_count=0;notifier=NULL;current_work=NULL;gadget.vbus=false;
}
static void finish(void){dwc3_zuma_remove(&pdev);devres();assert(!pm&&!bulk&&!exclusive&&!core_live&&!node_refs&&!sw.live&&!notifier);}
static void revoke_during_udc(void){assert(!sw_desc.set(&sw,USB_ROLE_NONE));}
static void restore_during_udc(void){assert(!sw_desc.set(&sw,USB_ROLE_DEVICE));}
int main(void){
    unsigned int cases=0;setup();assert(!dwc3_zuma_probe(&pdev));struct dwc3_zuma *z=(void *)allocated;
    assert(ndelay==3 && delays[0]==500 && delays[1]==500 && delays[2]==10);
    assert((regs[1]&(ZUMA_DISABLE_QACT|ZUMA_FORCE_QACT|ZUMA_FILTER_BYPASS|ZUMA_FORCE_PIPE))==(ZUMA_DISABLE_QACT|ZUMA_FORCE_QACT|ZUMA_FILTER_BYPASS|ZUMA_PIPE_IDLE));
    assert((regs[3]&(ZUMA_LINK_RESET|ZUMA_LINK_PIPE_CLOCK))==0 && (regs[4]&3)==0 && (regs[0x114/4]&0xf3)==0x12);
    for(unsigned int i=0;i<ARRAY_SIZE(regs);i++){u32 mask=i==1?0x71ff0:i==3?3:i==4?3:i==0x114/4?0xf3:0;assert((regs[i]&~mask)==(initial[i]&~mask));}
    assert(!gadget.vbus && z->vbus==-ENODATA && !udc_calls);cases++;
    assert(!sw_desc.set(&sw,USB_ROLE_DEVICE));drain();assert(!gadget.vbus);emit(1);drain();assert(gadget.vbus && (regs[4]&3)==3);cases++;
    emit(-EIO);drain();assert(!gadget.vbus && !(regs[4]&3));emit(1);drain();assert(gadget.vbus);cases++;
    assert(sw_desc.set(&sw,USB_ROLE_HOST)==-EOPNOTSUPP);drain();assert(!gadget.vbus && sw_desc.get(&sw)==USB_ROLE_NONE);cases++;
    assert(!sw_desc.set(&sw,USB_ROLE_DEVICE));drain();assert(gadget.vbus);assert(!sw_desc.set(&sw,USB_ROLE_NONE));drain();assert(!gadget.vbus);cases++;
    for(int s=-3;s<=3;s++){emit(s);assert(!sw_desc.set(&sw,USB_ROLE_DEVICE));drain();assert(gadget.vbus==(s==1));cases++;}
    finish();cases++;
    for(unsigned int failure=1;failure<=8;failure++){setup();corrupt_write=failure;assert(dwc3_zuma_probe(&pdev)==-EIO);devres();assert(!pm&&!bulk&&!exclusive&&!core_live&&!node_refs);cases++;}
    for(int phase=0;phase<9;phase++){setup();int expected=-EIO;
        switch(phase){case 0:alloc_error=1;expected=-ENOMEM;break;case 1:clk_get_error=-EIO;break;case 2:rate_error=-EIO;break;case 3:enable_error=-EIO;break;case 4:core_error=-EIO;break;case 5:notifier_error=-EIO;break;case 6:role_error=-EIO;break;case 7:action_error=-ENOMEM;expected=-ENOMEM;break;case 8:missing_clock=true;expected=-ENODEV;break;}
        assert(dwc3_zuma_probe(&pdev)==expected);devres();assert(!pm&&!bulk&&!exclusive&&!core_live&&!node_refs&&!notifier);cases++;}
    for(int phase=0;phase<4;phase++){setup();assert(!dwc3_zuma_probe(&pdev));z=(void *)allocated;
        emit(1);assert(!sw_desc.set(&sw,USB_ROLE_DEVICE));
        if(phase==0)corrupt_write=writes+1;
        if(phase==1){udc_error=-ETIMEDOUT;udc_error_on=1;}
        drain();
        if(phase>=2){if(phase==2){udc_error=-EIO;udc_error_on=0;}else corrupt_write=writes+1;emit(0);drain();}
        assert(z->failed);unsigned int before=writes;udc_error=0;corrupt_write=0;emit(1);drain();assert(writes==before);finish();cases++;}
    for(int phase=0;phase<7;phase++){setup();switch(phase){case 0:pdev.dev.pm_domain=NULL;break;case 1:phys_count=2;break;case 2:names_count=2;break;case 3:extra_resource=true;break;case 4:resources[1].start++;break;case 5:dr_mode=0;break;case 6:bad_property="usb-psy-name";break;}
        assert(dwc3_zuma_probe(&pdev)==(phase==0?-EPROBE_DEFER:-EINVAL));assert(!writes&&!pm&&!bulk&&!exclusive);devres();cases++;}
    /* Reject missing mandatory properties and independent notifier identity. */
    const char *required[]={"usb-role-switch","snps,usb2-gadget-lpm-disable","snps,dis_u2_susphy_quirk","snps,dis_enblslpm_quirk"};
    for(unsigned int i=0;i<ARRAY_SIZE(required);i++){setup();absent_property=required[i];assert(dwc3_zuma_probe(&pdev)==-EINVAL);assert(!writes&&!pm);cases++;}
    setup();vbus_count=0;assert(dwc3_zuma_probe(&pdev)==-EINVAL);assert(!writes&&!pm);cases++;
    /* Notification mismatches must not enter provider code or update state. */
    setup();assert(!dwc3_zuma_probe(&pdev));z=(void *)allocated;
    struct device other={.fwnode=&node};struct power_supply p={.dev.parent=&other};
    assert(notifier->notifier_call(notifier,PSY_EVENT_PROP_CHANGED,&p)==NOTIFY_DONE);
    p.dev.parent=NULL;assert(notifier->notifier_call(notifier,PSY_EVENT_PROP_CHANGED,&p)==NOTIFY_DONE);
    p.dev.parent=&tcpc_dev;assert(notifier->notifier_call(notifier,0,&p)==NOTIFY_DONE);
    assert(!psu_reads && z->vbus==-ENODATA && !current_work->pending);finish();cases++;
    /* Deterministic in-flight state changes must queue a correcting pass. */
    setup();assert(!dwc3_zuma_probe(&pdev));emit(1);assert(!sw_desc.set(&sw,USB_ROLE_DEVICE));
    during_udc=revoke_during_udc;drain();assert(!gadget.vbus && !(regs[4]&3));finish();cases++;
    setup();assert(!dwc3_zuma_probe(&pdev));emit(1);assert(!sw_desc.set(&sw,USB_ROLE_DEVICE));drain();
    assert(!sw_desc.set(&sw,USB_ROLE_NONE));during_udc=restore_during_udc;drain();assert(gadget.vbus && (regs[4]&3)==3);finish();cases++;
    /* Teardown must cancel work queued before producer removal. */
    setup();assert(!dwc3_zuma_probe(&pdev));emit(1);assert(!sw_desc.set(&sw,USB_ROLE_DEVICE));
    finish();assert(!current_work->pending);cases++;
    setup();assert(!dwc3_zuma_probe(&pdev));z=(void *)allocated;z->stopping=true;assert(sw_desc.set(&sw,USB_ROLE_DEVICE)==-ENODEV);emit(1);assert(!current_work->pending);finish();cases++;
    printf("Zuma USB2 glue actual-C cases: %u passed (UBSan)\n",cases);
}
