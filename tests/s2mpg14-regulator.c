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
#define MODULE_DEVICE_TABLE(type, table) \
 static const void *const device_table_##type __attribute__((used)) = table
struct regmap {unsigned char bytes[256];int error;unsigned reads,writes,reg,mask,value;};
struct device_node {const char *name;bool available,alias,bad_init;int refs;struct device_node *child,*next;const char *compatible;bool has_status;};
struct device {struct device *parent;struct device_node *of_node;void *data;};
struct platform_device {struct device dev;};
struct platform_device_id {const char *name;};
struct regulator_dev;
struct regulator_ops {int (*list_voltage)(struct regulator_dev*,unsigned);int (*map_voltage)(struct regulator_dev*,int,int);int (*get_voltage_sel)(struct regulator_dev*);int (*set_voltage_sel)(struct regulator_dev*,unsigned);int (*is_enabled)(struct regulator_dev*);int (*enable)(struct regulator_dev*);int (*disable)(struct regulator_dev*);};
struct regulator_desc {const char *name;const struct regulator_ops *ops;void *owner;unsigned type,id,n_voltages,linear_min_sel,vsel_reg,vsel_mask,enable_reg,enable_mask,enable_val,disable_val,enable_is_inverted,enable_time,apply_bit,apply_reg;int min_uV,uV_step;};
struct regulation_constraints { int min_uV, max_uV; bool boot_on, always_on; };
struct regulator_init_data {struct regulation_constraints constraints;};
struct regulator_config {struct device *dev;struct regmap *regmap;struct device_node *of_node;struct regulator_init_data *init_data;};
struct regulator_dev {const struct regulator_desc *desc;struct regmap *regmap;};
enum {S2MPG10,S2MPG14};
struct sec_pmic_dev {int device_type;struct regmap *regmap_pmic;};
static unsigned registrations,parses;static int fail_registration;static const struct regulator_desc *registered[5];
static void of_node_put(struct device_node *n);
static void node_cleanup(struct device_node **p){if(*p)of_node_put(*p);}
#define __free(t) __attribute__((cleanup(node_cleanup)))
#define for_each_available_child_of_node_scoped(parent, iter) \
 for(struct device_node *iter=(parent)->child;iter;iter=iter->next) if(iter->available)
static void *dev_get_drvdata(struct device *d){return d->data;}
static bool of_device_is_available(struct device_node *n){return n && n->available;}
static struct device_node *of_get_child_by_name(struct device_node *p,const char *name){assert(!strcmp(name,"regulators"));if(!p || !p->child)return NULL;p->child->refs++;return p->child;}
static bool of_node_name_eq(const struct device_node *n,const char *name){return !strcmp(n->name,name);}
static bool of_property_present(struct device_node *n,const char *name)
{
 if (!strcmp(name, "status"))
  return n->has_status;
 assert(!strcmp(name, "regulator-compatible"));
 return n->alias;
}
static __attribute__((unused)) bool of_device_is_compatible(struct device_node *n,const char *compatible)
{
 return n && n->compatible && !strcmp(n->compatible, compatible);
}
static struct regulator_init_data init[5];
static struct device_node *inject_at,*inject_root,*inject_node;
static unsigned actions;static int fail_action;
static struct {void (*fn)(void *);void *data;} action[8];
static __attribute__((unused)) struct device_node *of_node_get(struct device_node *n){n->refs++;return n;}
static __attribute__((unused)) void of_node_put(struct device_node *n){assert(n->refs>0);n->refs--;}
static __attribute__((unused)) int devm_add_action_or_reset(struct device *dev,void (*fn)(void *),void *data){if(fail_action && actions+1==(unsigned)fail_action){fn(data);return -ENOMEM;}assert(actions<8);action[actions].fn=fn;action[actions++].data=data;return 0;}

static struct regulator_init_data *of_get_regulator_init_data(struct device *d,struct device_node *n,const struct regulator_desc *desc){(void)d;assert(desc);parses++;if(n==inject_at){inject_root->child=inject_node;}return n->bad_init?NULL:&init[desc->id];}
static int dev_err_probe(struct device *d,int e,const char *fmt,...){(void)d;(void)fmt;return e;}
static struct regulator_dev dummy;
static struct regulator_dev *devm_regulator_register(struct device *dev,const struct regulator_desc *desc,const struct regulator_config *c){assert(c->dev==dev->parent && c->regmap && c->init_data && c->of_node && c->of_node->available);assert(!strcasecmp(c->of_node->name,desc->name));registered[registrations++]=desc;if(fail_registration && registrations==(unsigned)fail_registration)return ERR_PTR(-EPROBE_DEFER);return &dummy;}
static int regmap_read(struct regmap *m,unsigned reg,unsigned *val){m->reads++;if(m->error)return m->error;*val=m->bytes[reg];return 0;}
static int regmap_update_bits(struct regmap *m,unsigned reg,unsigned mask,unsigned value){m->writes++;m->reg=reg;m->mask=mask;m->value=value;if(m->error)return m->error;m->bytes[reg]=(m->bytes[reg]&~mask)|(value&mask);return 0;}
/* ACTUAL CONSTANTS */
/* ACTUAL HELPERS */
#ifdef CONFIG_SHIBA_RAM_TOUCH_PROVIDER
#define pr_info(...) ((void)0)
static int readers;
static int shiba_ram_acpm_provider_probe(struct platform_device *pdev)
{
 assert(registrations == 2 && registered[0]->id == S2MPG14_LDO4M);
 assert(registered[1]->id == S2MPG14_LDO25M);
 readers++;
 return 0;
}
#endif
/* ACTUAL DRIVER */
static void release_actions(unsigned int first)
{
 while (actions > first) {
  --actions;
  action[actions].fn(action[actions].data);
 }
}

static int probe(struct platform_device *p)
{
 unsigned int first = actions;
 int ret = s2mpg14_regulator_probe(p);

 release_actions(first);
 return ret;
}

/* The adapter tests use the real adapter and regulator probe with modeled OF. */
struct acpm_handle { int unused; };
struct property { int unused; };
struct of_changeset {
 struct device_node *to_disable[8];
 bool had_status[8];
 unsigned int count;
};

static struct acpm_handle acpm;
static struct device_node acpm_node;
static struct of_changeset changeset_storage;
static struct sec_pmic_dev *stock_pmic;
static int populate_error, regulator_probe_error;
static unsigned int populates, fail_edit, edits;

static struct device_node *of_find_compatible_node(void *from, void *type,
                                                    const char *compatible)
{
 assert(!strcmp(compatible, "google,gs-acpm-ipc"));
 return of_node_get(&acpm_node);
}

static struct acpm_handle *devm_acpm_get_by_node(struct device *dev, struct device_node *node)
{
 assert(node == &acpm_node);
 return &acpm;
}

static void platform_set_drvdata(struct platform_device *pdev, void *value)
{
 pdev->dev.data = value;
}

static struct device_node *of_get_next_available_child(struct device_node *parent,
                                                        struct device_node *previous)
{
 assert(!previous);
 return parent->child && parent->child->available ? of_node_get(parent->child) : NULL;
}

static __attribute__((unused)) bool of_machine_is_compatible(const char *compatible)
{
 assert(!strcmp(compatible, "google,ZUMA SHIBA"));
 return true;
}

static struct property *of_find_property(struct device_node *node, const char *name, int *len)
{
 static struct property status;

 return !strcmp(name, "status") && node->has_status ? &status : NULL;
}

#define GFP_KERNEL 0
static __attribute__((unused)) void *devm_kzalloc(struct device *dev, size_t len, int flags)
{
 assert(len == sizeof(changeset_storage));
 return &changeset_storage;
}

static void dev_info(struct device *dev, const char *msg, ...) {}
static __attribute__((unused)) void pr_warn(const char *msg, ...) {}

static void of_changeset_init(struct of_changeset *cs)
{
 cs->count = 0;
}

static int of_changeset_remove_property(struct of_changeset *cs, struct device_node *node,
                                        struct property *prop)
{
 assert(!"unexpected property removal");
 return -EINVAL;
}

static int queue_disable(struct of_changeset *cs, struct device_node *node,
                         const char *name, const char *value)
{
 assert(!strcmp(name, "status") && !strcmp(value, "disabled") && node->available);
 if (++edits == fail_edit)
  return -ENOMEM;
 assert(cs->count < ARRAY_SIZE(cs->to_disable));
 cs->to_disable[cs->count] = node;
 cs->had_status[cs->count++] = node->has_status;
 return 0;
}

static __attribute__((unused)) int of_changeset_add_prop_string(struct of_changeset *cs,
                                                                struct device_node *node,
                                                                const char *name,
                                                                const char *value)
{
 assert(!node->has_status);
 return queue_disable(cs, node, name, value);
}

static __attribute__((unused)) int of_changeset_update_prop_string(struct of_changeset *cs,
                                                                   struct device_node *node,
                                                                   const char *name,
                                                                   const char *value)
{
 assert(node->has_status);
 return queue_disable(cs, node, name, value);
}

static int of_changeset_apply(struct of_changeset *cs)
{
 for (unsigned int i = 0; i < cs->count; i++) {
  cs->to_disable[i]->available = false;
  cs->to_disable[i]->has_status = true;
 }
 return 0;
}

static __attribute__((unused)) int of_changeset_revert(struct of_changeset *cs)
{
 for (unsigned int i = 0; i < cs->count; i++) {
  cs->to_disable[i]->available = true;
  cs->to_disable[i]->has_status = cs->had_status[i];
 }
 return 0;
}

static void of_changeset_destroy(struct of_changeset *cs)
{
 cs->count = 0;
}

static int devm_of_platform_populate(struct device *dev)
{
 struct device pmic = { .of_node = dev->of_node->child, .data = stock_pmic };
 struct platform_device child = { .dev = { .parent = &pmic } };

 assert(dev->data == &acpm);
 populates++;
 if (populate_error)
  return populate_error;
 regulator_probe_error = probe(&child);
 return 0;
}

/* ACTUAL ACPM ADAPTER */

static void test_stock_regulator_probe(void)
{
 struct device_node rails[] = {
  { .name = "BUCK1M", .available = true, .has_status = true },
  { .name = "LDO4M", .available = true },
  { .name = "LDO5M", .available = true },
  { .name = "LDO6M", .has_status = true },
  { .name = "LDO8M", .available = true },
  { .name = "LDO9M", .available = true },
  { .name = "LDO19M", .available = true },
  { .name = "LDO25M", .available = true },
 };
 struct device_node regulators = { .name = "regulators", .available = true, .child = rails };
 struct device_node pmic = {
  .name = "s2mpg14mfd",
  .available = true,
  .compatible = "samsung,s2mpg14mfd",
  .child = &regulators,
 };
 struct device_node container = { .child = &pmic };
 struct platform_device pdev = { .dev = { .of_node = &container } };
 struct regmap map = {};
 struct sec_pmic_dev sec = { S2MPG14, &map };

 for (unsigned int i = 1; i < ARRAY_SIZE(rails); i++)
  rails[i - 1].next = &rails[i];
 stock_pmic = &sec;
 registrations = parses = 0;
#ifdef CONFIG_SHIBA_RAM_TOUCH_PROVIDER
 struct regulation_constraints *a = &init[S2MPG14_LDO4M].constraints;
 struct regulation_constraints *b = &init[S2MPG14_LDO25M].constraints;
 struct device parent = { .of_node = &pmic, .data = &sec };
 struct platform_device cell = { .dev = { .parent = &parent } };

 a->min_uV = a->max_uV = 3300000;
 b->min_uV = b->max_uV = 1800000;
 assert(shiba_acpm_mfd_probe(&pdev) == 0 && !regulator_probe_error);
 assert(edits == 5 && parses == 2 && registrations == 2 && readers == 1);
 for (unsigned i = 0; i < ARRAY_SIZE(rails); ++i)
  assert(rails[i].available == (i == 1 || i == 7));
 registrations = readers = 0;
 for (unsigned i = 0; i < 2; ++i) {
  struct regulation_constraints *c = i ? b : a;
  c->boot_on = true;
  assert(probe(&cell) == -EINVAL && !registrations);
  c->boot_on = false;
  c->always_on = true;
  assert(probe(&cell) == -EINVAL && !registrations);
  c->always_on = false;
  c->min_uV--;
  assert(probe(&cell) == -EINVAL && !registrations);
  c->min_uV++;
  c->max_uV++;
  assert(probe(&cell) == -EINVAL && !registrations);
  c->max_uV--;
  rails[i ? 1 : 7].available = false;
  assert(probe(&cell) == -EINVAL && !registrations);
  rails[i ? 1 : 7].available = true;
 }
 rails[4].available = true;
 assert(probe(&cell) == -EINVAL && !registrations);
 rails[4].available = false;
 for (fail_registration = 1; fail_registration <= 2; ++fail_registration) {
  registrations = 0;
  assert(probe(&cell) == -EPROBE_DEFER && registrations == (unsigned)fail_registration);
 }
 assert(!readers && !map.writes);
 release_actions(0);
 assert(rails[4].available && rails[5].available && rails[6].available);
 assert(!pmic.refs && !acpm_node.refs);
 return;
#endif
 assert(!shiba_acpm_mfd_probe(&pdev));
 if (regulator_probe_error || registrations != 5) {
  fprintf(stderr, "Shiba stock rails failed to register: probe=%d count=%u\n",
          regulator_probe_error, registrations);
  assert(false);
 }
 assert(populates == 1 && edits == 2);
 assert(!rails[0].available && !rails[2].available && !rails[3].available);
 assert(!strcmp(registered[3]->name, "ldo4m") && !strcmp(registered[4]->name, "ldo25m"));
 release_actions(0);
 assert(rails[0].available && rails[0].has_status);
 assert(rails[2].available && !rails[2].has_status);
 assert(!rails[3].available && rails[3].has_status && !pmic.refs && !acpm_node.refs);

 /* Failing a queued edit must leave the input tree intact and avoid population. */
 edits = 0;
 fail_edit = 2;
 assert(shiba_acpm_mfd_probe(&pdev) == -ENOMEM && populates == 1);
 assert(rails[0].available && rails[2].available && !actions);
 fail_edit = 0;

 /* A population failure releases the provider's changes before a retry. */
 populate_error = -ENOMEM;
 assert(shiba_acpm_mfd_probe(&pdev) == -ENOMEM && populates == 2);
 release_actions(0);
 assert(rails[0].available && rails[2].available && !rails[2].has_status);
 populate_error = 0;

 /* The standard binding still rejects the uppercase vendor node spelling. */
 struct device generic_pmic = { .of_node = &pmic, .data = &sec };
 struct platform_device generic_child = { .dev = { .parent = &generic_pmic } };

 pmic.compatible = "samsung,s2mpg14-pmic";
 rails[0].available = rails[2].available = false;
 registrations = 0;
 assert(probe(&generic_child) == -EINVAL && !registrations);
}

int main(void){
#ifdef CONFIG_SHIBA_RAM_TOUCH_PROVIDER
 test_stock_regulator_probe();
 puts("S2MPG14 RAM provider: only LDO4M/LDO25M registered, rejected unsafe constraints and probe failures");
 return 0;
#endif
 struct regmap map={0};unsigned cases=0;
 const unsigned regs[]={0x32,0x33,0x3d,0x2e,0x43}, masks[]={0x7f,0x3f,0x3f,0x3f,0x3f},eregs[]={0x44,0x33,0x3d,0x2e,0x43},emasks[]={3,0xc0,0xc0,0xc0,0xc0};
 const unsigned mins[]={300000,725000,1800000,1800000,700000},steps[]={12500,12500,25000,25000,25000},counts[]={128,64,64,64,64};
 assert(ARRAY_SIZE(s2mpg14_regulators)==5);
 for(unsigned i=0;i<5;i++){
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
 struct sec_pmic_dev sec={S2MPG14,&map};struct device_node rail[6]={{.name="ldo8m",.available=true},{.name="ldo9m",.available=true},{.name="ldo19m",.available=true},{.name="ldo4m",.available=true},{.name="ldo25m",.available=true},{.name="ldo1m",.available=false}};
 for(unsigned i=0;i<5;i++)rail[i].next=&rail[i+1];
 struct device_node regulators={.name="regulators",.available=true,.child=rail},root={.child=&regulators};
 struct device parent={.of_node=&root,.data=&sec};struct platform_device p={.dev={.parent=&parent}};
 assert(!probe(&p));assert(registrations==5 && parses==5);cases++;
 rail[5].available=true;registrations=parses=0;assert(probe(&p)==-EINVAL && !registrations);cases++;
 rail[5].name="ldo8m";assert(probe(&p)==-EINVAL && !registrations);cases++;
 rail[5].available=false;rail[4].alias=true;assert(probe(&p)==-EINVAL && !registrations);cases++;rail[4].alias=false;
 rail[4].bad_init=true;assert(probe(&p)==-EINVAL && !registrations);cases++;rail[4].bad_init=false;
 regulators.available=false;assert(probe(&p)==-ENODEV && !registrations);cases++;regulators.available=true;
 sec.device_type=S2MPG10;assert(probe(&p)==-ENODEV && !registrations);cases++;sec.device_type=S2MPG14;
 sec.regmap_pmic=NULL;assert(probe(&p)==-ENODEV && !registrations);cases++;sec.regmap_pmic=&map;
 parent.data=NULL;assert(probe(&p)==-ENODEV && !registrations);cases++;parent.data=&sec;
 fail_registration=2;assert(probe(&p)==-EPROBE_DEFER && registrations==2);cases++;
 fail_registration=0;registrations=parses=0;rail[1].available=false;assert(!probe(&p) && registrations==4 && parses==4 && !strcmp(registered[0]->name,"ldo8m") && !strcmp(registered[1]->name,"ldo19m") && !strcmp(registered[2]->name,"ldo4m") && !strcmp(registered[3]->name,"ldo25m"));cases++;
 registrations=parses=0;rail[0].available=rail[1].available=rail[2].available=rail[3].available=rail[4].available=false;assert(probe(&p)==-ENODEV && !registrations);cases++;
 rail[0].available=rail[1].available=rail[2].available=rail[3].available=rail[4].available=true;registrations=0;
 struct device_node added={.name="ldo1m",.available=true,.next=rail};inject_at=&rail[4];inject_root=&regulators;inject_node=&added;
 int changed=probe(&p);if(changed || registrations!=5){fprintf(stderr,"Validated node set was rescanned: ret=%d registrations=%u\n",changed,registrations);return 1;}cases++;
 inject_at=NULL;regulators.child=rail;registrations=0;fail_action=2;
 assert(probe(&p)==-ENOMEM && !registrations && !rail[0].refs && !rail[1].refs && !rail[2].refs && !rail[3].refs && !rail[4].refs);cases++;
 fail_action=0;
 test_stock_regulator_probe();
 cases+=4;
 printf("S2MPG14 regulator: %u actual-C descriptor/helper/probe cases pass (UBSan; OF/devres modeled)\n",cases);
}
