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

static u32 pci_sample(struct pci_bus *bus, void *addr, unsigned width)
{
    assert(pci_locked && pci_allocation);
#ifdef HOST_PCI_READ
    static const unsigned offsets[] = {4, 0, 8, 0xe, 0x34, 0x70, 0x74, 0x78, 0x7c, 0x80, 0x94, 0x98};
    static const unsigned sizes[] = {4, 4, 4, 1, 1, 4, 4, 2, 4, 2, 4, 2};
    static const u32 values[] = {
        0x00100000, 0x1234abcd, 1, 1, 0x40, 0x00420010,
        0x04108001, 0x2040, 0x00736813, 0, 0x800, 0x400,
    };
    assert(mapped == 8 && claims == 7 && reset_high && start_count && !stop_count);
    assert(id_writes == 6 && !id_undos);
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    if (bus->number == 1) {
        assert(!root_reads && pci_endpoint_reads++ == id_transactions + ctl_reads);
        if (width == 4) return read_bit10(addr);
        return ctl_read(addr, width);
    }
    unsigned n = root_reads++, slot = n % 12;
    assert(!bus->number && pci_endpoint_reads == 59 && n < 25);
    assert(addr == (unsigned char *)bridge_page + offsets[slot] && width == sizes[slot]);
    assert(id_reads == 150 + 32 * (59 + n) && id_guards == 10 + 2 * (59 + n));
    if (id_case == ROOT_ERROR && position == n + 1) return ~0U;
    if (id_case == ROOT_DRIFT && n == 11 + position) return values[slot] ^ 1;
    if (id_case == ROOT_COMMAND && n == 12 * ((position - 1) / 3))
        return values[slot] | (1U << ((position - 1) % 3));
    if (id_case == ROOT_BAD && n == root_bad_slot[position - 1])
        return position == 1 ? 0 : position == 2 ? 0x1234ffff : values[slot] ^ 1;
    return values[slot];
#else
    (void)bus; (void)addr; (void)width;
    abort();
#endif
}
#include "pci-access.h"
