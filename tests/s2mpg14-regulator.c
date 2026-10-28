#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <errno.h>
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define THIS_MODULE NULL
#define REGULATOR_VOLTAGE 0
#define GENMASK(h,l) (((1U<<((h)+1))-1)&~((1U<<(l))-1))
#define DIV_ROUND_UP(n,d) (((n)+(d)-1)/(d))
#define BUG_ON(x) assert(!(x))
#define EPROBE_DEFER 517
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
struct regmap {unsigned char bytes[256];int error;unsigned reads,writes,reg,mask,value;};
struct device_node {const char *name;bool available,alias,bad_init;int refs;struct device_node *child,*next;};
struct device {struct device *parent;struct device_node *of_node;void *data;};
struct platform_device {struct device dev;};
struct regulator_dev;
struct regulator_ops {int (*list_voltage)(struct regulator_dev*,unsigned);int (*map_voltage)(struct regulator_dev*,int,int);int (*get_voltage_sel)(struct regulator_dev*);int (*set_voltage_sel)(struct regulator_dev*,unsigned);int (*is_enabled)(struct regulator_dev*);int (*enable)(struct regulator_dev*);int (*disable)(struct regulator_dev*);};
struct regulator_desc {const char *name;const struct regulator_ops *ops;void *owner;unsigned type,id,n_voltages,linear_min_sel,vsel_reg,vsel_mask,enable_reg,enable_mask,enable_val,disable_val,enable_is_inverted,enable_time,apply_bit,apply_reg;int min_uV,uV_step;};
struct regulator_init_data {int marker;};
struct regulator_config {struct device *dev;struct regmap *regmap;struct device_node *of_node;struct regulator_init_data *init_data;};
struct regulator_dev {const struct regulator_desc *desc;struct regmap *regmap;};
enum {S2MPG10,S2MPG14};
struct sec_pmic_dev {int device_type;struct regmap *regmap_pmic;};
static unsigned registrations,parses;static int fail_registration;static const struct regulator_desc *registered[3];
static void node_cleanup(struct device_node **p){(void)p;}
#define __free(t) __attribute__((cleanup(node_cleanup)))
#define for_each_available_child_of_node_scoped(parent, child) \
 for(struct device_node *child=(parent)->child;child;child=child->next) if(child->available)
static void *dev_get_drvdata(struct device *d){return d->data;}
static bool of_device_is_available(struct device_node *n){return n && n->available;}
static struct device_node *of_get_child_by_name(struct device_node *p,const char *name){assert(!strcmp(name,"regulators"));return p?p->child:NULL;}
static bool of_node_name_eq(struct device_node *n,const char *name){return !strcmp(n->name,name);}
static bool of_property_present(struct device_node *n,const char *name){assert(!strcmp(name,"regulator-compatible"));return n->alias;}
static struct regulator_init_data init;
static struct device_node *inject_at,*inject_root,*inject_node;
static unsigned actions;static int fail_action;
static struct {void (*fn)(void *);void *data;} action[3];
static __attribute__((unused)) struct device_node *of_node_get(struct device_node *n){n->refs++;return n;}
static __attribute__((unused)) void of_node_put(struct device_node *n){assert(n->refs>0);n->refs--;}
static __attribute__((unused)) int devm_add_action_or_reset(struct device *dev,void (*fn)(void *),void *data){if(fail_action && actions+1==(unsigned)fail_action){fn(data);return -ENOMEM;}assert(actions<3);action[actions].fn=fn;action[actions++].data=data;return 0;}

static struct regulator_init_data *of_get_regulator_init_data(struct device *d,struct device_node *n,const struct regulator_desc *desc){(void)d;assert(desc);parses++;if(n==inject_at){inject_root->child=inject_node;}return n->bad_init?NULL:&init;}
static int dev_err_probe(struct device *d,int e,const char *fmt,...){(void)d;(void)fmt;return e;}
static struct regulator_dev dummy;
static struct regulator_dev *devm_regulator_register(struct device *dev,const struct regulator_desc *desc,const struct regulator_config *c){assert(c->dev==dev->parent && c->regmap && c->init_data && c->of_node && c->of_node->available);assert(!strcmp(c->of_node->name,desc->name));registered[registrations++]=desc;if(fail_registration && registrations==(unsigned)fail_registration)return ERR_PTR(-EPROBE_DEFER);return &dummy;}
static int regmap_read(struct regmap *m,unsigned reg,unsigned *val){m->reads++;if(m->error)return m->error;*val=m->bytes[reg];return 0;}
static int regmap_update_bits(struct regmap *m,unsigned reg,unsigned mask,unsigned value){m->writes++;m->reg=reg;m->mask=mask;m->value=value;if(m->error)return m->error;m->bytes[reg]=(m->bytes[reg]&~mask)|(value&mask);return 0;}
/* ACTUAL CONSTANTS */
/* ACTUAL HELPERS */
/* ACTUAL DRIVER */
static int probe(struct platform_device *p){int ret=s2mpg14_regulator_probe(p);while(actions){--actions;action[actions].fn(action[actions].data);}return ret;}

int main(void){
 struct regmap map={0};unsigned cases=0;
 const unsigned regs[]={0x32,0x33,0x3d}, masks[]={0x7f,0x3f,0x3f},eregs[]={0x44,0x33,0x3d},emasks[]={3,0xc0,0xc0};
 const unsigned mins[]={300000,725000,1800000},steps[]={12500,12500,25000},counts[]={128,64,64};
 assert(ARRAY_SIZE(s2mpg14_regulators)==3);
 for(unsigned i=0;i<3;i++){
  const struct regulator_desc *d=&s2mpg14_regulators[i];struct regulator_dev r={d,&map};
  assert(d->vsel_reg==regs[i] && d->vsel_mask==masks[i] && d->enable_reg==eregs[i] && d->enable_mask==emasks[i]);
  assert(d->n_voltages==counts[i] && d->min_uV==(int)mins[i] && d->uV_step==(int)steps[i] && d->enable_time==128 && !d->enable_val && !d->apply_bit);cases++;
  for(unsigned sel=0;sel<counts[i];sel++){
   unsigned voltage=mins[i]+steps[i]*sel;assert(d->ops->list_voltage(&r,sel)==(int)voltage);assert(d->ops->map_voltage(&r,voltage,voltage)==(int)sel);cases++;
   for(unsigned prior=0;prior<256;prior++){
    memset(&map,0,sizeof(map));map.bytes[regs[i]]=prior;assert(d->ops->set_voltage_sel(&r,sel)==0);assert(map.writes==1 && map.mask==masks[i] && map.reg==regs[i]);assert(map.bytes[regs[i]]==((prior&~masks[i])|sel));assert(d->ops->get_voltage_sel(&r)==(int)sel);cases++;
   }
  }
  assert(d->ops->list_voltage(&r,counts[i])==-EINVAL);assert(d->ops->map_voltage(&r,mins[i]+steps[i]*counts[i],mins[i]+steps[i]*counts[i])==-EINVAL);cases++;
  for(unsigned prior=0;prior<256;prior++){
   memset(&map,0,sizeof(map));map.bytes[eregs[i]]=prior;assert(d->ops->is_enabled(&r)==!!(prior&emasks[i]));assert(d->ops->enable(&r)==0);assert(map.writes==1 && map.bytes[eregs[i]]==(prior|emasks[i]));assert(d->ops->disable(&r)==0);assert(map.writes==2 && map.bytes[eregs[i]]==(prior&~emasks[i]));cases++;
  }
  const int errors[]={-EIO,-ETIMEDOUT,-EAGAIN,-EACCES};
  for(unsigned e=0;e<4;e++){map.error=errors[e];map.writes=map.reads=0;assert(d->ops->enable(&r)==errors[e]);assert(d->ops->disable(&r)==errors[e]);assert(d->ops->set_voltage_sel(&r,0)==errors[e]);assert(d->ops->get_voltage_sel(&r)==errors[e]);assert(d->ops->is_enabled(&r)==errors[e]);assert(map.writes==3 && map.reads==2);cases++;}map.error=0;
 }
 struct sec_pmic_dev sec={S2MPG14,&map};struct device_node rail[4]={{.name="ldo8m",.available=true},{.name="ldo9m",.available=true},{.name="ldo19m",.available=true},{.name="ldo1m",.available=false}};
 for(unsigned i=0;i<3;i++)rail[i].next=&rail[i+1];
 struct device_node regulators={.name="regulators",.available=true,.child=rail},root={.child=&regulators};
 struct device parent={.of_node=&root,.data=&sec};struct platform_device p={.dev={.parent=&parent}};
 assert(!probe(&p));assert(registrations==3 && parses==3);cases++;
 rail[3].available=true;registrations=parses=0;assert(probe(&p)==-EINVAL && !registrations);cases++;
 rail[3].name="ldo8m";assert(probe(&p)==-EINVAL && !registrations);cases++;
 rail[3].available=false;rail[2].alias=true;assert(probe(&p)==-EINVAL && !registrations);cases++;rail[2].alias=false;
 rail[2].bad_init=true;assert(probe(&p)==-EINVAL && !registrations);cases++;rail[2].bad_init=false;
 regulators.available=false;assert(probe(&p)==-ENODEV && !registrations);cases++;regulators.available=true;
 sec.device_type=S2MPG10;assert(probe(&p)==-ENODEV && !registrations);cases++;sec.device_type=S2MPG14;
 sec.regmap_pmic=NULL;assert(probe(&p)==-ENODEV && !registrations);cases++;sec.regmap_pmic=&map;
 parent.data=NULL;assert(probe(&p)==-ENODEV && !registrations);cases++;parent.data=&sec;
 fail_registration=2;assert(probe(&p)==-EPROBE_DEFER && registrations==2);cases++;
 fail_registration=0;registrations=parses=0;rail[1].available=false;assert(!probe(&p) && registrations==2 && parses==2 && !strcmp(registered[0]->name,"ldo8m") && !strcmp(registered[1]->name,"ldo19m"));cases++;
 registrations=parses=0;rail[0].available=rail[2].available=false;assert(probe(&p)==-ENODEV && !registrations);cases++;
 rail[0].available=rail[1].available=rail[2].available=true;registrations=0;
 struct device_node added={.name="ldo1m",.available=true,.next=rail};inject_at=&rail[2];inject_root=&regulators;inject_node=&added;
 int changed=probe(&p);if(changed || registrations!=3){fprintf(stderr,"Validated node set was rescanned: ret=%d registrations=%u\n",changed,registrations);return 1;}cases++;
 inject_at=NULL;regulators.child=rail;registrations=0;fail_action=2;
 assert(probe(&p)==-ENOMEM && !registrations && !rail[0].refs && !rail[1].refs && !rail[2].refs);cases++;
 printf("S2MPG14 regulator: %u actual-C descriptor/helper/probe cases pass (UBSan; OF/devres modeled)\n",cases);
}
