// SPDX-License-Identifier: GPL-2.0-only
/* No hardware. Check the PCI core's early MSI accesses on the BCM4398. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <linux/pci_regs.h>

typedef uint8_t u8;
typedef uint16_t u16;
#define ALIGN_DOWN(a, b) ((a) & ~((b) - 1))
#define FIELD_GET(m, v) (((v) & (m)) >> __builtin_ctz(m))
#define DMA_BIT_MASK(n) ((1ULL << (n)) - 1)

enum scenario { MEASURED, ENABLED, REFUSED, READ_ERROR };
struct pci_bus {
    enum scenario mode;
    unsigned reads, writes;
    u16 control;
};
struct pci_dev {
    struct pci_bus *bus;
    unsigned int devfn;
    u8 hdr_type, msi_cap, msix_cap;
    uint64_t msi_addr_mask;
};

static int pci_bus_read_config_byte(struct pci_bus *bus, unsigned fn, int pos, u8 *v)
{
    assert(!fn && pos == 0x34 && (bus->reads == 1 || bus->reads == 6));
    bus->reads++;
    *v = 0x48;
    return 0;
}

static int pci_bus_read_config_word(struct pci_bus *bus, unsigned fn, int pos, u16 *v)
{
    /* MSI stops at 58. MSI-X must reach the end of the list. */
    static const int offsets[] = {6, -1, 0x48, 0x58, -1, 6, -1, 0x48, 0x58, 0x68, 0xac};
    static const u16 values[] = {0x10, 0, 0x5801, 0x6805, 0, 0x10, 0, 0x5801, 0x6805, 0xac09, 0x0010};
    assert(!fn && bus->reads < 11 && pos == offsets[bus->reads]);
    *v = values[bus->reads++];
    return 0;
}

static int pci_read_config_word(struct pci_dev *dev, int pos, u16 *v)
{
    struct pci_bus *bus = dev->bus;
    assert(bus->reads == 4 && pos == 0x5a);
    bus->reads++;
    *v = bus->mode == READ_ERROR ? 0xffff : bus->control;
    return bus->mode == READ_ERROR ? 0x86 : 0;
}

static int pci_write_config_word(struct pci_dev *dev, int pos, u16 value)
{
    struct pci_bus *bus = dev->bus;
    assert(bus->reads == 5 && !bus->writes && pos == 0x5a);
    bus->writes++;
    assert(value == (bus->mode == READ_ERROR ? 0xfffe : 0x008a));
    if (bus->mode != ENABLED) return 0x88;
    bus->control = value;
    return 0;
}

#include "pci-msi.h"

int main(void)
{
    for (enum scenario mode = MEASURED; mode <= READ_ERROR; mode++) {
        struct pci_bus bus = {
            .mode = mode,
            .control = mode == ENABLED || mode == REFUSED ? 0x008b : 0x008a,
        };
        struct pci_dev dev = { .bus = &bus };
        pci_msi_init(&dev);
        assert(dev.msi_cap == 0x58 && !dev.msi_addr_mask && bus.reads == 5);
        pci_msix_init(&dev);
        assert(!dev.msix_cap && bus.reads == 11);
        assert(bus.writes == (mode != MEASURED));
        assert(bus.control == (mode == REFUSED ? 0x008b : 0x008a));
    }
    puts("PCI MSI and MSI-X passed the endpoint list, enabled MSI, refusal and read error.");
    return 0;
}
