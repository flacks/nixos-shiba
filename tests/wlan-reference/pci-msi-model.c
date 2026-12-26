// SPDX-License-Identifier: GPL-2.0-only
/* No hardware. Check the PCI core's early MSI accesses on both devices. */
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
    int discovery;
    u8 pm, msi;
    u16 initial, control;
};
struct pci_dev {
    struct pci_bus *bus;
    unsigned int devfn;
    u8 hdr_type, msi_cap, msix_cap;
    uint64_t msi_addr_mask;
};

static int pci_bus_read_config_byte(struct pci_bus *bus, unsigned fn, int pos, u8 *v)
{
    assert(!fn);
    if (bus->discovery && bus->reads == 0) {
        assert(pos == PCI_HEADER_TYPE);
        *v = bus->pm == 0x40 ? PCI_HEADER_TYPE_BRIDGE : PCI_HEADER_TYPE_NORMAL;
        bus->reads++;
        return 0;
    }
    assert(pos == 0x34 && (bus->discovery ? bus->reads == 2 :
                          bus->reads == 1 || bus->reads == 6));
    bus->reads++;
    *v = bus->pm;
    return 0;
}

static int pci_bus_read_config_word(struct pci_bus *bus, unsigned fn, int pos, u16 *v)
{
    /* MSI stops at its header. MSI-X must reach the end of the list.
     * The byte pointer and MSI control use their own callbacks.
     */
    static const int endpoint[] = {6, -1, 0x48, 0x58, -1, 6, -1, 0x48, 0x58, 0x68, 0xac};
    static const u16 ep_words[] = {0x10, 0, 0x5801, 0x6805, 0, 0x10, 0, 0x5801, 0x6805, 0xac09, 0x0010};
    static const int root[] = {6, -1, 0x40, 0x50, -1, 6, -1, 0x40, 0x50, 0x70};
    static const u16 rc_words[] = {0x10, 0, 0x5001, 0x7005, 0, 0x10, 0, 0x5001, 0x7005, 0x0010};
    unsigned i = bus->reads++;
    assert(!fn);
    if (bus->discovery) {
        /* The bus helper adds a header byte, then follows the same
         * status, pointer and list entries as the full MSI-X search.
         */
        assert(i == 1 || i >= 3);
        i += 4;
    }
    if (bus->pm == 0x40) {
        assert(i < 10 && pos == root[i]);
        *v = rc_words[i];
    } else {
        assert(i < 11 && pos == endpoint[i]);
        *v = ep_words[i];
    }
    return 0;
}

static int pci_read_config_word(struct pci_dev *dev, int pos, u16 *v)
{
    struct pci_bus *bus = dev->bus;
    assert(bus->reads == 4 && pos == bus->msi + 2);
    bus->reads++;
    *v = bus->mode == READ_ERROR ? 0xffff : bus->control;
    return bus->mode == READ_ERROR ? 0x86 : 0;
}

static int pci_write_config_word(struct pci_dev *dev, int pos, u16 value)
{
    struct pci_bus *bus = dev->bus;
    assert(bus->reads == 5 && !bus->writes && pos == bus->msi + 2);
    bus->writes++;
    assert(value == (bus->mode == READ_ERROR ? 0xfffe : (bus->initial & ~1)));
    if (bus->mode != ENABLED) return 0x88;
    bus->control = value;
    return 0;
}

#include "pci-msi.h"

static void run(u8 header, u8 pm, u8 msi, u16 initial, unsigned reads)
{
    for (enum scenario mode = MEASURED; mode <= READ_ERROR; mode++) {
        u16 start = mode == ENABLED || mode == REFUSED ? initial | 1 : initial;
        struct pci_bus bus = {
            .mode = mode, .pm = pm, .msi = msi,
            .initial = initial, .control = start,
        };
        struct pci_dev dev = { .bus = &bus, .hdr_type = header };
        pci_msi_init(&dev);
        assert(dev.msi_cap == msi && bus.reads == 5);
        u16 response = mode == READ_ERROR ? 0xffff : start;
        assert(dev.msi_addr_mask == (response & 0x80 ? 0 : DMA_BIT_MASK(32)));
        pci_msix_init(&dev);
        assert(!dev.msix_cap && bus.reads == reads);
        assert(bus.writes == (mode == READ_ERROR || (start & 1)));
        assert(bus.control == (mode == REFUSED || mode == READ_ERROR ? start : start & ~1));
    }
}

static void discover(u8 pm, int id, u8 pos, unsigned reads)
{
    struct pci_bus bus = { .pm = pm, .discovery = 1 };
    assert(pci_bus_find_capability(&bus, 0, id) == pos);
    assert(bus.reads == reads && !bus.writes);
}

int main(void)
{
    /* Check pre-registration capability lookup on both private buses. */
    discover(0x40, PCI_CAP_ID_PM, 0x40, 4);
    discover(0x40, PCI_CAP_ID_MSI, 0x50, 5);
    discover(0x40, PCI_CAP_ID_EXP, 0x70, 6);
    discover(0x40, PCI_CAP_ID_MSIX, 0, 6);
    discover(0x48, PCI_CAP_ID_PM, 0x48, 4);
    discover(0x48, PCI_CAP_ID_MSI, 0x58, 5);
    discover(0x48, PCI_CAP_ID_EXP, 0xac, 7);
    discover(0x48, PCI_CAP_ID_MSIX, 0, 7);
    puts("PCI bus capability discovery passed eight lookups with 44 reads and no writes.");
    run(PCI_HEADER_TYPE_BRIDGE, 0x40, 0x50, 0x008a, 10);
    run(PCI_HEADER_TYPE_NORMAL, 0x48, 0x58, 0x008a, 11);
    puts("PCI MSI and MSI-X passed both lists, enabled MSI, refusals and read errors.");
    return 0;
}
