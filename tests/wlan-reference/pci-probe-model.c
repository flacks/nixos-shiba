// SPDX-License-Identifier: GPL-2.0-only
/* Offline only. Test the PCI core's writes against the measured Shiba
 * headers. No host bridge, device nodes, MMIO, USB or firmware.
 */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <linux/pci_regs.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64, pci_bus_addr_t, resource_size_t;
enum pci_bar_type { pci_bar_unknown, pci_bar_mem32 };
enum { PCI_ROM_RESOURCE = PCI_STD_NUM_BARS, PCI_BRIDGE_RESOURCES };
struct resource {
    const char *name;
    u64 start, end;
    unsigned long flags;
};
struct pci_bus_region { u64 start, end; };
struct pci_host_bridge {
    bool native_ltr, no_ext_tags;
    struct pci_dev *self;
    unsigned bus_flags;
    void *sysdata, *bridge;
};

struct pci_dev {
    void *sysdata;
    struct { void *parent, *bus; } dev;
    unsigned devfn, error_state, revision, cfg_size, supported_speeds, irq, pin;
    unsigned pcie_flags_reg, devcap, link_active_reporting, config_rrs_sv;
    bool imm_ready, ari_enabled;
    bool multifunction, broken_intx_masking, transparent, is_hotplug_bridge, is_pciehp;
    u64 dma_mask, msi_addr_mask;
    u32 config[PCI_CFG_SPACE_SIZE / 4], writable[PCI_CFG_SPACE_SIZE / 4];
    struct resource resource[PCI_ROM_RESOURCE + 1];
    struct pci_host_bridge *bus;
    struct pci_dev *upstream;
    struct pci_bus *subordinate;
    bool aspm_l0s_support, aspm_l1_support, clear_retrain_link;
    u16 vendor, device, subsystem_vendor, subsystem_device;
    u32 class;
    int hdr_type, rom_base_reg;
    unsigned int pm_cap, pme_support;
    int current_state, d3hot_delay, d3cold_delay;
    bool wakeup_prepared, bridge_d3, d3cold_allowed, d1_support, d2_support, pme_poll;
    unsigned int pcie_cap, pcie_mpss, dev_flags, eetlp_prefix_max;
#ifdef MODEL_FW_BUSNR
    u8 fw_sec_busnr;
#endif
#ifdef MODEL_SAVED_DEVCTL
    struct pci_cap_saved_state *saved;
#endif
    bool io_window, io_window_1k, pref_window, pref_64_window;
    bool non_compliant_bars, mmio_always_on, is_virtfn, ltr_path, pcie_cap_lock;
};

static struct pci_host_bridge host;
static struct pci_dev root, ep;
static unsigned int writes, refuse, errors, samples;
static struct pci_dev *registration;
static unsigned registration_reads;
static bool sizing_active, refuse_root_ltr;
static bool model_pm, inject_pme, scanning;
static unsigned int pm_loads, pm_first;
struct transfer {
    const struct pci_dev *dev;
    unsigned int pos, width;
    u32 value;
};
static struct transfer trace[64];

#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
static u32 lane(const struct pci_dev *dev, unsigned int pos, unsigned int width)
{
    assert(dev == &root || dev == &ep);
    assert(width == 1 || width == 2 || width == 4);
    assert(pos < PCI_CFG_SPACE_SIZE && !(pos % width));
    return UINT32_MAX >> (32 - width * 8);
}

static u32 read_config(const struct pci_dev *dev, unsigned int pos, unsigned int width)
{
    u32 mask = lane(dev, pos, width);
    if (registration) {
        if (!registration_reads)
            assert(dev == registration && pos == PCI_STATUS && width == 2);
        else
            assert(registration == &ep && dev == &root && pos == 0x94 && width == 4);
        registration_reads++;
    }
    if (model_pm) {
        unsigned base = dev == &root ? 0x40 : 0x48;
        assert(width == 2 && pos == base + (pm_loads ? 4 : 2));
        pm_loads++;
    }
    /* In a sizing pair Linux must read back the same lane exactly once
     * between writing the probe mask and writing the original value.
     */
    if (sizing_active && writes % 2) {
        struct transfer t = trace[writes - 1];
        assert(dev == t.dev && pos == t.pos && width == t.width);
        assert(samples == writes / 2);
        samples++;
    }
    return (dev->config[pos / 4] >> ((pos % 4) * 8)) & mask;
}

static int write_config(struct pci_dev *dev, unsigned int pos, unsigned int width, u32 val)
{
    u32 bits = lane(dev, pos, width);
    unsigned int shift = (pos % 4) * 8;
    u32 mask = dev->writable[pos / 4] & (bits << shift);
    u32 *word = &dev->config[pos / 4];

    assert((val & ~bits) == 0 && writes < ARRAY_SIZE(trace));
    assert(!(dev->config[PCI_COMMAND / 4] & 7));
    if (pos == PCI_COMMAND)
        assert(scanning && width == 2 && (!val || val == PCI_COMMAND_INTX_DISABLE));
    assert(dev != &root || pos != PCI_PRIMARY_BUS);
    if (pos == (dev == &root ? PCI_ROM_ADDRESS1 : PCI_ROM_ADDRESS))
        assert(!(val & PCI_ROM_ADDRESS_ENABLE));
    if (pos == dev->pcie_cap + PCI_EXP_LNKCTL)
        assert(dev->pcie_cap_lock);

    if (sizing_active)
        assert(samples == (writes + 1) / 2);
    trace[writes++] = (struct transfer){dev, pos, width, val};
    if (model_pm) {
        assert(width == 2 && pos == (dev == &root ? 0x44U : 0x4cU));
#ifdef MODEL_FULL_POWER
        /* The extra state check precedes any transition to D0. */
        assert(pm_loads == 2 * (writes - pm_first));
#else
        assert(pm_loads == writes - pm_first + 1);
#endif
    }
    if (writes == refuse || (refuse_root_ltr && dev == &root && pos == 0x98)) {
        errors++;
        return 0x88; /* PCIBIOS_SET_FAILED */
    }
    if (model_pm) {
        /* Only model power state, PME enable and write-one-to-clear
         * status. Preserve NoSoftReset and the adjacent bytes.
         */
        mask = PCI_PM_CTRL_STATE_MASK | PCI_PM_CTRL_PME_ENABLE;
        *word &= ~(val & PCI_PM_CTRL_PME_STATUS);
    }
    *word = (*word & ~mask) | ((val << shift) & mask);
    return 0;
}

static int pci_read_config_byte(struct pci_dev *d, int pos, u8 *v)
{
    *v = read_config(d, pos, 1);
    return 0;
}

static int pci_read_config_word(struct pci_dev *d, int pos, u16 *v)
{
    *v = read_config(d, pos, 2);
    if (model_pm && inject_pme && pm_loads == 2) {
        /* Event arrives after the read and before the write. */
        assert(d == &ep && pos == 0x4c && *v == 0x4108);
        d->config[pos/4] |= PCI_PM_CTRL_PME_STATUS;
        inject_pme = false;
    }
    return 0;
}

/* Only PCI_CLASS_REVISION needs the private controller read path here.
 * The full bus wrappers and all subword accesses run in pci-read-model.h.
 */
typedef uint32_t __u32;
typedef unsigned long kernel_ulong_t;
#define PCIBIOS_SUCCESSFUL 0
#define PCIBIOS_DEVICE_NOT_FOUND 0x86
#define PCIBIOS_BAD_REGISTER_NUMBER 0x87
struct shiba_pci_probe { bool class_view; struct shiba_pci_walk *walk; };
/* Class reads must never enter the guarded capability lookup. */
#define shiba_pci_walk_read(...) (abort(), PCIBIOS_DEVICE_NOT_FOUND)
struct shiba_phy_io { struct shiba_pci_probe *pci; };
struct pci_bus {
    unsigned int number;
    struct shiba_phy_io *sysdata;
    struct pci_dev *self;
    struct { struct pci_dev *next; } devices;
};
static struct shiba_pci_probe view;
static int pci_generic_config_read(struct pci_bus *bus, unsigned int devfn, int pos,
                                   int size, u32 *value)
{
    assert(!devfn && pos == PCI_CLASS_REVISION && size == 4);
    *value = read_config(bus->number ? &ep : &root, pos, size);
    return PCIBIOS_SUCCESSFUL;
}
/* PCI_ANY_ID is ~0 in the kernel and the device ID fields are unsigned. */
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wsign-compare"
#include "pci-class.h"
#pragma GCC diagnostic pop

static int pci_read_config_dword(struct pci_dev *d, int pos, u32 *v)
{
    if (pos == PCI_CFG_SPACE_SIZE) {
        assert(scanning);
        *v = d == &root ? 0x14820001 : 0x13c10001;
        return 0;
    }
    if (pos == PCI_CLASS_REVISION) {
        struct shiba_phy_io regs = { .pci = &view };
        struct pci_bus bus = { .number = d == &ep, .sysdata = &regs };
        return shiba_pci_read(&bus, 0, pos, 4, v);
    }
    *v = read_config(d, pos, 4);
    return 0;
}

#define pci_write_config_word(d, p, v) write_config(d, p, 2, (u16)(v))
#define pci_write_config_dword(d, p, v) write_config(d, p, 4, (u32)(v))

#define PCI_VENDOR_ID_DEC 0x1011
/* Run the PM config accesses in memory. Supply the known
 * capability location, no platform PM and no polling work queue.
 */
#define __force
#define __bitwise
#define pci_find_capability(d, id) (assert((id) == PCI_CAP_ID_PM), (d)->config[0x34/4])
#define pci_pme_active __pci_pme_active
#define device_enable_async_suspend(d) ((void)0)
#define device_set_wakeup_capable(d, on) assert(on)
#define pm_runtime_forbid(d) ((void)0)
#define pm_runtime_set_active(d) ((void)0)
#define pci_no_d1d2(d) false
#define pci_bridge_d3_possible(d) false
#define platform_pci_get_power_state(d) PCI_UNKNOWN
#define platform_pci_set_power_state(d, state) assert((state) == PCI_D0)
#define pci_dev_is_disconnected(d) false
#define pci_dev_d3_sleep(d) ((void)0)
#define pci_dev_wait(d, msg, timeout) 0
#define udelay(delay) ((void)0)
#define PCI_PM_D3HOT_WAIT 10
#define PCI_PM_D3COLD_WAIT 100
#define IO_SPACE_LIMIT UINT32_MAX
#define FIELD_GET(m, v) (((v) & (m)) >> __builtin_ctz(m))
#define BUILD_BUG_ON(x) assert(!(x))
#define statically_true(x) (x)
#define pci_info(d, ...) ((void)(d))
#define pci_err(d, ...) ((void)(d))
#define pci_dbg(d, ...) ((void)(d))
#define pci_resource_name(d, i) "bar"
#define pci_name(d) "shiba"
#define resource_set_range(r, a, len) do { (r)->start = (a); (r)->end = (r)->start + (len) - 1; } while (0)
#define pcibios_bus_to_resource(b, r, a) do { (r)->start = (a)->start; (r)->end = (a)->end; } while (0)
#define pcibios_resource_to_bus(b, a, r) do { (a)->start = (r)->start; (a)->end = (r)->end; } while (0)

enum { PCIE_BUS_TUNE_OFF, PCIE_BUS_DEFAULT, PCIE_BUS_PEER2PEER };
static const int pcie_bus_config = PCIE_BUS_DEFAULT;
#define PCI_DEV_FLAGS_NO_RELAXED_ORDERING 1
#define pci_warn(d, ...) ((void)(d))
#define FIELD_PREP(m, v) (((v) << __builtin_ctz(m)) & (m))
#define is_power_of_2(n) (!((n) & ((n) - 1)))
#define pcibios_err_to_errno(rc) ((rc) ? -EIO : 0)
/* Leave extended capability discovery, buffer allocation and ACPI out of scope. */
#define pci_configure_aspm_l1ss(d) ((void)(d))
#define pci_acpi_program_hp_params(d) ((void)(d))
#define EXPORT_SYMBOL(name)
#define PCIBIOS_BAD_REGISTER_NUMBER 0x87
#define pci_find_host_bridge(b) (b)
#define pci_upstream_bridge(d) ((d)->upstream)
#define pci_is_pcie(d) ((d)->pcie_cap != 0)
#define pci_pcie_cap(d) ((d)->pcie_cap)
#define pcie_caps_reg(d) ((d)->config[(d)->pcie_cap / 4] >> 16)
#define pci_pcie_type(d) FIELD_GET(PCI_EXP_FLAGS_TYPE, pcie_caps_reg(d))
#define pcie_downstream_port(d) ((d) == &root)
#define spin_lock_irqsave(p, f) do { assert(!*(p)); *(p) = true; (f) = 1; } while (0)
#define spin_unlock_irqrestore(p, f) do { assert(*(p) && (f)); *(p) = false; } while (0)
#ifdef MODEL_FULL_POWER
#define pci_info_ratelimited pci_info
static struct pci_dev *pm_device;
static unsigned restored, aspm_changes;

/* These synthetic PM cases have no assigned resources. Check the core's
 * recovery requests without issuing any BAR or link writes ourselves.
 */
static void pci_update_resource(struct pci_dev *dev, int i)
{
    assert(model_pm && dev == pm_device && dev->current_state == 0); /* D0 */
    assert(i == (int)restored && i < PCI_BRIDGE_RESOURCES && !dev->resource[i].flags);
    restored++;
}

static void pcie_aspm_pm_state_change(struct pci_dev *parent, bool locked)
{
    assert(model_pm && pm_device == &ep && parent == &root && !locked);
    aspm_changes++;
}
#endif

#ifdef MODEL_SAVED_DEVCTL
/* PCIe save area for the seven 16-bit controls, starting with DEVCTL. */
struct pci_cap_saved_state { struct { u16 data[7]; } cap; };
static struct pci_cap_saved_state *pci_find_saved_cap(struct pci_dev *dev, char cap)
{
    assert(cap == PCI_CAP_ID_EXP);
    return dev->saved;
}
#endif
/* Keep fixture warnings strict. The imported kernel code elides logging
 * parameters and mixes unsigned BAR masks with ~0.
 */
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-parameter"
#pragma GCC diagnostic ignored "-Wunused-variable"
#pragma GCC diagnostic ignored "-Wsign-compare"
/* The measured root lacks ARI forwarding. Any attempt to look
 * for the endpoint ARI capability is outside this profile.
 */
static const bool pcie_ari_disabled;
#define pci_find_ext_capability(d, id) (abort(), 0)
#include "pci-probe.h"
#undef pci_find_ext_capability
#pragma GCC diagnostic pop

/* Vary each measured root response without changing the reset header. */
enum { ROOT_BAR = 1, ROOT_ROM = 2, ROOT_IO = 4, ROOT_PREF64 = 8 };

static void reset(unsigned int features)
{
    writes = refuse = errors = samples = 0;
    sizing_active = refuse_root_ltr = view.class_view = false;
    host = (struct pci_host_bridge){.native_ltr = true};
    root = (struct pci_dev){
        .bus = &host, .vendor = 0x144d, .device = 0xa5a5, .pcie_cap = 0x70,
        .config = {
            [0x00/4] = 0xa5a5144d, [0x04/4] = 0x00100000, [0x08/4] = 1,
            [0x0c/4] = 0x00010000, [0x10/4] = 4, [0x24/4] = 0x00010001,
            [0x34/4] = 0x40, [0x3c/4] = 0x000001ff,
            [0x40/4] = 0xc9c35001, [0x44/4] = 0x0008, [0x70/4] = 0x00420010,
            [0x74/4] = 0x00008021, [0x78/4] = 0x2110, [0x7c/4] = 0x00736813,
            [0x80/4] = 0x30110000, [0x94/4] = 0x00010c1f,
        },
        /* With all features set, reproduce the five observed sizing
         * responses. Only bits exercised by those probes are modeled.
         */
        .writable = {
            [0x10/4] = features & ROOT_BAR ? 0xfff00000 : 0,
            [0x14/4] = features & ROOT_BAR ? 0xffffffff : 0,
            [0x1c/4] = features & ROOT_IO ? 0xe0f0 : 0,
            [0x28/4] = features & ROOT_PREF64 ? 0xffffffff : 0,
            [0x38/4] = features & ROOT_ROM ? 0xffff0000 : 0,
            [0x3c/4] = 0x00020000, [0x78/4] = 0x1f0, [0x98/4] = 0x400,
        },
    };
    ep = (struct pci_dev){
        .bus = &host, .upstream = &root, .vendor = 0x14e4, .device = 0x4444, .pcie_cap = 0xac,
        .config = {
            [0x00/4] = 0x444414e4, [0x04/4] = 0x00100000, [0x08/4] = 0x02800003,
            [0x10/4] = 4, [0x18/4] = 4, [0x20/4] = 12, [0x2c/4] = 0x439814e4,
            [0x34/4] = 0x48, [0x3c/4] = 0x00000100,
            [0x48/4] = 0xfe035801, [0x4c/4] = 0x4108, [0xac/4] = 0x00020010,
            [0xb0/4] = 0x10008f82, [0xb4/4] = 0x2c10, [0xb8/4] = 0x0046f813,
            [0xd0/4] = 0x0009081f,
        },
        .writable = {
            [0x10/4] = 0xffff0000, [0x14/4] = 0xffffffff, [0x18/4] = 0xffc00000,
            [0x1c/4] = 0xffffffff, [0x20/4] = 0xfff00000, [0x24/4] = 0xffffffff,
            [0xb4/4] = 0x1f0, [0xbc/4] = 8, [0xd4/4] = 0x400,
        },
    };
    root.pcie_mpss = root.config[0x74/4] & 7;
    ep.pcie_mpss = ep.config[0xb0/4] & 7;
    root.hdr_type = read_config(&root, PCI_HEADER_TYPE, 1);
    ep.hdr_type = read_config(&ep, PCI_HEADER_TYPE, 1);
    assert(root.hdr_type == PCI_HEADER_TYPE_BRIDGE && ep.hdr_type == PCI_HEADER_TYPE_NORMAL);
}

/* Each probe must restore its own register before the next probe starts.
 * Check the requested writes even when the hardware would ignore them.
 */
static const struct transfer sizing[] = {
    {&root, 0x10, 4, 0xffffffff}, {&root, 0x10, 4, 4},
    {&root, 0x14, 4, 0xffffffff}, {&root, 0x14, 4, 0},
    {&root, 0x38, 4, 0xfffff800}, {&root, 0x38, 4, 0},
    {&root, 0x1c, 2, 0xe0f0},     {&root, 0x1c, 2, 0},
    {&root, 0x28, 4, 0xffffffff}, {&root, 0x28, 4, 0},
    {&ep,   0x10, 4, 0xffffffff}, {&ep,   0x10, 4, 4},
    {&ep,   0x14, 4, 0xffffffff}, {&ep,   0x14, 4, 0},
    {&ep,   0x18, 4, 0xffffffff}, {&ep,   0x18, 4, 4},
    {&ep,   0x1c, 4, 0xffffffff}, {&ep,   0x1c, 4, 0},
    {&ep,   0x20, 4, 0xffffffff}, {&ep,   0x20, 4, 12},
    {&ep,   0x24, 4, 0xffffffff}, {&ep,   0x24, 4, 0},
    {&ep,   0x30, 4, 0xfffff800}, {&ep,   0x30, 4, 0},
};

static void expect(unsigned int i, struct transfer t)
{
    assert(i < writes && trace[i].dev == t.dev && trace[i].pos == t.pos);
    assert(trace[i].width == t.width && trace[i].value == t.value);
}

static void check_resource(const struct pci_dev *d, unsigned int i, u64 size)
{
    const struct resource *res = &d->resource[i];
    if (!size) {
        assert(!res->flags);
        return;
    }
    assert((res->flags & IORESOURCE_MEM) && !(res->flags & IORESOURCE_ROM_ENABLE));
    assert(!!(res->flags & IORESOURCE_MEM_64) == (i != PCI_ROM_RESOURCE));
    assert(res->start == 0 && res->end == size - 1);
}

static bool probe(unsigned int features, unsigned int fail)
{
    reset(features);
    refuse = fail;
    struct pci_dev before = root, endpoint = ep;
    sizing_active = true;
    pci_read_bases(&root, 2, PCI_ROM_ADDRESS1);
    pci_read_bridge_windows(&root);
    assert(writes == 10);
    pci_read_bases(&ep, PCI_STD_NUM_BARS, PCI_ROM_ADDRESS);
    sizing_active = false;
    assert(samples == ARRAY_SIZE(sizing) / 2);
    assert(writes == ARRAY_SIZE(sizing) && errors == !!fail);
    for (unsigned int i = 0; i < writes; i++)
        expect(i, sizing[i]);

    bool changed = memcmp(before.config, root.config, sizeof(root.config)) ||
                   memcmp(endpoint.config, ep.config, sizeof(ep.config));
    if (!fail) {
        assert(root.pref_window && root.pref_64_window == !!(features & ROOT_PREF64));
        assert(root.io_window == !!(features & ROOT_IO));
        check_resource(&root, 0, features & ROOT_BAR ? 0x100000 : 0);
        check_resource(&root, PCI_ROM_RESOURCE, features & ROOT_ROM ? 0x10000 : 0);
        check_resource(&ep, 0, 0x10000);
        check_resource(&ep, 2, 0x400000);
        check_resource(&ep, 4, 0x100000);
        check_resource(&ep, PCI_ROM_RESOURCE, 0);
    } else if (fail % 2 == 0) {
        /* A refused restore leaves any writable mask bits in place.
         * The core does not propagate the failed write to its caller.
         */
        struct transfer t = sizing[fail - 2];
        struct pci_dev *saved = t.dev == &root ? &before : &endpoint;
        unsigned int i = t.pos / 4;
        saved->config[i] |= t.value & saved->writable[i];
    }
    assert(!memcmp(before.config, root.config, sizeof(root.config)));
    assert(!memcmp(endpoint.config, ep.config, sizeof(ep.config)));
    return changed;
}

/* Run the selected control helpers separately from probe/restore pairs. */
static void controls(bool native, bool supports_ltr, bool serr, bool rcb, bool enabled)
{
    reset(0);
    host.native_ltr = native;
    if (!supports_ltr)
        root.config[0x94/4] &= ~PCI_EXP_DEVCAP2_LTR;
    if (serr)
        root.config[0x3c/4] |= 2 << 16;
    if (rcb)
        root.config[0x80/4] |= 8;
    if (enabled)
        root.config[0x98/4] = ep.config[0xd4/4] = 0x400;

    struct pci_dev before = root, endpoint = ep;
    pci_configure_device(&root);
    pci_configure_device(&ep);

    unsigned int i = 0;
    if (native && supports_ltr && !enabled)
        expect(i++, (struct transfer){&root, 0x98, 2, 0x400});
    if (!serr)
        expect(i++, (struct transfer){&root, 0x3e, 2, 2});
    if (native && supports_ltr && !enabled)
        expect(i++, (struct transfer){&ep, 0xd4, 2, 0x400});
    expect(i++, (struct transfer){&ep, 0xbc, 2, rcb ? 8 : 0});
    assert(i == writes && !errors && !ep.pcie_cap_lock && !root.pcie_cap_lock);
    assert(root.ltr_path == (supports_ltr && (enabled || native)));
    assert(ep.ltr_path == root.ltr_path);
    if (native && supports_ltr)
        before.config[0x98/4] = endpoint.config[0xd4/4] = 0x400;
    before.config[0x3c/4] |= 2 << 16;
    endpoint.config[0xbc/4] = rcb ? 8 : 0;
    assert(!memcmp(before.config, root.config, sizeof(root.config)));
    assert(!memcmp(endpoint.config, ep.config, sizeof(ep.config)));
}

static bool matches_port(struct pci_dev *dev)
{
    struct pci_device_id id = pci_id_from_device(dev);
    for (unsigned int i = 0; i < ARRAY_SIZE(port_pci_ids) - 1; i++)
        if (pci_match_one_id(&port_pci_ids[i], &id))
            return true;
    return false;
}

static void check_class(void)
{
    root.hdr_type = read_config(&root, PCI_HEADER_TYPE, 1);
    ep.hdr_type = read_config(&ep, PCI_HEADER_TYPE, 1);
    root.class = pci_class(&root) >> 8;
    assert(!root.class && pci_is_bridge(&root) && !matches_port(&root));

    /* An early fixup changes the cached class only. */
    root.class = PCI_CLASS_BRIDGE_PCI_NORMAL;
    assert(matches_port(&root) && pci_class(&root) == 1);

    /* A controller read correction also reaches later config readers. */
    view.class_view = true;
    root.class = pci_class(&root) >> 8;
    ep.class = pci_class(&ep) >> 8;
    assert(pci_class(&root) == 0x06040001 && matches_port(&root));
    assert(pci_class(&ep) == 0x02800003 && !pci_is_bridge(&ep) && !matches_port(&ep));
    view.class_view = false;
    assert(pci_class(&root) == 1 && !writes);
}

static void init_power(struct pci_dev *dev)
{
#ifdef MODEL_FULL_POWER
    u16 initial = dev->config[dev == &root ? 0x44/4 : 0x4c/4];
    unsigned state = initial & PCI_PM_CTRL_STATE_MASK;
    pm_device = dev;
    restored = aspm_changes = 0;
    assert(!host.self);
    host.self = dev->upstream;
#endif
    dev->current_state = PCI_UNKNOWN;
    pm_first = writes;
    pm_loads = 0;
    model_pm = true;
    pci_pm_init(dev);
    model_pm = false;
#ifdef MODEL_FULL_POWER
    host.self = NULL;
    assert(pm_loads == (state ? 6U : 4U));
    assert(aspm_changes == (dev == &ep && state != PCI_D0));
    bool restore = state == PCI_D3hot && !(initial & PCI_PM_CTRL_NO_SOFT_RESET) &&
                   refuse != pm_first + 2;
    assert(restored == (restore ? PCI_BRIDGE_RESOURCES : 0));
#else
    assert(pm_loads == 4);
#endif
}

/* Check the SERR write in both host policies. With native LTR off it
 * should be the sole persistent change across sizing and configuration.
 * Including PM also clears PME enable on the measured endpoint.
 */
static void combined(unsigned int features, bool native_ltr, bool with_pm)
{
    reset(features);
    host.native_ltr = native_ltr;
    check_class();
    struct pci_dev before = root, endpoint = ep;
    pci_read_bases(&root, 2, PCI_ROM_ADDRESS1);
    pci_read_bridge_windows(&root);
    pci_configure_device(&root);
    if (with_pm)
        init_power(&root);
    pci_read_bases(&ep, PCI_STD_NUM_BARS, PCI_ROM_ADDRESS);
    pci_configure_device(&ep);
    if (with_pm)
        init_power(&ep);
    assert(!errors && writes == (native_ltr ? 28U : 26U) + (with_pm ? 2 : 0));
    unsigned int n = 0;
    for (unsigned int i = 0; i < 10; i++)
        expect(n++, sizing[i]);
    if (native_ltr)
        expect(n++, (struct transfer){&root, 0x98, 2, 0x400});
    expect(n++, (struct transfer){&root, 0x3e, 2, 2});
    if (with_pm)
        expect(n++, (struct transfer){&root, 0x44, 2, 0x8008});
    for (unsigned int i = 10; i < ARRAY_SIZE(sizing); i++)
        expect(n++, sizing[i]);
    if (native_ltr)
        expect(n++, (struct transfer){&ep, 0xd4, 2, 0x400});
    expect(n++, (struct transfer){&ep, 0xbc, 2, 0});
    if (with_pm) {
        expect(n++, (struct transfer){&ep, 0x4c, 2, 0xc008});
        assert(root.current_state == PCI_D0 && ep.current_state == PCI_D0);
    }
    assert(n == writes && root.ltr_path == native_ltr && ep.ltr_path == native_ltr);
    if (native_ltr)
        before.config[0x98/4] = endpoint.config[0xd4/4] = 0x400;
    before.config[0x3c/4] |= 2 << 16;
    if (with_pm)
        endpoint.config[0x4c/4] = 0x4008;
    assert(!memcmp(before.config, root.config, sizeof(root.config)));
    assert(!memcmp(endpoint.config, ep.config, sizeof(ep.config)));
}

static void changed_policy(void)
{
    reset(0);
    host.no_ext_tags = true;
    root.dev_flags = PCI_DEV_FLAGS_NO_RELAXED_ORDERING;
    root.config[0x78/4] |= 0x20; /* 256 bytes, within both advertised limits */
    pci_configure_device(&root);
    pci_configure_device(&ep);
    assert(writes == 8);
    expect(0, (struct transfer){&root, 0x78, 2, 0x2030});
    expect(1, (struct transfer){&root, 0x78, 2, 0x2020});
    expect(2, (struct transfer){&root, 0x98, 2, 0x400});
    expect(3, (struct transfer){&root, 0x3e, 2, 2});
    expect(4, (struct transfer){&ep, 0xb4, 2, 0x2c30});
    expect(5, (struct transfer){&ep, 0xb4, 2, 0x2c20});
    expect(6, (struct transfer){&ep, 0xd4, 2, 0x400});
    expect(7, (struct transfer){&ep, 0xbc, 2, 0});
}

#ifdef MODEL_SAVED_DEVCTL
static void saved_payload(void)
{
    for (unsigned present = 0; present < 2; present++) {
        for (unsigned fail = 0; fail < 2; fail++) {
            reset(0);
            struct pci_cap_saved_state saved = {{{0xa5ff, 1, 2, 3, 4, 5, 6}}};
            struct pci_cap_saved_state expected = saved;
            ep.saved = present ? &saved : NULL;
            refuse = fail;
            assert(pcie_set_mps(&ep, 256) == (fail ? -EIO : 0));
            assert(writes == 1 && errors == fail);
            expect(0, (struct transfer){&ep, 0xb4, 2, 0x2c30});
            assert(ep.config[0xb4/4] == (fail ? 0x2c10U : 0x2c30U));
            if (present && !fail)
                expected.cap.data[0] = 0xa53f;
            assert(!memcmp(&saved, &expected, sizeof(saved)));
        }
    }
    puts("PCIe saved payload passed present and absent buffers with accepted and refused writes.");
}
#endif

/* pci_pm_init() follows pci_configure_device(). Both measured PM
 * capabilities advertise PME. Check the write issued by the actual
 * helper for every input word. This part checks requests only.
 */
static void pme_disable(struct pci_dev *dev, unsigned int pm, u32 capability)
{
    assert((capability & 0xff) == PCI_CAP_ID_PM);
    dev->config[pm/4] = capability;
    dev->pm_cap = pm;
    u16 pmc = read_config(dev, pm + PCI_PM_PMC, 2);
    assert((pmc & PCI_PM_CAP_VER_MASK) == 3);
    dev->pme_support = FIELD_GET(PCI_PM_CAP_PME_MASK, pmc);
    assert(dev->pme_support == (dev == &root ? 0x19U : 0x1fU));
    unsigned int pos = dev == &root ? 0x44 : 0x4c;
    assert(pos == pm + PCI_PM_CTRL);

    for (u32 value = 0; value <= UINT16_MAX; value++) {
        dev->config[pos/4] = 0x55aa0000 | value;
        writes = 0;
        __pci_pme_active(dev, false);
        assert(writes == 1 && !errors);
        expect(0, (struct transfer){dev, pos, 2, (value & 0xfeff) | 0x8000});
    }
    dev->pme_support = 0;
    writes = 0;
    __pci_pme_active(dev, false);
    assert(!writes);
}

/* Run the actual PM init, power-up and final state check. Distinguish
 * a rejected PME disable from a rejected transition back to D0.
 */
static void pm_init_case(bool endpoint, u16 initial, unsigned int reject)
{
    reset(0);
    struct pci_dev *dev = endpoint ? &ep : &root;
    unsigned pos = endpoint ? 0x4c : 0x44;
    unsigned state = initial & 3;
    u32 adjacent = 0x55aa0000;

    dev->config[pos/4] = adjacent | initial;
    refuse = reject;
    init_power(dev);

    assert(writes == (state ? 2U : 1U));
    assert(errors == !!reject && dev->pm_cap == pos - 4 && dev->pme_poll);
    expect(0, (struct transfer){dev, pos, 2, (initial & 0xfeff) | 0x8000});
    if (state) expect(1, (struct transfer){dev, pos, 2, 0});

    u16 expected = reject == 1 ? initial : initial & ~0x8100;
    if (state && reject != 2) expected &= ~0x103;
    assert(dev->config[pos/4] == (adjacent | expected));
    assert(dev->current_state == (expected & 3));
}

static void pm_init_cases(void)
{
    unsigned count = 0;
    /* D0 through D3hot, NoSoftReset, PME enable, pending status. */
    for (unsigned side = 0; side < 2; side++) {
        for (unsigned flags = 0; flags < 32; flags++) {
            u16 initial = (flags & 3) | ((flags & 4) << 1) |
                          ((flags & 8) << 5) | ((flags & 16) << 11);
            for (unsigned reject = 0; reject <= ((flags & 3) ? 2U : 1U); reject++) {
                pm_init_case(side, initial, reject);
                count++;
            }
        }
    }
    assert(count == 176);
    printf("PCI PM initialization passed %u success and refusal cases.\n", count);
}

/* The endpoint came up in D0 with PME enabled. Even an immediate
 * readback can miss a status change in this interval.
 */
static void endpoint_event(void)
{
    for (unsigned int fail = 0; fail < 2; fail++) {
        reset(0);
        assert(ep.config[0x4c/4] == 0x4108);
        refuse = fail;
        inject_pme = true;
        init_power(&ep);
        assert(!inject_pme && writes == 1 && errors == fail);
        expect(0, (struct transfer){&ep, 0x4c, 2, 0xc008});
        assert(ep.current_state == PCI_D0);
        assert(ep.config[0x4c/4] == (fail ? 0xc108U : 0x4008U));
    }
}

static void refused_ltr(void)
{
    reset(0);
    refuse_root_ltr = true;
    pci_configure_device(&root);
    pci_configure_device(&ep);
    assert(errors == 2 && writes == 5);
    expect(0, (struct transfer){&root, 0x98, 2, 0x400});
    expect(1, (struct transfer){&root, 0x3e, 2, 2});
    expect(2, (struct transfer){&root, 0x98, 2, 0x400});
    expect(3, (struct transfer){&ep, 0xd4, 2, 0x400});
    expect(4, (struct transfer){&ep, 0xbc, 2, 0});
    assert(root.ltr_path && ep.ltr_path);
    assert(!root.config[0x98/4] && ep.config[0xd4/4] == 0x400);
}

#include "pci-scan-model.h"
#include "pci-clock-model.h"

int main(void)
{
    check_scans();
    check_common_clock();
    unsigned int changed = 0;
    for (unsigned int features = 0; features < 16; features++) {
        combined(features, true, false);
        combined(features, false, false);
        combined(features, true, true);
        combined(features, false, true);
        for (unsigned int fail = 0; fail <= ARRAY_SIZE(sizing); fail++)
            changed += probe(features, fail);
    }
    /* Six endpoint restores across 16 cases, five root restores across
     * eight cases each. The unimplemented endpoint ROM ignores writes.
     */
    assert(changed == 6 * 16 + 5 * 8);

    for (unsigned int flags = 0; flags < 32; flags++)
        controls(flags & 1, flags & 2, flags & 4, flags & 8, flags & 16);
    changed_policy();
#ifdef MODEL_FW_BUSNR
    reset(0);
    root.config[PCI_PRIMARY_BUS/4] = 0x00e72a01;
    pci_read_bridge_windows(&root);
    assert(root.fw_sec_busnr == 0x2a && root.config[PCI_PRIMARY_BUS/4] == 0x00e72a01);
#endif
#ifdef MODEL_SAVED_DEVCTL
    saved_payload();
#endif
    pm_init_cases();
    endpoint_event();
    puts("PCI endpoint late PME passed for accepted and refused writes.");
    refused_ltr();
    reset(0);
    pme_disable(&root, 0x40, 0xc9c35001);
    pme_disable(&ep, 0x48, 0xfe035801);
    puts("PCI PME disable passed 131072 synthetic control words and two unsupported cases.");
    puts("PCI probes passed 16 root masks, 32 configuration traces, 32 with PM, "
         "384 write refusals (136 residual changes) and 34 control cases.");
    return 0;
}
