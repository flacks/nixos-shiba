/* SPDX-License-Identifier: GPL-2.0-only */
/* No PCI hardware. Exercise the same probe and write callbacks against
 * Linux's single-vector ordering in drivers/pci/msi/msi.c.
 */
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
#include <errno.h>
#include <linux/pci_regs.h>
typedef uint16_t u16;
typedef uint32_t u32;
#define __iomem
#define U32_MAX UINT32_MAX
#define test_bit(b, p) (*(p) & (1ul << (b)))
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v,x) ((v)=(x))
#define PCI_BUS_FLAGS_NO_MSI 1
#define PCI_IRQ_MSI 2
#define PCIBIOS_SUCCESSFUL 0
#define PCIBIOS_SET_FAILED 0x88
#define SHIBA_MSI_VECTOR 1
#define PCIE_MSI_ADDR_LO 0x820
#define PCIE_MSI_ADDR_HI 0x824
#define PCIE_MSI_INTR0_ENABLE 0x828
#define PCIE_MSI_INTR0_MASK 0x82c
#define PCIE_MSI_INTR0_STATUS 0x830
#define dev_info(...) do {} while(0)
struct pci_dev {unsigned int irq;bool msi_enabled;};
struct pci_bus {unsigned int bus_flags;};
struct shiba_phy_io {void *bridge, *cfg;};
struct shiba_wlan_msi {
	bool armed, event;
	unsigned int old_mask;
	struct {
		struct { u32 msi_data;unsigned long msi_irq_in_use[1];void*irq_domain; } pp;
	} pci;
};
struct shiba_host {
	struct shiba_wlan_msi msi;
	struct pci_bus *root,*child;
	struct {struct shiba_phy_io regs;} link;
	void *msg_owner;
	bool msg_failed;
};

static uint8_t cfg[256],init_cfg[256],dbi[0x900],init_dbi[0x900];
static struct pci_bus root,child;
static struct shiba_host host;
static struct pci_dev ep;
static bool link;
static int irq,writes,allocs,frees,drop,mode;
static void *current=&host;
static bool shiba_host_connected(struct shiba_phy_io *r)
{
	return r->cfg==cfg&&r->bridge==dbi&&link;
}
static u32 readl(void *p)
{
	u32 v;memcpy(&v,p,sizeof(v));return v;
}
static u16 readw(void *p)
{
	u16 v;memcpy(&v,p,sizeof(v));return v;
}
static void writew(u16 v,void *p)
{
	assert(p==cfg+4 || p==cfg+0x5a || p==cfg+0x64);
	if (p==cfg+4) assert(v==2||v==0x402);
	if (p==cfg+0x5a) assert(v==0x8a||v==0x8b);
	if (++writes!=drop) memcpy(p,&v,sizeof(v));
}
static void writel(u32 v,void *p)
{
	assert(p==cfg+0x5c || p==cfg+0x60);
	if (++writes!=drop) memcpy(p,&v,sizeof(v));
}
static void poke(void *p,u32 v){memcpy(p,&v,sizeof(v));}
static bool shiba_wlan_msi_check(struct shiba_wlan_msi *msi,struct pci_dev *dev)
{
	return root.bus_flags==1 && child.bus_flags==1 && !irq && msi->armed &&
		!msi->event && !dev->msi_enabled && !dev->irq &&
		readw(cfg+4)==2 && readw(cfg+0x5a)==0x8a &&
		readw(dbi+4)==2 && readl(dbi+PCIE_MSI_INTR0_MASK)==0x133;
}
static int pci_alloc_irq_vectors(struct pci_dev *,int,int,int);
static void pci_free_irq_vectors(struct pci_dev *);
static int pci_irq_vector(struct pci_dev *dev,int i){assert(i==0);return dev->irq;}
static unsigned int irq_find_mapping(void *d,int i){assert(d==&host&&i==0);return irq;}
static bool pci_dev_msi_enabled(struct pci_dev *dev){return dev->msi_enabled;}

#include "shiba-wlan-msi-preflight.h"

static void cfgwrite(int pos,int size,u32 val)
{
	assert(host.msg_owner==current);
	/* The Linux callers ignore the raw accessor's error return. */
	shiba_msg_write(&host,pos,size,val);
	assert(!(readw(cfg+4)&4));
	assert(!(readw(dbi+4)&4));
	if (readw(cfg+0x5a)==0x8b) {
		assert(readw(cfg+4)==0x402);
		assert(readl(cfg+0x5c)==0x60ffe000);
		assert(!readl(cfg+0x60)&&!readw(cfg+0x64));
	}
}
static int pci_alloc_irq_vectors(struct pci_dev *dev,int min,int max,int flags)
{
	assert(min==1 && max==1 && flags==PCI_IRQ_MSI);
	assert(!root.bus_flags&&!child.bus_flags);
	allocs++;
	cfgwrite(0x5a,2,0x8a);
	if (mode==1) return -ENOSPC;
	host.msi.pci.pp.msi_irq_in_use[0]=1;
	irq=94;
	cfgwrite(0x5a,2,0x8a);
	cfgwrite(0x5c,4,mode==2?0x12345000:0x60ffe000);
	cfgwrite(0x60,4,mode==3?1:0);
	cfgwrite(0x64,2,mode==4?1:0);
	dev->msi_enabled=true;
	cfgwrite(4,2,0x402);
	cfgwrite(0x5a,2,0x8b);
	dev->irq=mode==5?95:irq;
	if (mode==6) host.msi.event=true;
	if (mode==7) poke(dbi+PCIE_MSI_INTR0_MASK,0x132);
	return 1;
}
static void pci_free_irq_vectors(struct pci_dev *dev)
{
	frees++;
	cfgwrite(0x5a,2,0x8a);
	cfgwrite(4,2,2);
	dev->msi_enabled=false;
	dev->irq=0;
	if (mode!=8) {
		cfgwrite(0x5a,2,0x8a);
		cfgwrite(0x5c,4,0);
		cfgwrite(0x60,4,0);
		cfgwrite(0x64,2,0);
	}
	irq=0;
	host.msi.pci.pp.msi_irq_in_use[0]=0;
}
static void init(int m,int fail)
{
	mode=m;drop=fail;frees=allocs=writes=irq=0;
	host=(struct shiba_host){};
	ep=(struct pci_dev){};
	link=true;
	host.msi.armed=true;
	host.msi.old_mask=0x132;
	host.msi.pci.pp.msi_data=0x60ffe000;
	host.msi.pci.pp.irq_domain=&host;
	host.root=&root;
	host.child=&child;
	host.link.regs.bridge=dbi;
	host.link.regs.cfg=cfg;
	root.bus_flags=child.bus_flags=1;
	memset(cfg,0,sizeof(cfg));
	memset(dbi,0,sizeof(dbi));
	poke(cfg+4,0x00100002);
	poke(cfg+0x58,0x008a6805);
	poke(cfg+0x5c,0x01112000);
	poke(cfg+0x60,2);
	poke(cfg+0x64,0x123);
	poke(dbi+4,0x00100002);
	poke(dbi+PCIE_MSI_ADDR_LO,0x60ffe000);
	poke(dbi+PCIE_MSI_INTR0_ENABLE,1);
	poke(dbi+PCIE_MSI_INTR0_MASK,0x133);
	memcpy(init_cfg,cfg,sizeof(cfg));memcpy(init_dbi,dbi,sizeof(dbi));
}
static int cycle(void)
{
	int ret=shiba_msg_cycle(&host,&ep);
	assert(!host.msg_owner&&!irq&&!ep.msi_enabled);
	assert(!memcmp(init_cfg,cfg,sizeof(cfg)));
	assert(root.bus_flags==1&&child.bus_flags==1);
	assert(frees==allocs-(mode==1));
	assert(mode==7||!memcmp(init_dbi,dbi,sizeof(dbi)));
	return ret;
}
int main(void)
{
	init(0,0);
	assert(!cycle() && frees==1);
	int n=writes;
	for(int i=1;i<=7;i++){
		init(i,0);assert(cycle()<0);
	}
	init(8,0);
	assert(!cycle());
	for(int i=1;i<=n;i++){
		init(0,i);
		int ret=shiba_msg_cycle(&host,&ep);
		assert(!host.msg_owner&&!ep.msi_enabled&&!irq);
		assert(readw(cfg+4)==2&&readw(dbi+4)==2);
		assert(ret||!memcmp(init_cfg,cfg,sizeof(cfg)));
		if (i>=3&&i<=9) assert(ret<0);
	}
	init(0,0);
	for(int pos=0;pos<4096;pos++){
		assert(shiba_msg_write(&host,pos,4,6));
		assert(shiba_msg_write(&host,pos,2,6));
	}
	assert(!writes);
	init(0,0);link=false;assert(cycle()<0 && !allocs);
	init(0,0);host.msi.armed=false;assert(cycle()<0 && !allocs);
	printf("PASS masked MSI cycle + teardown, 7 allocation faults, alternate teardown, %d dropped writes, 8192 BME denials, bad link/arm\n",n);
}
