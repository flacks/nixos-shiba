// SPDX-License-Identifier: GPL-2.0-only
/* Run the target single-device scan and setup code. Stub firmware node
 * handling, quirks, device allocation and registration. Only the two
 * measured functions exist. Keep all configuration changes in memory.
 */
#define CONFIG_PCI_QUIRKS 1
#define PCI_BUS_FLAGS_NO_EXTCFG 8
#define IORESOURCE_PCI_FIXED 0
#define pci_channel_io_normal 1
#define pci_bus_type host
#define DMA_BIT_MASK(n) UINT64_MAX
#define dev_set_name(...) ((void)0)
#define pci_set_of_node(d) 0
#define pci_release_of_node(d) ((void)0)
#define pci_set_acpi_fwnode(d) ((void)0)
#define pci_dev_assign_slot(d) ((void)0)
#define pci_early_dump false
#define early_dump_pci_device(d) abort()
#define set_pcie_thunderbolt(d) ((void)0)
#define set_pcie_cxl(d) ((void)0)
#define set_pcie_untrusted(d) ((void)0)
#define pcie_get_supported_speeds(d) 0
#define pci_fixup_device(stage, d) ((void)0)
#define pci_set_removable(d) ((void)0)
#define pci_bus_put(b) ((void)0)
#define kfree(d) ((void)0)
#define pci_dev_put(d) ((void)0)
#undef pci_find_capability
static int pci_find_capability(struct pci_dev *d, int id)
{
    /* The separate capability tests exercise the real walker. */
    if (id == PCI_CAP_ID_EXP) return d == &root ? 0x70 : 0xac;
    assert(d == &root && id == PCI_CAP_ID_SSVID);
    return 0;
}

static unsigned int added;
static bool configure;
static struct pci_dev *scan_function(struct pci_bus *bus)
{
    assert(bus->number < 2);
    return bus->number ? &ep : &root;
}

static struct pci_dev *pci_get_slot(struct pci_bus *bus, int fn)
{
    assert(!fn);
    return added > bus->number ? scan_function(bus) : NULL;
}

static bool pci_bus_read_dev_vendor_id(struct pci_bus *bus, int fn, u32 *id, int timeout)
{
    assert(!fn && timeout == 60000);
    return !pci_read_config_dword(scan_function(bus), PCI_VENDOR_ID, id);
}

static struct pci_dev *pci_alloc_dev(struct pci_bus *bus)
{
    struct pci_dev *d = scan_function(bus);
    assert(added == bus->number);
    d->vendor = d->device = d->hdr_type = d->pcie_cap = d->pcie_mpss = 0;
    return d;
}

/* In the combined cases, replay the existing configuration and PM
 * helpers at their normal point in the scan. No device model or IRQs.
 */
static void pci_device_add(struct pci_dev *d, struct pci_bus *bus)
{
    assert(added == bus->number && d == scan_function(bus));
    if (configure) {
        pci_configure_device(d);
        init_power(d);
    }
    added++;
}

#include "pci-scan.h"

static void single_scan(bool rrs, bool writable, unsigned fail, bool native_ltr)
{
    reset(15);
    host.native_ltr = native_ltr;
    view.class_view = scanning = true;
    added = 0;
    refuse = fail;
    if (rrs) {
        root.config[0x8c/4] = PCI_EXP_RTCAP_RRS_SV << 16;
        root.writable[0x8c/4] = PCI_EXP_RTCTL_RRS_SVE;
    }
    if (writable)
        root.writable[1] = ep.writable[1] = PCI_COMMAND_INTX_DISABLE;
    unsigned n = 0;
    for (unsigned i = 0; i < 2; i++) {
        struct pci_bus bus = { .number = i };
        struct pci_dev *d = pci_scan_single_device(&bus, 0);
        assert(added == i + 1 && d == (i ? &ep : &root));
        assert(d->vendor == (i ? 0x14e4 : 0x144d) && d->device == (i ? 0x4444 : 0xa5a5));
        assert(d->hdr_type == (i ? PCI_HEADER_TYPE_NORMAL : PCI_HEADER_TYPE_BRIDGE));
        assert(d->class == (i ? 0x028000 : 0x060400) && d->revision == (i ? 3 : 1));
        assert(d->cfg_size == 4096 && d->pcie_cap == (i ? 0xac : 0x70));
        assert(!d->multifunction && d->pin == 1 && d->irq == (i ? 0 : 255));
        if (!i) {
            assert(d->config_rrs_sv == rrs);
            if (rrs)
                expect(n++, (struct transfer){d, 0x8c, 2, 0x10});
            assert((d->config[0x8c/4] & 0xffff) == (rrs && fail != 1 ? 0x10U : 0U));
        } else {
            assert(d->subsystem_vendor == 0x14e4 && d->subsystem_device == 0x4398);
        }
        assert(d->broken_intx_masking == (!writable || fail == n + 1));
        expect(n++, (struct transfer){d, PCI_COMMAND, 2, PCI_COMMAND_INTX_DISABLE});
        expect(n++, (struct transfer){d, PCI_COMMAND, 2, 0});
        assert(d->config[1] == (writable && fail == n ? 0x00100400U : 0x00100000U));
        for (unsigned j = i ? 10 : 0; j < (i ? ARRAY_SIZE(sizing) : 10); j++)
            expect(n++, sizing[j]);
        if (configure) {
            if (native_ltr)
                expect(n++, (struct transfer){d, i ? 0xd4 : 0x98, 2, 0x400});
            expect(n++, (struct transfer){d, i ? 0xbc : 0x3e, 2, i ? 0 : 2});
            expect(n++, (struct transfer){d, i ? 0x4c : 0x44, 2, i ? 0xc008 : 0x8008});
            assert(d->current_state == PCI_D0 && d->ltr_path == native_ltr);
        }
        assert(writes == n);
        assert(pci_scan_single_device(&bus, 0) == d && writes == n);
    }
    assert(errors == !!fail);
    assert(writes == 28U + rrs + (configure ? 4 + 2 * native_ltr : 0));
    scanning = view.class_view = false;
}

static void check_scans(void)
{
    for (unsigned rrs = 0; rrs <= 1; rrs++) {
        single_scan(rrs, false, 0, false);
        single_scan(rrs, true, 0, false);
        /* Refuse each INTx toggle and restore in turn. */
        for (unsigned i = 1; i <= 2; i++) {
            single_scan(rrs, true, rrs + i, false);
            single_scan(rrs, true, rrs + 12 + i, false);
        }
    }
    single_scan(true, true, 1, false);
    configure = true;
    for (unsigned rrs = 0; rrs <= 1; rrs++) {
        single_scan(rrs, true, 0, false);
        single_scan(rrs, true, 0, true);
    }
    configure = false;
    puts("PCI single-device setup passed 13 bus pairs and four combined scans with mock registration.");
}
