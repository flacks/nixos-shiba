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
