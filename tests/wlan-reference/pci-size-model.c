// SPDX-License-Identifier: GPL-2.0-only
/* Host-only PCIe configuration space sizing. No hardware accesses. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <linux/pci_regs.h>

typedef uint16_t u16;
typedef uint32_t u32;
#define __bitwise
#define CONFIG_PCI_QUIRKS 1
#define PCIBIOS_SUCCESSFUL 0
#define PCI_BUS_FLAGS_NO_EXTCFG 8
#define pci_is_pcie(dev) true
#define pci_find_capability(dev, id) (abort(), 0)

struct pci_bus { unsigned bus_flags; };
struct pci_dev {
    struct pci_bus *bus;
    u32 class, id, first;
    unsigned reads, fail, mirrors;
};

static int pci_read_config_dword(struct pci_dev *dev, int pos, u32 *value)
{
    unsigned n = ++dev->reads;
    assert(n <= 17);
    if (n == 1) {
        assert(pos == 0x100);
        *value = dev->first;
    } else if (n == 2) {
        assert(pos == 0);
        *value = dev->id;
    } else {
        assert(pos == (int)(n - 2) * 0x100);
        *value = n - 2 <= dev->mirrors ? dev->id : dev->first;
    }
    if (n != dev->fail) return PCIBIOS_SUCCESSFUL;
    *value = ~0U;
    return 0x86;
}

#include "pci-size.h"

static void check(unsigned flags, u32 first, unsigned mirrors, unsigned fail,
                  int size, unsigned reads)
{
    struct pci_bus bus = { .bus_flags = flags };
    struct pci_dev dev = {
        .bus = &bus, .class = 0x028000, .id = 0x444414e4, .first = first,
        .fail = fail, .mirrors = mirrors,
    };
    assert(pci_cfg_space_size(&dev) == size);
    assert(dev.reads == reads);
}

int main(void)
{
    const u32 aer = 0x13c10001; /* BCM4398, measured at 0x100 */
    check(PCI_BUS_FLAGS_NO_EXTCFG, aer, 0, 0, 256, 0);
    check(0, aer, 0, 0, 4096, 3);
    check(0, 0, 0, 0, 4096, 3);
    check(0, ~0U, 0, 0, 256, 1);
    check(0, aer, 0, 1, 256, 1);
    /* A failed alias check can still yield a 4 KiB result. */
    check(0, aer, 0, 2, 4096, 3);
    check(0, aer, 0, 3, 4096, 3);
    check(0, 0x444414e4, 15, 0, 256, 17);
    for (unsigned i = 3; i <= 17; i++)
        check(0, 0x444414e4, 15, i, 4096, i);
    puts("PCIe configuration size passed the BCM4398 header, disabled access, alias and read errors.");
    return 0;
}
