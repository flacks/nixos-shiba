// SPDX-License-Identifier: GPL-2.0-only
/* The PCI wrappers and generic config reader come from drivers/pci/access.c. */
typedef uint8_t u8;
typedef uint16_t u16;
#define PCIBIOS_DEVICE_NOT_FOUND 0x86
#define PCIBIOS_BAD_REGISTER_NUMBER 0x87
#define PCIBIOS_SET_FAILED 0x88
#define PCIBIOS_SUCCESSFUL 0
#define PCI_SET_ERROR_RESPONSE(p) (*(p) = (__typeof__(*(p)))~0U)
#define noinline
struct pci_bus;
struct pci_ops {
    void *(*map_bus)(struct pci_bus *, unsigned, int);
    int (*read)(struct pci_bus *, unsigned, int, int, u32 *);
    int (*write)(struct pci_bus *, unsigned, int, int, u32);
};
struct pci_bus {
    u8 number;
    unsigned bus_flags;
    void *sysdata;
    struct pci_ops *ops;
};

static bool pci_locked;
static void *pci_allocation;
#define pci_lock_config(f) do { assert(!pci_locked); (f) = 1; pci_locked = true; } while (0)
#define pci_unlock_config(f) do { assert(pci_locked && (f)); pci_locked = false; } while (0)
#define kzalloc_obj(obj) pci_allocate(sizeof(obj))
static void *pci_allocate(size_t size)
{
    assert(!pci_allocation && !pci_locked);
#ifdef HOST_PCI_READ
    assert(mapped == 8 && claims == 7 && !sets && !requests);
    if (id_case == ID_RESOURCE && position == 6) return NULL;
    pci_allocation = calloc(1, size);
    assert(pci_allocation);
    return pci_allocation;
#else
    (void)size;
    abort();
#endif
}
static void kfree(void *p)
{
    assert(p == pci_allocation && !pci_locked);
    free(p);
    pci_allocation = NULL;
}

#ifdef HOST_PME
static void pme_write(u16 value, void *addr)
{
    assert(!pci_locked && pci_allocation && mapped == 8 && claims == 7);
    assert(reset_high && start_count && !stop_count && id_writes == 6 && !id_undos);
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    assert(addr == (unsigned char *)cfg_word + 0x4c);
    assert(pme_writes < 2 && pm_reads == 20 + pme_writes * 10);
    assert(root_reads == ROOT_READS && pci_endpoint_reads == 59);
    unsigned n = pci_endpoint_reads + root_reads + pm_reads + pme_writes;
    assert(id_reads == 150 + 32 * n && id_guards == 10 + 2 * n);
    assert(value == (pme_writes ? 0x4108 : 0x4008));
    assert((pm_state[1] & 0x7fff) == (value ^ 0x0100));
    /* A new event can arrive at either end just before either write. */
    if (id_case == PME_EVENT && (position - 1) / 2 == pme_writes)
        pm_state[(position - 1) % 2] |= 0x8000;
    pme_writes++;
    if (id_case == PME_DROP && position == pme_writes) return;
    pm_state[1] = (pm_state[1] & 0x8000) | value;
}
#endif

#if defined(HOST_PCI_READ) && !defined(HOST_PME)
/* One ID per bus followed by independent PM, MSI, PCIe and MSI-X
 * walks. The final two searches on the endpoint both need all entries.
 */
static u32 core_sample(struct pci_bus *bus, void *addr, unsigned width)
{
    static const unsigned ends[] = {
#ifdef HOST_ROOT_MSIX
        1, 5, 11, 17, 22,
#else
        1, 5, 10, 16, 22,
#endif
        23, 27, 32, 39, 46,
    };
    static const unsigned rc[] = {0, 14, 6, 0x34, 0x40, 0x50, 0x70};
    static const unsigned ep[] = {0, 14, 6, 0x34, 0x48, 0x58, 0x68, 0xac};
    static const u32 root[] = {
        0xa5a5144d, 1, 0x10, 0x40, 0x5001,
#ifdef HOST_ROOT_MSIX
        0x7011,
#else
        0x7005,
#endif
        0x10,
    };
    static const u32 chip[] = {0x444414e4, 0, 0x10, 0x48, 0x5801, 0x6805, 0xac09, 0x10};
    unsigned n = ++core_reads, j = core_checks;
    assert(j < CORE_CHECKS && n <= ends[j]);
    unsigned i = j % 5 ? n - ends[j - 1] : 0;
    bool endpoint = j >= 5;
    assert(i < (endpoint ? ARRAY_SIZE(ep) : ARRAY_SIZE(rc)));
    unsigned char *base = endpoint ? (unsigned char *)cfg_word : (unsigned char *)bridge_page;
    assert(bus->number == endpoint && addr == base + (endpoint ? ep[i] : rc[i]));
    assert(width == (!i ? 4U : (i == 1 || i == 3) ? 1U : 2U));
    unsigned prior = pci_endpoint_reads + root_reads + pm_reads + irq_reads + j;
    assert(id_reads == 150 + 32 * prior + n && id_guards == 10 + 2 * prior);
    u32 value = endpoint ? chip[i] : root[i];
    bool fault = (id_case == CORE_ERROR || id_case == CORE_FIELD) && n == position;
    bool pointer = id_case == CORE_POINTER && i == 3 && position == j - endpoint;
    if (fault || pointer || n == ends[j]) core_checks++;
    if (pointer) return 0xfc;
    if (fault) return id_case == CORE_ERROR ? ~0U : value ^ 1;
    return value;
}

/* Initial DBI read is in id_read(). Each size query must do 100, 00, 100.
 * Reject even a transient alias. A fourth read must not reach MMIO.
 */
static u32 size_sample(struct pci_bus *bus, void *addr, unsigned width)
{
    unsigned n = size_reads++;
    bool ep = n > 3;
    bool vendor = n == 2 || n == 5;
    unsigned char *base = ep ? (unsigned char *)cfg_word : (unsigned char *)bridge_page;
    unsigned prior = pci_endpoint_reads + root_reads + pm_reads + irq_reads + core_checks + size_checks;
    assert(n >= 1 && n <= 6 && bus->number == ep);
    assert(width == 4 && addr == base + (vendor ? 0 : 0x100));
    assert(id_reads == 150 + 32 * prior + core_reads + size_reads);
    assert(id_guards == 10 + 2 * prior);
    u32 id = ep ? 0x444414e4 : 0xa5a5144d;
    u32 value = vendor ? id : ep ? 0x13c10001 : DBI_HEADER;
    bool fault = (id_case == SIZE_FAILURE || id_case == SIZE_CHANGE) && n == position;
    if (fault || n == 3 || n == 6) size_checks++;
    if (fault) return id_case == SIZE_FAILURE ? ~0U : vendor ? value ^ 1 : id;
    return value;
}

#ifdef HOST_PCI_EXT
#ifdef HOST_PCI_VC
/* The next header starts at 1b0. Even a read of 1ac is forbidden since
 * the remainder of that resource would extend into the next capability.
 */
static u32 vc_sample(struct pci_bus *bus, void *addr, unsigned width)
{
#ifdef HOST_VC_SINGLE
    static const unsigned offsets[] = {0x164, 0x170};
    static const u32 caps[] = {0, 1};
#else
    static const unsigned offsets[] = {0x164, 0x168, 0x170, 0x17c, 0x188, 0x194, 0x1a0};
    static const u32 caps[] = {0x44, 0xff000002, 1, 2, 3, 4, 0xff000005};
#endif
    unsigned n = vc_reads++, slot = n / 2;
    unsigned prior = pci_endpoint_reads + root_reads + pm_reads + irq_reads +
                     core_checks + size_checks + retry_reads + ext_bus_checks + n;
    assert(ext_bus_checks == 6 && n < VC_READS && bus->number == 1 && width == 4);
    assert(addr == (unsigned char *)cfg_word + offsets[slot]);
    assert(id_reads == 150 + 32 * prior + core_reads + size_reads + ext_bus_reads + n + 1);
    assert(id_guards == 10 + 2 * prior);
    if (id_case == VC_EMPTY && n + 1 == position) return ~0U;
    if (id_case == VC_DRIFT && n + 1 == 2 * position) return caps[slot] ^ 0x100;
    if (id_case == VC_BAD_COUNT) {
        assert(!slot);
        return position == 1 ? 5 : 0x21;
    }
    return caps[slot];
}
#endif

/* L1SS, REBAR and DLF on each bus, including the two negative lookups.
 * Walk each complete measured path until a match or the end of the list.
 */
static u32 ext_bus_sample(struct pci_bus *bus, void *addr, unsigned width)
{
    static const unsigned starts[] = {0, 3, 7, 11, 18, 24, 32};
    static const unsigned root_pos[] = {0x100, 0x148, 0x160, 0x170};
    static const u32 root_words[] = {0x14820001, 0x16010019, 0x1701001e, 0x00010025};
    static const unsigned ep_pos[] = {0x100, 0x13c, 0x150, 0x160, 0x1b0, 0x220, 0x240, 0x300};
    static const u32 ep_words[] = {0x13c10001, 0x15010003, 0x16010004, 0x1b010002,
                                   0x22010018, 0x24010015, 0x3001001e, 0x00010019};
    unsigned n = ext_bus_reads++, j = ext_bus_checks;
    unsigned prior = pci_endpoint_reads + root_reads + pm_reads + irq_reads +
                     core_checks + size_checks + retry_reads + j;
    assert(j < EXT_WALKS && n >= starts[j] && n < starts[j+1]);
    unsigned i = n - starts[j];
    bool ep = j >= 3;
    assert(bus->number == ep && width == 4);
    assert(addr == (void *)(ep ? cfg_word + ep_pos[i] / 4 : bridge_page + root_pos[i] / 4));
    assert(id_reads == 150 + 32 * prior + core_reads + size_reads + n + 1);
    assert(id_guards == 10 + 2 * prior);
    bool fault = (id_case == EXT_BUS_EMPTY || id_case == EXT_BUS_ID ||
                  id_case == EXT_BUS_NEXT) && position == n + 1;
    if (fault || n + 1 == starts[j+1]) ext_bus_checks++;
    u32 word = ep ? ep_words[i] : root_words[i];
    if (!fault) return word;
    if (id_case == EXT_BUS_EMPTY) return ~0U;
    /* Force a malformed next link or change only the ID. */
    return word ^ (id_case == EXT_BUS_NEXT ? 0x00100000U : 1);
}
#endif

/* The paired words must stay separate. Include both Command words
 * before and after each pair and no reads of Root Status or Status.
 */
static u32 retry_sample(struct pci_bus *bus, void *addr, unsigned width)
{
    static const unsigned offsets[] = {4, 4, 0x8e, 0x8c, 4, 4};
    unsigned n = retry_reads++, i = n % ARRAY_SIZE(offsets);
    bool ep = i == 1 || i == 4;
    unsigned char *base = ep ? (unsigned char *)cfg_word : (unsigned char *)bridge_page;
    unsigned prior = pci_endpoint_reads + root_reads + pm_reads + irq_reads + core_checks + size_checks + n;
    assert(n < RETRY_READS && bus->number == ep);
    assert(width == 2 && addr == base + offsets[i]);
    assert(id_reads == 150 + 32 * prior + core_reads + size_reads);
    assert(id_guards == 10 + 2 * prior);
    if (id_case == RETRY_EMPTY && n + 1 == position) return ~0U;
    if (id_case == RETRY_COMMAND && n + 1 == retry_cmd[(position - 1) / 16])
        return 1U << ((position - 1) % 16);
    u32 value = 0;
#ifdef HOST_ROOT_MSIX
    if (i == 2) value = 0x0001;
    if (i == 3) value = 0x0019;
#endif
    if (id_case == RETRY_DRIFT && n == 8 + (position - 1) / 16)
        value ^= 1U << ((position - 1) % 16);
    return value;
}

static u32 irq_sample(struct pci_bus *bus, void *addr, unsigned width)
{
    /* Exercise two synthetic variants of the measured MSI entry. */
#ifdef HOST_ROOT_MSIX
    const u32 cap = 0x80037011;
#else
    const u32 cap = 0x018a7005;
#endif
    const struct {
        unsigned offset, width;
        u32 value;
    } fields[] = {
        {4, 4, 0x00100000}, {6, 2, 0x10}, {0x34, 1, 0x40}, {0x40, 2, 0x5001},
        {0x50, 4, cap}, {0x50, 2, cap & 0xffff}, {0x52, 2, cap >> 16},
        {0x70, 2, 0x10}, {4, 4, 0x00100000},
        {4, 4, 0x00100000}, {6, 2, 0x10}, {0x34, 1, 0x48}, {0x48, 2, 0x5801},
        {0x58, 4, 0x008a6805}, {0x58, 2, 0x6805}, {0x5a, 2, 0x008a},
        {0x68, 2, 0xac09}, {0xac, 2, 0x10}, {4, 4, 0x00100000},
    };
    unsigned n = irq_reads++, i = n % ARRAY_SIZE(fields);
    unsigned total = pci_endpoint_reads + root_reads + pm_reads + n;
    unsigned char *base = i < 9 ? (unsigned char *)bridge_page : (unsigned char *)cfg_word;
    assert(n < IRQ_READS && bus->number == (i >= 9));
    assert(addr == base + fields[i].offset && width == fields[i].width);
    assert(id_reads == 150 + 32 * total && id_guards == 10 + 2 * total);
    u32 value = fields[i].value;
    if (id_case == IRQ_EMPTY && n + 1 == position) return ~0U;
    if (id_case == IRQ_FIELD && n + 1 == position) return value ^ 1;
    if (id_case == IRQ_FLAGS && (i == 6 || i == 15) &&
        (position - 1) / 16 == 2 * (n / 19) + (i == 15))
        return value ^ (1U << ((position - 1) % 16));
    if (id_case == IRQ_DRIFT && n == 23) return value ^ (1U << (position + 15));
    if (id_case == IRQ_BAD_ROOT && n == 4) return irq_bad_root[position - 1];
    return value;
}
#endif

static u32 pci_sample(struct pci_bus *bus, void *addr, unsigned width)
{
    assert(pci_locked && pci_allocation);
#ifdef HOST_PCI_READ
    static const unsigned offsets[] = {4, 0, 8, 0xe, 0x34, 0x70, 0x74, 0x78, 0x7c, 0x80, 0x94, 0x98};
    static const unsigned sizes[] = {4, 4, 4, 1, 1, 4, 4, 2, 4, 2, 4, 2};
    static const u32 values[] = {
        0x00100000, 0xa5a5144d, 1, 1, 0x40, 0x00420010,
        0x04108001, 0x2040, 0x00736813, 0, 0x800, 0x400,
    };
    assert(mapped == 8 && claims == 7 && reset_high && start_count && !stop_count);
    assert(id_writes == 6 && !id_undos);
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
#ifndef HOST_PME
#ifdef HOST_PCI_EXT
#ifdef HOST_PCI_VC
    if (ext_bus_reads == EXT_HEADERS) return vc_sample(bus, addr, width);
#endif
    if (retry_reads == RETRY_READS) return ext_bus_sample(bus, addr, width);
#endif
    if (size_reads == SIZE_READS) return retry_sample(bus, addr, width);
    if (core_reads == CORE_READS) return size_sample(bus, addr, width);
    if (irq_reads == IRQ_READS) return core_sample(bus, addr, width);
    if (pm_reads == PM_READS) return irq_sample(bus, addr, width);
#endif
    if (root_reads == ROOT_READS) {
        /* A pending event on the synthetic endpoint is valid evidence.
         * Each pass visits the root first, then the endpoint.
         */
        static const unsigned offset[2][5] = {{4, 0x40, 0x42, 0x44, 4},
                                              {4, 0x48, 0x4a, 0x4c, 4}};
        static const unsigned size[] = {4, 4, 2, 2, 4};
        static const u32 sample[2][5] = {
            {0x00100000, 0xc9c35001, 0xc9c3, 0x0008, 0x00100000},
            {0x00100000, 0xfe035801, 0xfe03, 0x8103, 0x00100000},
        };
        unsigned n = pm_reads++, b = n / 5 % 2, slot = n % 5;
        unsigned total = pci_endpoint_reads + root_reads + n;
#ifdef HOST_PME
        assert(pme_writes == (n >= 30 ? 2U : n >= 20));
        total += pme_writes;
#endif
        unsigned char *base = b ? (unsigned char *)cfg_word : (unsigned char *)bridge_page;
        assert(n < PM_READS && bus->number == b && pci_endpoint_reads == 59);
        assert(width == size[slot] && addr == base + offset[b][slot]);
        assert(id_reads == 150 + 32 * total && id_guards == 10 + 2 * total);
        u32 value = sample[b][slot];
#ifdef HOST_PME
        if (slot == 3) {
            value = pm_state[b];
            if (id_case == PME_PROFILE && b == (position - 1) / 16)
                value ^= 1U << ((position - 1) % 16);
            if (id_case == PME_POST && n == 23 + 5 * ((position - 1) / 15))
                value ^= 1U << ((position - 1) % 15);
        }
#endif
        if (id_case == PM_READ_ERROR && position == n + 1) return ~0U;
        if (id_case == PM_FIELD && pm_guard[(position - 1) / 16] == n + 1)
            return value ^ (1U << ((position - 1) % 16));
        if (id_case == PM_DRIFT && n == (position <= 16 ? 13U : 18U))
            return value ^ (1U << ((position - 1) % 16));
        return value;
    }
    if (bus->number == 1) {
        assert(!root_reads && pci_endpoint_reads++ == id_transactions + ctl_reads);
        if (width == 4) return read_bit10(addr);
        return ctl_read(addr, width);
    }
    unsigned n = root_reads++, slot = n % 12;
    assert(!bus->number && pci_endpoint_reads == 59 && n < ROOT_READS);
    assert(id_reads == 150 + 32 * (59 + n) && id_guards == 10 + 2 * (59 + n));
    if (n >= 25) {
        /* Two passes over all seven class lanes and Bridge Control,
         * followed by uncorrected revision/class and command/status.
         */
        static const unsigned offset[] = {8, 8, 10, 8, 9, 10, 11, 0x3e, 8, 4};
        static const unsigned size[] = {4, 2, 2, 1, 1, 1, 1, 2, 4, 4};
        unsigned i = n < 41 ? (n - 25) % 8 : n - 33;
        u32 raw = offset[i] == 4 ? 0x00100000 : offset[i] == 8;
        assert(addr == (unsigned char *)bridge_page + offset[i] && width == size[i]);
        if (id_case == ROOT_ERROR && position == n + 1) return ~0U;
        if (id_case == ROOT_VIEW && position == n - 24) {
            /* Return a plausible nonzero class, including matching the
             * requested correction, to catch masking of raw mismatches.
             */
            static const u32 delta[] = {0x06040000, 0x100, 0x604, 1, 1, 4, 6, 2, 0x06040000, 4};
            return raw ^ delta[i];
        }
        return raw;
    }
    assert(addr == (unsigned char *)bridge_page + offsets[slot] && width == sizes[slot]);
    if (id_case == ROOT_ERROR && position == n + 1) return ~0U;
    if (id_case == ROOT_DRIFT && n == 11 + position) return values[slot] ^ 1;
    if (id_case == ROOT_COMMAND && n == 12 * ((position - 1) / 3))
        return values[slot] | (1U << ((position - 1) % 3));
    if (id_case == ROOT_BAD && n == root_bad_slot[position - 1])
        return position == 1 ? 0 : position == 2 ? 0x1234ffff :
               position == 8 ? 0xa5a4144d : values[slot] ^ 1;
    return values[slot];
#else
    (void)bus; (void)addr; (void)width;
    abort();
#endif
}
#include "pci-access.h"

/* Fields used by the function-presence and PCIe sizing queries. */
struct pci_dev {
    struct pci_bus *bus;
    unsigned devfn, error_state, pcie_cap, class, cfg_size;
};
#define pci_channel_io_normal 1
#define pci_physfn(dev) (dev)
#define pci_dev_is_disconnected(dev) ((dev)->error_state != pci_channel_io_normal)
#define PCI_POSSIBLE_ERROR(val) ((val) == ~0U)
#define CONFIG_PCI_QUIRKS 1
#define PCI_BUS_FLAGS_NO_EXTCFG 8
#define pci_is_pcie(dev) ((dev)->pcie_cap != 0)
#define pci_find_capability(dev, id) (abort(), 0)
#define ALIGN_DOWN(a, b) ((a) & ~((b) - 1))
#define FIELD_GET(m, v) (((v) & (m)) >> __builtin_ctz(m))
/* Reject any attempt to wait for a retry. */
#pragma push_macro("pr_info")
#undef pr_info
#define pr_info(...) abort()
#define pr_warn(...) abort()
#define msleep(ms) abort()
#include "pci-discovery.h"
#undef msleep
#undef pr_warn
#pragma pop_macro("pr_info")
