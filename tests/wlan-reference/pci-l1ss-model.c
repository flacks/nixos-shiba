// SPDX-License-Identifier: GPL-2.0-only
/* Linux L1 substate initialization with synthetic and measured inputs.
 * Configuration accesses operate only on arrays in this process.
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <linux/pci_regs.h>

typedef uint32_t u32;
typedef uint64_t u64;
#define BIT(n) (1U << (n))
#define NSEC_PER_USEC 1000
#define max(a, b) ((a) > (b) ? (a) : (b))
#define roundup(n, d) ((((n) + (d) - 1) / (d)) * (d))
#define FIELD_MAX(mask) ((u32)(mask) >> __builtin_ctz(mask))
#define FIELD_GET(mask, x) (((x) & (mask)) >> __builtin_ctz(mask))
#define FIELD_PREP(mask, x) (((u32)(x) << __builtin_ctz(mask)) & (mask))
#define pci_err(dev, ...) do { (void)(dev); abort(); } while (0)

struct pci_dev {
    int l1ss;
    bool ltr_path;
    u32 *regs;
};
struct pcie_link_state {
    struct pci_dev *pdev, *downstream;
    unsigned aspm_support, aspm_enabled;
};

static struct pci_dev port, chip;
static unsigned reads, writes, refused;
static struct { const struct pci_dev *dev; int offset; u32 value; } trace[9];

static int index_of(const struct pci_dev *dev, int pos)
{
    int offset = pos - dev->l1ss;
    assert(dev->l1ss && (dev == &port || dev == &chip));
    assert(offset == PCI_L1SS_CAP || offset == PCI_L1SS_CTL1 || offset == PCI_L1SS_CTL2);
    return offset / 4 - 1;
}

static void pci_read_config_dword(const struct pci_dev *dev, int pos, u32 *value)
{
    *value = dev->regs[index_of(dev, pos)];
    reads++;
}

static void pci_write_config_dword(const struct pci_dev *dev, int pos, u32 value)
{
    assert(writes < 9 && pos != dev->l1ss + PCI_L1SS_CAP);
    trace[writes++] = (typeof(*trace)){dev, pos - dev->l1ss, value};
    if (writes != refused)
        dev->regs[index_of(dev, pos)] = value;
}

#include "pci-l1ss.h"

static void expect(unsigned n, struct pci_dev *dev, int offset, u32 value)
{
    assert(n < writes && trace[n].dev == dev);
    assert(trace[n].offset == offset && trace[n].value == value);
}

/* Synthetic common-mode times 8/12 us and power-on times 30/4 us.
 * Linux should encode 48 us as 47 units of 1024 ns.
 */
static void run(unsigned parent, unsigned child, bool ltr, unsigned p_en, unsigned c_en,
                bool matched)
{
    const u32 threshold = 0x402f0000, restore = 0x0c00, power = 0x19;
    u32 p[] = {0x190800 | parent, p_en, 0};
    u32 c[] = {0x100c00 | child, c_en, 0};
    struct pcie_link_state link = { .pdev = &port, .downstream = &chip };
    port = (struct pci_dev){0x400, false, p};
    chip = (struct pci_dev){0x240, ltr, c};
    if (matched) {
        p[1] = c[1] = threshold | restore;
        p[2] = c[2] = power;
    }
    reads = writes = 0;
    aspm_l1ss_init(&link);

    unsigned both = parent & child;
    bool pm = (both & 0x11) == 0x11;
    bool aspm = ltr && (both & 0x14) == 0x14;
    assert(!!(link.aspm_support & PCIE_LINK_STATE_L1_2_PCIPM) == pm);
    assert(!!(link.aspm_support & PCIE_LINK_STATE_L1_2) == aspm);
    if (!(pm || aspm) || matched) {
        assert(!writes);
        return;
    }

    bool disable = (p_en | c_en) & 5;
    unsigned i = 0;
    if (disable) {
        expect(i++, &chip, 8, c_en & ~5U);
        expect(i++, &port, 8, p_en & ~5U);
    }
    expect(i++, &port, 12, power);
    expect(i++, &chip, 12, power);
    expect(i++, &port, 8, restore | (p_en & ~5U));
    expect(i++, &port, 8, threshold | restore | (p_en & ~5U));
    expect(i++, &chip, 8, threshold | (c_en & ~5U));
    if (disable) {
        expect(i++, &port, 8, threshold | restore | p_en);
        expect(i++, &chip, 8, threshold | c_en);
    }
    assert(writes == i && reads == 8 + i);
}

/* Two matching passes on the Gen1 link, before common-clock setup.
 * 2 + 4 + max(70, 8) + max(150, 50) = 226 us, rounded to 221 * 1024 ns.
 * Replaying the helper models requested writes, not hardware acceptance.
 */
static void pixel(bool ltr, unsigned drop)
{
    u32 p[] = {0x0079461f, 0x00004600, 0x00000028};
    u32 c[] = {0x0029081f, 0x00000000, 0x00000028};
    const unsigned support = PCIE_LINK_STATE_L1_1 | PCIE_LINK_STATE_L1_1_PCIPM |
                             PCIE_LINK_STATE_L1_2_PCIPM | (ltr ? PCIE_LINK_STATE_L1_2 : 0);
    port = (struct pci_dev){0x160, false, p};
    chip = (struct pci_dev){0x240, ltr, c};

    /* A second initialization still sees different restore fields. */
    for (unsigned pass = 0; pass < 2; pass++) {
        struct pcie_link_state link = { .pdev = &port, .downstream = &chip };
        reads = writes = 0;
        refused = pass ? 0 : drop;
        aspm_l1ss_init(&link);
        assert(link.aspm_support == support && !link.aspm_enabled);
        assert(reads == 13 && writes == 5);
        expect(0, &port, 12, 0x79);
        expect(1, &chip, 12, 0x79);
        expect(2, &port, 8, pass && drop != 4 ? 0x40dd4600 : 0x4600);
        expect(3, &port, 8, 0x40dd4600);
        expect(4, &chip, 8, 0x40dd0000);
        assert(p[1] == (refused == 4 ? 0x4600 : 0x40dd4600));
        assert(c[1] == (refused == 5 ? 0 : 0x40dd0000));
        assert(p[2] == (refused == 1 ? 0x28 : 0x79));
        assert(c[2] == (refused == 2 ? 0x28 : 0x79));
    }
    port.regs = chip.regs = NULL;
}

int main(void)
{
    struct pcie_link_state link = { .pdev = &port, .downstream = &chip };
    chip.l1ss = 0x240;
    aspm_l1ss_init(&link);
    port.l1ss = 0x400;
    chip.l1ss = 0;
    aspm_l1ss_init(&link);
    assert(!reads && !writes);

    for (unsigned p = 0; p < 32; p++)
        for (unsigned c = 0; c < 32; c++)
            for (unsigned ltr = 0; ltr < 2; ltr++)
                run(p, c, ltr, 0, 0, false);
    for (unsigned p = 0; p < 16; p++)
        for (unsigned c = 0; c < 16; c++)
            run(31, 31, false, p, c, false);
    run(31, 31, true, 0, 0, true);
    puts("PCI L1 substates passed 2048 capability cases, 256 enable pairs, missing headers and matching timings.");
    for (unsigned ltr = 0; ltr < 2; ltr++)
        for (unsigned drop = 0; drop <= 5; drop++)
            pixel(ltr, drop);
    puts("Pixel L1 substates requested five writes with and without LTR. Checked all drops and repeats.");
}
