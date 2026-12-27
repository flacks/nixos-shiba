// SPDX-License-Identifier: GPL-2.0-only
/* Run the target slot scan and single-device setup code. Stub firmware node
 * handling, quirks, device allocation and registration. Only the two
 * measured functions exist. Keep all configuration changes in memory.
 */
#include "root-setup-model.h"
#define CONFIG_PCI_QUIRKS 1
#define CONFIG_PCIEASPM 1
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
    return !fn && added > bus->number ? scan_function(bus) : NULL;
}

/* Use the release kernel's single-function topology. Stop empty root
 * slots at the bus callback. Only function zero of a slot may get here.
 */
#define pci_has_flag(flag) false
#define pci_ari_enabled(bus) ((void)(bus), false)
#define next_ari_fn(bus, dev, fn) (abort(), -1)
#define hypervisor_isolated_pci_functions() false
#define pci_dev_is_added(dev) false
#define pr_warn(...) ((void)0)
#define pr_info(...) ((void)0)

static unsigned empty_slots, link_inits;
static unsigned id_reads, rrs_replies, fail_read, delay_ms;

static void pcie_aspm_init_link_state(struct pci_dev *port)
{
    assert(port == &root && added == 2);
    link_inits++;
}

static void msleep(unsigned int ms)
{
    assert(ms == delay_ms + 1 && ms <= 32768);
    delay_ms += ms;
}

static int pci_bus_read_config_dword(struct pci_bus *bus, int fn, int pos, u32 *id)
{
    assert(pos == PCI_VENDOR_ID && !(fn & 7));
    if (fn) {
        empty_slots++;
        assert(!bus->number && (unsigned)fn == 8 * empty_slots);
        *id = ~0U;
        return PCIBIOS_DEVICE_NOT_FOUND;
    }
    if (++id_reads == fail_read) return PCIBIOS_DEVICE_NOT_FOUND;
    if (id_reads <= rrs_replies) {
        *id = 0xffff0001;
        return 0;
    }
    return pci_read_config_dword(scan_function(bus), pos, id);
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
        assert(!registration && d->bus == &host && !host.self);
        unsigned before = writes;
        registration = d;
        registration_reads = 0;
        pci_imm_ready_init(d);
        registration = NULL;
        assert(registration_reads == 1 && !d->imm_ready && writes == before);

        init_power(d);

        before = writes;
        registration = d;
        host.self = bus->self;
        pci_configure_ari(d);
        host.self = NULL;
        registration = NULL;
        assert(registration_reads == (d == &root ? 1U : 2U));
        assert(!root.ari_enabled && writes == before);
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
    empty_slots = link_inits = 0;
    id_reads = rrs_replies = fail_read = delay_ms = 0;
    refuse = fail;
    /* The Pixel reported support with Root Control clear. */
    if (rrs) {
        root.config[0x8c/4] = PCI_EXP_RTCAP_RRS_SV << 16;
        root.writable[0x8c/4] = PCI_EXP_RTCTL_RRS_SVE;
    }
    if (writable)
        root.writable[1] = ep.writable[1] = PCI_COMMAND_INTX_DISABLE;
    struct pci_dev before = root, endpoint = ep;
    unsigned n = 0;
    for (unsigned i = 0; i < 2; i++) {
        struct pci_bus bus = { .number = i, .self = i ? &root : NULL };
        for (int slot = 0; slot < PCI_MAX_NR_DEVS; slot++)
            assert(pci_scan_slot(&bus, PCI_DEVFN(slot, 0)) == (slot == 0));
        assert(empty_slots == 31 && link_inits == i && id_reads == i + 1 && !delay_ms);
        struct pci_dev *d = pci_get_slot(&bus, 0);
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
        /* Check both complete conventional headers at each boundary.
         * The second scan must also preserve the root changes.
         */
        if (configure && rrs && !native_ltr) {
            assert(writes == (i ? 33U : 15U));
            if (!i) {
                assert(writes == ARRAY_SIZE(root_requests));
                for (unsigned j = 0; j < writes; j++) {
                    const struct root_request *r = &root_requests[j];
                    expect(j, (struct transfer){&root, r->offset, r->width, r->value});
                }
            }
            before.config[0x8c/4] |= PCI_EXP_RTCTL_RRS_SVE;
            before.config[0x3c/4] |= PCI_BRIDGE_CTL_SERR << 16;
            if (i) endpoint.config[0x4c/4] &= ~PCI_PM_CTRL_PME_ENABLE;
            assert(!memcmp(root.config, before.config, sizeof(root.config)));
            assert(!memcmp(ep.config, endpoint.config, sizeof(ep.config)));
        }
    }
    assert(errors == !!fail);
    assert(writes == 28U + rrs + (configure ? 4 + 2 * native_ltr : 0));
    scanning = view.class_view = false;
}

/* Test the target scan timeout without sleeping. No config writes or
 * device allocation are possible until a valid ID has been returned.
 */
static void check_rrs(void)
{
    struct pci_bus bus = { .number = 1, .self = &root };
    reset(15);
    added = 1;
    link_inits = id_reads = delay_ms = 0;
    rrs_replies = 17;
    fail_read = 0;
    assert(!pci_scan_slot(&bus, 0));
    assert(id_reads == 17 && delay_ms == 65535 && added == 1 && !writes && !link_inits);

    id_reads = delay_ms = 0;
    fail_read = 3;
    assert(!pci_scan_slot(&bus, 0));
    assert(id_reads == 3 && delay_ms == 3 && added == 1 && !writes && !link_inits);

    id_reads = delay_ms = fail_read = 0;
    rrs_replies = 3;
    u32 id = 0;
    assert(!pci_bus_read_dev_vendor_id(&bus, 0, &id, 0));
    assert(id_reads == 1 && delay_ms == 0);
    id_reads = 0;
    assert(pci_bus_read_dev_vendor_id(&bus, 0, &id, 60000));
    assert(id_reads == 4 && delay_ms == 7 && id == 0x444414e4 && !writes);
    rrs_replies = 0;
    puts("PCI vendor ID retry passed no-wait, recovery, read failure and timeout cases.");
}

/* Vary all five defined Root Control bits. The core may write the
 * existing value, but it must never request a change to PME or SERR.
 */
static void check_root_controls(void)
{
    for (unsigned supported = 0; supported <= 1; supported++) {
        for (unsigned ctl = 0; ctl < 32; ctl++) {
            for (unsigned deny = 0; deny <= supported; deny++) {
                reset(15);
                u32 original = (supported << 16) | ctl;
                root.config[0x8c/4] = original;
                root.writable[0x8c/4] = 0x1f;
                refuse = deny;
                pci_enable_rrs_sv(&root);
                assert(root.config_rrs_sv == supported);
                assert(writes == supported && errors == deny);
                if (supported)
                    expect(0, (struct transfer){&root, 0x8c, 2, ctl | 0x10});
                assert(root.config[0x8c/4] == (original | (supported && !deny ? 0x10 : 0)));
            }
        }
    }
    puts("PCI Root Control passed 96 visibility, PME and error forwarding cases.");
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
    puts("PCI slot setup passed 13 bus pairs and four combined scans with mock registration.");
    check_rrs();
    check_root_controls();
}
