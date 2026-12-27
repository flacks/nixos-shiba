// SPDX-License-Identifier: GPL-2.0-only
/* Run Linux save-buffer allocation against the measured Shiba capability
 * lists, then vary the Virtual Channel payload and inject read failures.
 */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <linux/pci_regs.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define ARRAY_SIZE(a) ((int)(sizeof(a) / sizeof((a)[0])))
#define FIELD_GET(mask, value) (((value) & (mask)) >> __builtin_ctz(mask))
struct pci_dev { bool endpoint; };
struct pci_cap_saved_state {
    struct { u16 cap_nr; bool cap_extended; int size; u32 data[1]; } cap;
};
int pci_add_ext_cap_save_buffer(struct pci_dev *, u16, unsigned int);
#define kzalloc(size, flags) calloc(1, size)
static unsigned queries, reads, fail_at, reservations;
static int bytes, offsets[10];
static u32 port, arb, resource;

/* The Shiba lists have PCIe on both functions and VC and LTR only
 * on the endpoint. Allocation checks VC presence a second time.
 */
static int pci_find_capability(struct pci_dev *dev, u16 id)
{
    const u16 order[] = {PCI_CAP_ID_EXP, PCI_CAP_ID_PCIX};
    assert(queries < 2 && order[queries++] == id);
    return id == PCI_CAP_ID_EXP ? (dev->endpoint ? 0xac : 0x70) : 0;
}

static int pci_find_ext_capability(struct pci_dev *dev, u16 id)
{
    const u16 order[] = {PCI_EXT_CAP_ID_LTR, PCI_EXT_CAP_ID_MFVC, PCI_EXT_CAP_ID_VC,
                         dev->endpoint ? PCI_EXT_CAP_ID_VC : PCI_EXT_CAP_ID_VC9, PCI_EXT_CAP_ID_VC9};
    assert(queries >= 2 && queries < 7 && order[queries++ - 2] == id);
    if (!dev->endpoint) return 0;
    if (id == PCI_EXT_CAP_ID_LTR) return 0x1b0;
    return id == PCI_EXT_CAP_ID_VC ? 0x160 : 0;
}

static void pci_add_saved_cap(struct pci_dev *dev, struct pci_cap_saved_state *state)
{
    const u16 order[] = {PCI_CAP_ID_EXP, PCI_EXT_CAP_ID_LTR, PCI_EXT_CAP_ID_VC};
    assert(reservations < 3 && state->cap.cap_nr == order[reservations]);
    assert(state->cap.cap_extended == (reservations != 0));
    if (!reservations) {
        assert(state->cap.size == 14 && !reads);
    } else {
        assert(dev->endpoint);
        if (reservations == 1) assert(state->cap.size == 4 && !reads);
        else bytes = state->cap.size;
    }
    reservations++;
    free(state);
}

static int pci_read_config_dword(struct pci_dev *dev, int pos, u32 *value)
{
    assert(dev->endpoint && reads < 10);
    offsets[reads++] = pos;
    if (reads == fail_at) {
        *value = ~0U;
        return 1;
    }
    *value = pos == 0x164 ? port : pos == 0x168 ? arb : resource;
    return 0;
}

/* Control, table and write paths must be unreachable during sizing. */
#define pci_read_config_word(dev, pos, ptr) ((void)(pos), abort())
#define pci_write_config_word(dev, pos, val) abort()
#define pci_write_config_dword(dev, pos, val) abort()
#define pci_vc_load_arb_table(dev, pos) abort()
#define pci_vc_load_port_arb_table(dev, pos, i) abort()
#define pci_vc_enable(dev, pos, i) abort()
#define pci_vc_save_restore_dwords(dev, pos, buf, count, save) abort()
#define pci_err(dev, ...) abort()
#include "pci-vc.h"

static void size_vc(bool endpoint, unsigned fail)
{
    struct pci_dev dev = { .endpoint = endpoint };
    fail_at = fail;
    queries = reads = reservations = 0;
    bytes = 0;
    pci_allocate_cap_save_buffers(&dev);
    assert(queries == (endpoint ? 7U : 6U));
    assert(reservations == (endpoint ? 3U : 1U));
}

int main(void)
{
    size_vc(false, 0);
    assert(!bytes && !reads);

    /* Both measured words were zero. Port Capability 2 was skipped. */
    port = resource = 0;
    arb = ~0U;
    size_vc(true, 0);
    assert(reads == 2 && offsets[0] == 0x164 && offsets[1] == 0x170);
    assert(bytes == 8);
    puts("Pixel save buffers passed root 14, endpoint 14 + 4 + 8 bytes, VC reads 164 and 170.");

    arb = 0;
    for (unsigned extra = 0; extra <= 7; extra++) {
        for (unsigned low = 0; low <= extra; low++) {
            port = (low << 4) | extra;
            size_vc(true, 0);
            assert(reads == 2 + extra + !!low && offsets[0] == 0x164);
            if (low) assert(offsets[1] == 0x168);
            for (unsigned i = 0; i <= extra; i++)
                assert(offsets[1 + !!low + i] == 0x170 + 12 * (int)i);
            assert(bytes == 8 + 4 * (int)extra);
            /* The next measured header is at 1b0. Count whole resources,
             * including their control and status, not just the first word.
             */
            assert((offsets[reads-1] + 12 <= 0x1b0) == (extra <= 4));
        }
    }

    /* VC0 and VC1, 32 phases in each table. No table data is read. */
    port = 0x11;
    arb = resource = 0x01000002;
    size_vc(true, 0);
    assert(reads == 4 && bytes == 12 + 32 + 2 * 4);
    port = arb = resource = 0;
    size_vc(true, 1);
    assert(reads == 10 && offsets[8] == 0x1b8 && offsets[9] == 0x1c4);
    assert(bytes == 36);
    size_vc(true, 2);
    assert(reads == 2 && bytes == 8 + 32);
    puts("PCI VC sizing passed 36 count pairs, missing VC, arbitration tables and two failed reads.");
}
