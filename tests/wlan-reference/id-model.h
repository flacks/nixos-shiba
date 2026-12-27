// SPDX-License-Identifier: GPL-2.0-only
/* Model the measured root port and a single 4 KiB CFG0 window. */
#if defined(HOST_BARS) || defined(HOST_ASSIGN) || defined(HOST_SELECTOR) || defined(HOST_EXTCAPS) || defined(HOST_PCIE_CTL)
#define CFG_READS 32U
static const unsigned cap_order[] = {0x48, 0x58, 0x68, 0xac};
static const u32 cap_words[] = {0xfe035801, 0x008a6805, 0x0038ac09, 0x00020010};
#elif defined(HOST_CAPS)
/* Both ends of conventional space, a backward link and the full budget. */
#define CFG_READS 48U
static const unsigned cap_order[] = {
    0x48, 0x80, 0x40, 0xfc, 0xc0, 0xb0, 0x70, 0x60, 0x50, 0x90, 0xd0, 0xa0
};
static const u32 cap_words[] = {
    0x00018001, 0x00804005, 0x0002fc10, 0x0000c009, 0x0000b009, 0x00007009,
    0x00006009, 0x00005009, 0x00009009, 0x0000d009, 0x0000a009, 0x00000009
};
#elif defined(HOST_INVENTORY)
#define CFG_READS 24U
#elif defined(HOST_HEADER)
#define CFG_READS 8U
#else
#define CFG_READS 1U
#endif
#ifdef HOST_ASSIGN
/* Ten passes, each preceded by a route check and containing eight reads. */
#define BAR_CHECKS 90U
#elif defined(HOST_BARS)
#define BAR_CHECKS 31U
#elif defined(HOST_PAGE)
#define BAR_CHECKS 21U
#elif defined(HOST_L1SS)
/* 21 endpoint header reads, 8 root headers, 3 command and 12 payload reads. */
#define BAR_CHECKS 44U
#elif defined(HOST_EXTCAPS)
#define BAR_CHECKS 37U
#elif defined(HOST_RETRAIN)
/* Add one guarded pair after settling. Polls have a separate register model. */
#define BAR_CHECKS (27U + 2 + 6 * 3)
#elif defined(HOST_COMMON_CLOCK)
/* 27 controls, a link pair and five snapshots (one route check plus two reads). */
#define BAR_CHECKS (27U + 2 + 5 * 3)
#elif defined(HOST_EP_INTX)
/* Controls, two link checks, three pairs of lanes plus dwords, two writes. */
#define BAR_CHECKS (27U + 4 + 9 + 2)
#elif defined(HOST_RCB)
/* Two control sweeps, two link pairs, a second inventory and a write guard. */
#define BAR_CHECKS (27U + 2 + 1 + CFG_READS + 27 + 2)
#elif defined(HOST_PCIE_CTL)
#define BAR_CHECKS 27U
#elif defined(HOST_ROM_SIZE)
#define BAR_CHECKS 14U
#elif defined(HOST_SELECTOR)
#define BAR_CHECKS 7U
#else
#define BAR_CHECKS 0U
#endif
/* Each guarded transaction adds one route check, including two guards. */
#ifdef HOST_LAYOUT
/* Add 27 full window checks, four address undos, DBI override
 * samples around three pairs, the enable poll and two disable reads.
 */
#define LAYOUT_READS (4097U + 27 * 51 + 4 * 15 + 6 + 1 + 2)
#define LAYOUT_GUARDS (262U + 27 * 2 + 4 + 1)
#ifdef HOST_DECODE
/* Four sets of eight endpoint reads plus an initial check for each
 * set. Two more route checks guard the local command restore.
 */
#ifdef HOST_CHIPID
/* Three selector passes, one complete route and page recheck, six
 * additional configuration reads and the one memory transaction. */
#ifdef HOST_EROM
/* Two pointer reads and two further sets of three configuration checks. */
#define LIVE_CHECKS 53U
#define CHIP_CHECKS 12U
#else
#define LIVE_CHECKS 45U
#define CHIP_CHECKS 6U
#endif
#ifdef HOST_OOBR
/* Repeat the layout without the initial function inventory. Each
 * extra router load adds one translation and three config checks. */
#ifdef HOST_OOBR_CORES
#define ROUTER_LOADS 46U
#else
#define ROUTER_LOADS 2U
#endif
#define ROUTER_CHECKS (3U + 3 * ROUTER_LOADS)
#define ROUTER_PASSES (49 + 4 * (ROUTER_LOADS - 2))
#define ROUTER_READS (LAYOUT_READS - (225 + 31 * 32) + ROUTER_PASSES * 51 + 1 + 32 * 32)
#define ROUTER_GUARDS (LAYOUT_GUARDS - (20 + 31 * 2) + ROUTER_PASSES * 2 + 1 + 32 * 2)
#else
#define ROUTER_READS 0U
#define ROUTER_GUARDS 0U
#endif
#ifdef HOST_EROM2_CORES
#define PAIR_LOADS 140U
#define IFACE_BASE 0x27cU
#define CORE_LOADS (PAIR_LOADS + 112U * 2)
#elif defined(HOST_EROM2)
#define PAIR_LOADS 4U
#define IFACE_BASE 0x118U
#define CORE_LOADS (PAIR_LOADS + 89U * 2)
#elif defined(HOST_EROM1)
#define CORE_LOADS 140U
#else
#define CORE_LOADS 4U
#endif
#ifdef HOST_COREINFO
/* The router budget already includes two loads. Each additional
 * load adds a translation check and three config reads. */
#define EROM1_READS (ROUTER_READS + (CORE_LOADS - 2) * 4 * 51)
#define EROM1_GUARDS (ROUTER_GUARDS + (CORE_LOADS - 2) * 4 * 2)
#else
#define EROM1_READS 0U
#define EROM1_GUARDS 0U
#endif
#define LOCAL_READS (LAYOUT_READS + LIVE_CHECKS * 51 + 1 + 30 * 32 + ROUTER_READS + EROM1_READS)
#define LOCAL_GUARDS (LAYOUT_GUARDS + LIVE_CHECKS * 2 + 1 + 30 * 2 + ROUTER_GUARDS + EROM1_GUARDS)
#else
#define LOCAL_READS (LAYOUT_READS + 38 * 51 + 1)
#define LOCAL_GUARDS (LAYOUT_GUARDS + 38 * 2 + 1)
#endif
#else
#define LOCAL_READS LAYOUT_READS
#define LOCAL_GUARDS LAYOUT_GUARDS
#endif
#elif defined(HOST_PCI_READ)
#define ROOT_READS 43U
#ifdef HOST_PME
#define PM_READS 40U
#define PM_WRITES 2U
#define IRQ_READS 0U
#define CORE_READS 0U
#define CORE_CHECKS 0U
#define SIZE_CHECKS 0U
#define SIZE_READS 0U
#define RETRY_READS 0U
#else
#define PM_READS 20U
#define PM_WRITES 0U
#define IRQ_READS 38U
#define CORE_READS 46U
#define CORE_CHECKS 10U
#define SIZE_CHECKS 3U
#define SIZE_READS 7U
#define RETRY_READS 12U
#endif
#ifdef HOST_PCI_EXT
#define EXT_WALKS 6U
#define EXT_HEADERS 32U
#else
#define EXT_WALKS 0U
#define EXT_HEADERS 0U
#endif
#ifdef HOST_VC_SINGLE
#define VC_READS 4U
#elif defined(HOST_PCI_VC)
#define VC_READS 14U
#else
#define VC_READS 0U
#endif
#define LOCAL_STEPS (CFG_READS + BAR_CHECKS + ROOT_READS + PM_READS + PM_WRITES + IRQ_READS + \
                     CORE_CHECKS + SIZE_CHECKS + RETRY_READS + EXT_WALKS + VC_READS - 1)
#define LOCAL_READS (225U + LOCAL_STEPS * 32 + CORE_READS + SIZE_READS + EXT_HEADERS + VC_READS)
#define LOCAL_GUARDS (20U + LOCAL_STEPS * 2)
#else
#define LOCAL_READS (225U + (CFG_READS + BAR_CHECKS - 1) * 32)
#define LOCAL_GUARDS (20U + (CFG_READS + BAR_CHECKS - 1) * 2)
#endif
enum id_case {
    ID_OK, ID_RESOURCE, ID_WRONG_LINK, ID_WRONG_ATU, ID_READ, ID_PMU, ID_DROP,
    ID_EMPTY,
#ifdef HOST_HEADER
    HEADER_READ_ERROR, HEADER_BAD_FIELD, HEADER_DRIFT,
#endif
#ifdef HOST_INVENTORY
    INVENTORY_BAD_FIELD,
#endif
#ifdef HOST_CAPS
    CAPS_RESET, CAPS_BAD, CAPS_LOOP, CAPS_LONG, CAPS_DRIFT,
#endif
#ifdef HOST_PCIE_CTL
#ifdef HOST_RCB
    RCB_PROFILE, RCB_PRE, RCB_POST, RCB_STATUS, RCB_DRIFT,
#elif defined(HOST_EP_INTX)
    INTX_PROFILE, INTX_BAD_READ, INTX_BIT, INTX_DROP,
#elif defined(HOST_COMMON_CLOCK)
    CCC_PROFILE, CCC_BIT, CCC_DROP, CCC_FOREIGN, CCC_STUCK,
#ifdef HOST_RETRAIN
    RL_TIMEOUT, RL_PMU, RL_IO, RL_BAD, RL_EP, RL_DRIFT,
#endif
#endif
    CTL_ERROR, CTL_COMMAND, CTL_POINTER, CTL_CHANGE, CTL_ONES, CTL_LANE,
#ifdef HOST_PCI_READ
    ROOT_ERROR, ROOT_DRIFT, ROOT_COMMAND, ROOT_BAD, ROOT_VIEW,
    PM_READ_ERROR, PM_FIELD, PM_DRIFT,
#ifdef HOST_PME
    PME_PROFILE, PME_DROP, PME_EVENT, PME_POST,
#else
    IRQ_EMPTY, IRQ_FIELD, IRQ_FLAGS, IRQ_DRIFT, IRQ_BAD_ROOT,
    CORE_ERROR, CORE_FIELD, CORE_POINTER,
    SIZE_HEADER, SIZE_FAILURE, SIZE_CHANGE,
    RETRY_EMPTY, RETRY_COMMAND, RETRY_DRIFT,
#ifdef HOST_PCI_EXT
    EXT_BUS_EMPTY, EXT_BUS_ID, EXT_BUS_NEXT,
#ifdef HOST_PCI_VC
    VC_EMPTY, VC_DRIFT, VC_BAD_COUNT,
#endif
#endif
#endif
#endif
#endif
#ifdef HOST_L1SS
    EXT_ERROR, EXT_POINTER, L1_COMMAND, L1_HEADER, L1_CHANGE, L1_POINTER,
#elif defined(HOST_EXTCAPS)
    EXT_ERROR, EXT_COMMAND, EXT_ID, EXT_FIRST, EXT_BAD, EXT_LONG, EXT_DRIFT, EXT_POINTER,
#endif
#ifdef HOST_SELECTOR
    SELECTOR_ERROR, SELECTOR_DRIFT, SELECTOR_COMMAND, SELECTOR_POINTER,
#ifdef HOST_ROM
    ROM_BAD_LOW, ROM_BAD_PIN,
#ifdef HOST_ROM_SIZE
    ROM_ORIGINAL, ROM_MASK, ROM_STUCK, ROM_AFTER, ROM_CHANGE,
#endif
#elif defined(HOST_EXTCFG)
    EXTCFG_ID, EXTCFG_MIRROR,
#endif
#endif
#ifdef HOST_PAGE
    PAGE_RESET, PAGE_DROP, PAGE_READ, PAGE_DRIFT, PAGE_FOREIGN, PAGE_STUCK, PAGE_WRONG_ID,
#endif
#ifdef HOST_BARS
    BAR_DROP, BAR_BAD, BAR_DRIFT,
#elif defined(HOST_ASSIGN)
    ASSIGN_DROP, ASSIGN_READ, ASSIGN_DRIFT, ASSIGN_STALE, ASSIGN_STUCK,
    ASSIGN_FOREIGN, ASSIGN_HIGH, ASSIGN_COMMAND,
#endif
#ifdef HOST_LAYOUT
    LAYOUT_DROP, LAYOUT_FOREIGN, LAYOUT_STUCK, LAYOUT_OTHER, LAYOUT_ENDPOINT,
#endif
#ifdef HOST_DECODE
    DECODE_DROP, DECODE_STUCK, DECODE_FOREIGN, DECODE_STALE,
#endif
#ifdef HOST_CHIPID
    CHIP_CHECK, CHIP_BAD, CHIP_DROP, CHIP_RESTORE, CHIP_ROUTE,
#endif
#ifdef HOST_EROM
    EROM_ID, EROM_BAD, EROM_DRIFT, EROM_ROUTE,
#endif
#ifdef HOST_OOBR
    OOBR_PTR, OOBR_RECHECK, OOBR_DROP, OOBR_CHECK, OOBR_BAD, OOBR_DRIFT, OOBR_ROUTE, OOBR_FOREIGN,
#ifdef HOST_OOBR_CORES
    ROUTER_CAP, ROUTER_DRIFT, ROUTER_EMPTY, ROUTER_FAULT,
#endif
#endif
#ifdef HOST_COREINFO
    CORE_CAP, CORE_RECHECK, CORE_DROP, CORE_CHECK, CORE_BAD, CORE_DRIFT, CORE_ROUTE, CORE_FOREIGN,
#endif
#if defined(HOST_EROM1) || defined(HOST_EROM2)
    CORE_FIRST, CORE_EMPTY, CORE_FAULT,
#ifdef HOST_EROM2_CORES
    CORE_LAST, CORE_TAIL,
#endif
#endif
    ID_END
};
static enum id_case id_case;
static unsigned int id_reads, id_guards, id_writes, id_undos, id_transactions;
static u32 id_bus, id_fields[] = {0, 0, 0, 0, 0xfff, 0, 0};
static const u32 final_route[] = {4, 0x80000000, 0x60ffe000, 0, 0x60ffefff, 0x01000000, 0};
#ifdef HOST_PCIE_CTL
static unsigned ctl_reads;
#ifdef HOST_PCI_READ
static unsigned root_reads, pci_endpoint_reads, pm_reads;
static const unsigned pm_guard[] = {
    1, 2, 3, 5, 6, 7, 8, 10, 11, 12, 13, 15, 16, 17, 18, 20,
#ifdef HOST_PME
    21, 22, 23, 25, 26, 27, 28, 30, 31, 32, 33, 35, 36, 37, 38, 40,
#endif
};
#ifdef HOST_PME
static unsigned pme_writes;
static u32 pm_state[] = {0x0008, 0x4108};
#else
static unsigned irq_reads, core_reads, core_checks;
static unsigned size_reads, size_checks, retry_reads;
#ifdef HOST_PCI_EXT
static unsigned ext_bus_reads, ext_bus_checks;
#ifdef HOST_PCI_VC
static unsigned vc_reads;
#endif
#endif
static const unsigned retry_cmd[] = {1, 2, 5, 6, 7, 8, 11, 12};
#ifdef HOST_ROOT_MSIX
#define DBI_HEADER 0U
#else
#define DBI_HEADER 0x14820001U
#endif
static const u32 bad_ext_header[] = {
    0xa5a5144d, 0xffffffff, 0xffff, 0x10000, 0x14810000, 0x1480ffff,
    1, 0x14800001, 0x10010001, 0x0fc10001, 0x14910001, 0xfff10001,
};
static const u32 irq_bad_root[] = {
    0x00007000, 0x000070ff, 0x00007001, 0x00000005, 0x00005005,
    0x00006c05, 0x00007105, 0x0000fc05, 0xffff7005, 0xffff7011,
};
#endif
static const unsigned root_bad_slot[] = {1, 1, 2, 3, 4, 5, 9, 1, 1};
#endif
static const unsigned ctl_pair[] = {4, 5, 7, 8, 10, 11};
static const unsigned ctl_lane[] = {1, 2, 3, 6, 9, 12};

#ifdef HOST_RCB
static unsigned rcb_writes;

static void rcb_write(u32 value, void *addr)
{
    assert(!rcb_writes && !value && addr == (unsigned char *)cfg_word + 0xbc);
    assert(mapped == 8 && claims == 7 && reset_high && start_count && !stop_count);
    assert(id_transactions == CFG_READS && id_writes == 6 && !id_undos && ctl_reads == 29);
    assert(id_reads == 150 + 32 * (CFG_READS + 29));
    assert(id_guards == 10 + 2 * (CFG_READS + 29));
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    rcb_writes++;
}
#endif

#ifdef HOST_EP_INTX
static unsigned intx_writes;
static u32 intx_command;

static void intx_write(u32 value, void *addr)
{
    assert(intx_writes < 2 && value == (intx_writes ? 0 : 0x400));
    assert(addr == (unsigned char *)cfg_word + 4);
    assert(intx_command == (value ^ 0x400));
    assert(mapped == 8 && claims == 7 && reset_high && start_count && !stop_count);
    assert(id_transactions == CFG_READS && id_writes == 6 && !id_undos);
    assert(ctl_reads == 32 + intx_writes * 3);
    unsigned step = CFG_READS + ctl_reads + intx_writes;
    assert(id_reads == 150 + 32 * step && id_guards == 10 + 2 * step);
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    intx_writes++;
    if (id_case != INTX_DROP || position != intx_writes)
        intx_command = value;
}
#endif

#ifdef HOST_COMMON_CLOCK
static unsigned ccc_writes;
static u32 ccc_root, ccc_ep;
#ifdef HOST_RETRAIN
#include "retrain-model.h"
#endif

static void ccc_write(u32 value, void *addr)
{
    bool local = addr == bridge_page + 0x80/4;
    u32 *control = local ? &ccc_root : &ccc_ep;

    assert(local || addr == (unsigned char *)cfg_word + 0xbc);
    assert(mapped == 8 && claims == 7 && reset_high && start_count && !stop_count);
    assert(id_transactions == CFG_READS && id_writes == 6 && !id_undos);
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
#ifdef HOST_RETRAIN
    if (value == 0x60) {
        assert(local);
        rl_start();
        return;
    }
    assert(!rl_polling && (local || value || rl_settled));
#endif
    assert(value == (ccc_writes < 2 ? 0x40U : 0));
    assert(*control == (value ^ 0x40));
    /* Once either end is unconfirmed, only the verified local bit
     * may be cleared. Never repeat an endpoint write.
     */
    if (!local || value || id_case == ID_OK) {
        unsigned step = CFG_READS + 32 + 3 * ccc_writes;
        assert(ccc_writes < 4 && local == (ccc_writes % 2 != 0));
        unsigned reads = 31 + 2 * ccc_writes;
#ifdef HOST_RETRAIN
        if (ccc_writes >= 2) {
            assert(rl_settled);
            step += 3;
            reads += 2;
        }
#endif
        assert(ctl_reads == reads);
        assert(id_reads == 150 + 32 * step && id_guards == 10 + 2 * step);
        assert(ccc_ep == (ccc_writes == 1 || ccc_writes == 2 ? 0x40U : 0));
    }
    assert(++ccc_writes <= 5);
    if (id_case == CCC_FOREIGN && ccc_writes == 2) {
        *control = 0x40 ^ BIT(position - 1);
        return;
    }
    if (id_case == CCC_DROP && position == ccc_writes) return;
    if (id_case == CCC_STUCK && ccc_writes >= 4) return;
    *control = value;
}
#endif

static u32 ctl_read(void *p, unsigned width)
{
    static const unsigned offsets[] = {
        4, 6, 0x3d, 0x3c, 0xb0, 0xb4, 0xb4, 0xb8, 0xbc, 0xbc, 0xd0, 0xd4, 0xd4,
    };
    static const unsigned widths[] = {4, 2, 1, 1, 4, 4, 2, 4, 4, 2, 4, 4, 2};
    static const u32 values[] = {
#if defined(HOST_RCB) || defined(HOST_EP_INTX) || defined(HOST_COMMON_CLOCK)
        0x00100000, 0x10, 1, 0, 0x10008f82, 0x00012c10, 0x2c10,
        0x0046f813, 0x10110000, 0, 0x0009081f, 0, 0,
#else
        0x00100000, 0x10, 1, 0, 0x10008001, 0x000120e0, 0x20e0,
        0x13, 0x30110048, 0x48, 0x800, 0x0400, 0x0400,
#endif
    };
    unsigned n = ctl_reads++, slot = n % 13;
    assert(mapped == 8 && claims == 7 && reset_high && start_count && !stop_count);
    assert(id_transactions == CFG_READS && id_writes == 6 && !id_undos);
#ifdef HOST_COMMON_CLOCK
    if (n >= 27) {
        unsigned i = n - 27;
        unsigned step = CFG_READS + n + i/2;
        bool command = i >= 2 && i % 2 == 0;
        unsigned stage = i < 2 ? 0 : i/2 - 1;
#ifdef HOST_RETRAIN
        assert(i < 14 && !rl_polling);
        if (i >= 8) {
            assert(rl_settled);
            stage--;
        }
#else
        assert(i < 12);
#endif
        assert(width == (i == 1 ? 2U : 4U));
        assert(ccc_writes == stage);
        assert(ccc_root == (ccc_writes == 2 || ccc_writes == 3 ? 0x40U : 0));
        assert(id_reads == 150 + 32 * step && id_guards == 10 + 2 * step);
        assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
        assert(p == (unsigned char *)cfg_word + (command ? 4 : 0xbc));
        u32 value = command ? 0x00100000 : (width == 4 ? 0x10110000 : 0) | ccc_ep;
#ifdef HOST_RETRAIN
        if (!command && rl_settled && rl_gen3()) {
            value |= 0x00020000;
            if (id_case == RL_EP) value ^= BIT(position - 1);
        }
#endif
        unsigned first = i * 32 - (i > 1 ? 16 : 0);
        if (id_case == CCC_BIT && position > first && position <= first + 8 * width)
            return value ^ BIT(position - first - 1);
        return value;
    }
    if (id_case == CCC_PROFILE && (slot == ctl_pair[position - 1] ||
        ((slot == 6 || slot == 9 || slot == 12) && slot - 1 == ctl_pair[position - 1])))
        return values[slot] ^ 1;
#endif
#ifdef HOST_EP_INTX
    if (n >= 27) {
        static const unsigned lane[] = {0xbc, 0xbc, 6, 4, 4, 6, 4, 4, 6, 4, 4, 0xbc, 0xbc};
        static const unsigned size[] = {4, 2, 2, 2, 4, 2, 2, 4, 2, 2, 4, 4, 2};
        unsigned i = n - 27;
        assert(i < ARRAY_SIZE(lane) && width == size[i]);
        assert(p == (unsigned char *)cfg_word + lane[i]);
        assert(intx_writes == (unsigned)(n >= 32) + (unsigned)(n >= 35));
        unsigned step = CFG_READS + n + intx_writes;
        assert(id_reads == 150 + 32 * step && id_guards == 10 + 2 * step);
        assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
        u32 value = lane[i] == 0xbc ? (width == 4 ? 0x10110000 : 0) :
                    lane[i] == 6 ? 0x10 : intx_command | (width == 4 ? 0x00100000 : 0);
        if (id_case == INTX_BAD_READ && position == i + 1)
            return width == 4 ? ~0U : 0xffff;
        if (id_case == INTX_BIT && i == (position - 1) / 16)
            return value ^ (1U << ((position - 1) % 16 + (width == 4 ? 16 : 0)));
        return value;
    }
    if (id_case == INTX_PROFILE && (slot == ctl_pair[position - 1] ||
        ((slot == 6 || slot == 9 || slot == 12) && slot - 1 == ctl_pair[position - 1])))
        return values[slot] ^ 1;
#endif
#ifdef HOST_RCB
    if (n >= 27) {
        /* Two extra lanes, then the post-write inventory, controls and lanes. */
        assert(rcb_writes == (n >= 29));
        unsigned step = CFG_READS + n + rcb_writes;
        assert(id_reads == 150 + 32 * step && id_guards == 10 + 2 * step);
        assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
        assert(n < 90);
        u32 value;
        if (n >= 29 && n < 61) {
            static const unsigned header[] = {0, 4, 8, 12, 16, 20, 24, 28, 32, 36, 44, 52};
            static const u32 words[] = {0x444414e4, 0x00100000, 0x02800003, 0,
                                        4, 0, 4, 0, 12, 0, 0x439814e4, 0x48};
            unsigned i = (n - 29) % 16;
            unsigned off = i < 12 ? header[i] : cap_order[i-12];
            assert(width == 4 && p == (unsigned char *)cfg_word + off);
            value = i < 12 ? words[i] : cap_words[i-12];
        } else {
            slot = n < 29 ? 8 + n - 27 : n >= 88 ? 8 + n - 88 : (n - 61) % 13;
            assert(width == widths[slot] && p == (unsigned char *)cfg_word + offsets[slot]);
            value = values[slot];
        }
        if (id_case == RCB_PRE && n == 27 && position <= 32) return value ^ (1U << (position - 1));
        if (id_case == RCB_PRE && n == 28 && position == 33) return 8;
        if (id_case == RCB_POST && n == 28 + position)
            return width == 1 ? 0xff : width == 2 ? 0xffff : ~0U;
        if (id_case == RCB_STATUS && n == 88) return value ^ (1U << (position - 1));
        if (id_case == RCB_DRIFT && position >= 3 && n == 69 + 13 * (position - 3))
            return value ^ 0x80000000U;
        return value;
    }
    if (id_case == RCB_DRIFT && position <= 2 && n == 8 + 13 * (position - 1))
        return values[slot] ^ 0x80000000U;
    /* A different but stable capability or control must prevent the write. */
    if (id_case == RCB_PROFILE && (slot == ctl_pair[position - 1] ||
        ((slot == 6 || slot == 9 || slot == 12) && slot - 1 == ctl_pair[position - 1])))
        return values[slot] ^ 1;
#endif
    assert(n < BAR_CHECKS && p == (unsigned char *)cfg_word + offsets[slot]);
    assert(width == widths[slot]);
    assert(id_reads == 150 + 32 * (CFG_READS + n));
    assert(id_guards == 10 + 2 * (CFG_READS + n));
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    if (id_case == CTL_ERROR && n + 1 == position)
        return width == 1 ? 0xff : width == 2 ? 0xffff : ~0U;
    if (id_case == CTL_COMMAND && n == 13 * ((position - 1) / 3))
        return values[0] | (1U << ((position - 1) % 3));
    if (id_case == CTL_CHANGE && n == 13 + ctl_pair[position - 1])
        return values[slot] ^ 1;
    if (id_case == CTL_ONES && n == 5 + (position - 1) * 3)
        return 0x1234ffff;
    if (id_case == CTL_LANE && n == 13 * ((position - 1) / 6) + ctl_lane[(position - 1) % 6])
        return values[slot] ^ 1;
    /* Changes confined to the upper status halves must not change the controls. */
#if defined(HOST_RCB) || defined(HOST_EP_INTX) || defined(HOST_COMMON_CLOCK)
    if (slot == 8) return values[slot];
#endif
    if (n >= 13 && (slot == 5 || slot == 8 || slot == 11)) return values[slot] ^ 0x80000000;
    return values[slot];
}
#endif
#ifdef HOST_L1SS
#include "l1ss-model.h"
#elif defined(HOST_EXTCAPS)
static const unsigned ext_offset[] = {
    0x100, 0x13c, 0x148, 0x158, 0x168, 0x178, 0x188, 0x198,
    0x1a8, 0x1b8, 0x1c8, 0x1d8, 0x1e8, 0x1f8, 0x208, 0xffc,
};
static const u32 bad_ext[] = {
    0, 0x444414e4, 0x0001ffff, 0x0fc10003, 0x10010003, 0x13c10003,
    0x14010003, 0x14410003, 0x14910003, 0xfff10003,
};
static unsigned ext_reads;
static u32 ext_word(unsigned i)
{
    unsigned next = i == 15 ? 0 : ext_offset[i + 1];
    return (next << 20) | (i == 0 ? 0x10001 : i == 1 ? 0x10003 : 0x10018);
}
static u32 ext_read(unsigned i)
{
    unsigned n = ext_reads++, slot = n % 18;
    unsigned offset = slot == 0 ? 4 : slot == 1 ? 0 : ext_offset[slot - 2];
    if (id_case == EXT_LONG && n == 17) offset = 0xff8;
    assert(n < BAR_CHECKS && 4 * i == offset);
    assert(id_reads == 150 + 32 * (CFG_READS + n));
    assert(id_guards == 10 + 2 * (CFG_READS + n));
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    if (id_case == EXT_ERROR && n + 1 == position) return ~0U;
    if (!slot) {
        if (id_case == EXT_COMMAND && (position - 1) / 3 == n / 18)
            return 0x00100000 | (1U << ((position - 1) % 3));
        return 0x00100000;
    }
    if (slot == 1) return id_case == EXT_ID && n / 18 + 1 == position ? 0 : 0x444414e4;
    if (id_case == EXT_FIRST && n == 2) return 0x14010001;
    if (id_case == EXT_BAD && n == 3) return bad_ext[position - 1];
    if (id_case == EXT_LONG && n == 16) return 0xff810018;
    if (id_case == EXT_LONG && n == 17) return 0xffc10018;
    if (id_case == EXT_DRIFT && n == 19 + position)
        return ext_word(slot - 2) ^ (position == 16 ? 1U : 0x01000000U);
    return ext_word(slot - 2);
}
#endif
#ifdef HOST_SELECTOR
static unsigned selector_reads;
#ifdef HOST_ROM_SIZE
static unsigned rom_writes;
static bool mask_read;
static u32 rom_reg;
#endif
#ifdef HOST_PAGE
#include "page-model.h"
#endif

static u32 selector_read(unsigned i)
{
#ifdef HOST_ROM
    static const unsigned offsets[] = {4, 0x30, 0x3c, 4, 0x30, 0x3c, 4};
#ifdef HOST_ROM_SIZE
    static const u32 values[] = {0x00100000, 0, 0x100};
    bool after = selector_reads >= 7;
    if (after && rom_writes == 1) {
        assert(i == 0x30 / 4 && !mask_read);
        mask_read = true;
        if (id_case == ROM_MASK)
            return position <= 11 ? 0xffff8000U | (1U << (position - 1)) :
                   position == 12 ? 0xffef0000U : ~0U;
        return rom_reg;
    }
    assert(rom_writes == (after ? 2U : 0U));
#else
    static const u32 values[] = {0x00100000, 0x12345000, 0x005a04fe};
#endif
#elif defined(HOST_EXTCFG)
    static const unsigned offsets[] = {4, 0, 0x100, 4, 0, 0x100, 4};
    static const u32 values[] = {0x00100000, 0x444414e4, 0x18010001};
#else
    static const unsigned offsets[] = {4, 0x80, 0x88, 4, 0x80, 0x88, 4};
#ifdef HOST_PAGE
    static const u32 values[] = {0x00100000, 0x18001000, 0x00080080};
    if (page_writes) return page_read(i);
#else
    static const u32 values[] = {0x00100000, 0x18000000, 0x005aa500};
#endif
#endif
    unsigned n = selector_reads++;
    assert(id_reads == 150 + 32 * (CFG_READS + n));
    assert(id_guards == 10 + 2 * (CFG_READS + n));
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
#ifdef HOST_ROM_SIZE
    if (after) {
        n -= 7;
        assert(n < ARRAY_SIZE(offsets) && 4 * i == offsets[n]);
        if (id_case == ROM_AFTER && n + 1 == position) return ~0U;
        if (id_case == ROM_CHANGE && n % 3 == position - 1)
            return values[n % 3] ^ (position == 1 ? 4 : position == 2 ? 0x1000 : 1);
        return n % 3 == 1 ? rom_reg : values[n % 3];
    }
    if (id_case == ROM_ORIGINAL && n % 3 == position)
        return position == 1 ? 0x1000 : 0x200;
#endif
    assert(n < ARRAY_SIZE(offsets) && 4 * i == offsets[n]);
    if (id_case == SELECTOR_ERROR && position == n + 1) return ~0U;
#ifdef HOST_ROM
    if (id_case == ROM_BAD_LOW && n == 1) return values[1] | (1U << (position - 1));
    if (id_case == ROM_BAD_PIN && n == 2) return position == 1 ? 0x500 : 0xff00;
#elif defined(HOST_EXTCFG)
    if (id_case == EXTCFG_ID && n == 1 + 3 * (position - 1)) return 0;
    if (id_case == EXTCFG_MIRROR && n == 2 + 3 * (position - 1)) return values[1];
#endif
    if (id_case == SELECTOR_DRIFT && position + 3 == n) return values[n % 3] ^ 0x1000;
    if (id_case == SELECTOR_COMMAND && (position - 1) / 3 * 3 == n)
        return values[0] | (1U << ((position - 1) % 3));
#ifdef HOST_PAGE
    if (id_case == PAGE_RESET && position == n % 3) return values[position] ^ 0x1000U;
#endif
    return values[n % 3];
}
#endif
#ifdef HOST_BARS
#include "bar-model.h"
#elif defined(HOST_ASSIGN)
#include "assign-model.h"
#ifdef HOST_LAYOUT
#include "layout-model.h"
#ifdef HOST_CHIPID
#include "chipid-model.h"
#ifdef HOST_OOBR
#include "oobr-model.h"
#endif
#endif
#endif
#endif
static unsigned id_cases(void)
{
    switch (id_case) {
#ifdef HOST_CHIPID
#ifdef HOST_EROM
#ifdef HOST_OOBR
#ifdef HOST_OOBR_CORES
    case ROUTER_CAP: return 2;
    case ROUTER_DRIFT: return 22;
    case ROUTER_EMPTY: return 11;
    case ROUTER_FAULT: return 44;
#endif
    case OOBR_RECHECK: case OOBR_DRIFT: return 2;
    case OOBR_ROUTE: return ROUTER_LOADS;
    case OOBR_BAD: return 3;
    case OOBR_CHECK: return ROUTER_CHECKS;
#ifdef HOST_COREINFO
    case CORE_CAP: case CORE_RECHECK: return 2;
    case CORE_DRIFT: return CORE_LOADS / 2;
    case CORE_BAD: return 3;
    case CORE_CHECK: return 3 + 3 * CORE_LOADS;
    case CORE_ROUTE: return CORE_LOADS;
#if defined(HOST_EROM1) || defined(HOST_EROM2)
    case CORE_FIRST: return 2;
#ifdef HOST_EROM2_CORES
    case CORE_LAST: return 2;
    case CORE_TAIL: return 6;
#endif
#ifdef HOST_EROM2
    case CORE_EMPTY: return 1;
#else
    case CORE_EMPTY: return 35;
#endif
    case CORE_FAULT: return CORE_LOADS;
#endif
#endif
#endif
    case EROM_ID: case EROM_ROUTE: return 2;
    case EROM_BAD: return 8;
#endif
    case CHIP_CHECK: return CHIP_CHECKS;
    case CHIP_BAD: return 4;
#endif
#ifdef HOST_PCI_READ
    case ID_RESOURCE: return 6;
    case PM_READ_ERROR: return PM_READS;
    case PM_FIELD: return ARRAY_SIZE(pm_guard) * 16;
    case PM_DRIFT: return 32;
#ifdef HOST_PME
    case PME_PROFILE: return 32;
    case PME_DROP: return 2;
    case PME_EVENT: return 4;
    case PME_POST: return 4 * 15;
#else
    case IRQ_EMPTY: case IRQ_FIELD: return IRQ_READS;
    case IRQ_FLAGS: return 4 * 16;
    case IRQ_DRIFT: return 16;
    case IRQ_BAD_ROOT: return ARRAY_SIZE(irq_bad_root);
    case CORE_ERROR: case CORE_FIELD: return CORE_READS;
    case CORE_POINTER: return 8;
    case SIZE_HEADER: return ARRAY_SIZE(bad_ext_header);
    case SIZE_FAILURE: case SIZE_CHANGE: return 6;
    case RETRY_EMPTY: return RETRY_READS;
    case RETRY_COMMAND: return ARRAY_SIZE(retry_cmd) * 16;
    case RETRY_DRIFT: return 2 * 16;
#ifdef HOST_PCI_EXT
    case EXT_BUS_EMPTY: case EXT_BUS_ID: case EXT_BUS_NEXT: return EXT_HEADERS;
#ifdef HOST_PCI_VC
    case VC_EMPTY: return VC_READS;
    case VC_DRIFT: return VC_READS / 2;
    case VC_BAD_COUNT: return 2;
#endif
#endif
#endif
    case ROOT_ERROR: return ROOT_READS;
    case ROOT_VIEW: return ROOT_READS - 25;
    case ROOT_DRIFT: return 12;
    case ROOT_COMMAND: return 9;
    case ROOT_BAD: return ARRAY_SIZE(root_bad_slot);
#else
    case ID_RESOURCE: return 5;
#endif
    case ID_WRONG_ATU: return 6;
    case ID_READ: return LOCAL_READS;
    case ID_PMU: return LOCAL_GUARDS;
    case ID_DROP: return 12;
    case ID_EMPTY: return 4;
#ifdef HOST_HEADER
    case HEADER_READ_ERROR: return CFG_READS;
    case HEADER_BAD_FIELD: return 7;
    case HEADER_DRIFT: return CFG_READS / 2;
#endif
#ifdef HOST_INVENTORY
    case INVENTORY_BAD_FIELD: return 9;
#endif
#ifdef HOST_CAPS
#ifdef HOST_BARS
    case BAR_DROP: return 12;
    case BAR_BAD: return 6;
    case BAR_DRIFT: return 37;
#elif defined(HOST_ASSIGN)
    case ASSIGN_DROP: return 6;
    case ASSIGN_READ: case ASSIGN_DRIFT: return ASSIGN_READS;
#ifdef HOST_LAYOUT
#ifdef HOST_DECODE
    case DECODE_DROP: return 4;
    case DECODE_STUCK: case DECODE_FOREIGN: case DECODE_STALE: return 2;
#endif
    case LAYOUT_DROP: return 10;
    case LAYOUT_FOREIGN: return 4;
    case LAYOUT_STUCK: return 2;
#endif
    case ASSIGN_STALE: case ASSIGN_STUCK: case ASSIGN_FOREIGN:
    case ASSIGN_HIGH: case ASSIGN_COMMAND: return 3;
#endif
    case CAPS_RESET: return 8;
    case CAPS_BAD: return 6;
    case CAPS_LOOP: return 3;
    case CAPS_DRIFT: return 3;
#ifdef HOST_PCIE_CTL
#ifdef HOST_RCB
    case RCB_PROFILE: return ARRAY_SIZE(ctl_pair);
    case RCB_PRE: return 33;
    case RCB_POST: return 61;
    case RCB_STATUS: return 32;
    case RCB_DRIFT: return 4;
#elif defined(HOST_EP_INTX)
    case INTX_PROFILE: return ARRAY_SIZE(ctl_pair);
    case INTX_BAD_READ: return 13;
    case INTX_BIT: return 13 * 16;
    case INTX_DROP: return 2;
#elif defined(HOST_COMMON_CLOCK)
    case CCC_PROFILE: return ARRAY_SIZE(ctl_pair);
#ifdef HOST_RETRAIN
    case ID_OK: return 6;
    case RL_TIMEOUT: return 10;
    case RL_PMU: case RL_BAD: return 2;
    case RL_IO: return 11;
    case RL_EP: return 32;
    case RL_DRIFT: return 64;
    case CCC_BIT: return 13 * 32 + 16;
#else
    case CCC_BIT: return 11 * 32 + 16;
#endif
    case CCC_DROP: return 4;
    case CCC_FOREIGN: return 32;
    case CCC_STUCK: return 1;
#endif
    case CTL_ERROR: return 27;
    case CTL_COMMAND: return 9;
    case CTL_POINTER: return 1;
    case CTL_CHANGE: return ARRAY_SIZE(ctl_pair);
    case CTL_ONES: return 3;
    case CTL_LANE: return 2 * ARRAY_SIZE(ctl_lane);
#endif
#ifdef HOST_L1SS
    case ID_OK: return 2;
    case EXT_ERROR: return BAR_CHECKS;
    case L1_COMMAND: return 6;
    case L1_HEADER: return ARRAY_SIZE(bad_root);
    case L1_CHANGE: return 6;
    case L1_POINTER: return 16;
#elif defined(HOST_EXTCAPS)
    case EXT_ERROR: return BAR_CHECKS;
    case EXT_COMMAND: return 9;
    case EXT_ID: return 2;
    case EXT_FIRST: case EXT_LONG: case EXT_POINTER: return 1;
    case EXT_BAD: return ARRAY_SIZE(bad_ext);
    case EXT_DRIFT: return 16;
#endif
#ifdef HOST_SELECTOR
    case SELECTOR_ERROR: return 7;
    case SELECTOR_DRIFT: case SELECTOR_POINTER: return 2;
    case SELECTOR_COMMAND: return 9;
#ifdef HOST_ROM
    case ROM_BAD_LOW: return 11;
    case ROM_BAD_PIN: return 2;
#ifdef HOST_ROM_SIZE
    case ROM_ORIGINAL: return 2;
    case ROM_MASK: return 13;
    case ROM_STUCK: return 1;
    case ROM_AFTER: return 7;
    case ROM_CHANGE: return 3;
#endif
#elif defined(HOST_EXTCFG)
    case EXTCFG_ID: case EXTCFG_MIRROR: return 2;
#endif
#ifdef HOST_PAGE
    case PAGE_RESET: case PAGE_DROP: return 2;
    case PAGE_READ: case PAGE_DRIFT: return 14;
    case PAGE_FOREIGN: return 3;
#endif
#endif
#endif
    default: return 1;
    }
}
static u32 id_read(void *p)
{
    assert(mapped == 8 && claims == 7 && reset_high && start_count && !stop_count);
#ifdef HOST_L1SS
    if ((uintptr_t)p >= (uintptr_t)(bridge_page + 0x100 / 4) &&
        (uintptr_t)p < (uintptr_t)(bridge_page + 0x700 / 4))
        return l1_read(true, (u32 *)p - bridge_page);
#endif
#ifdef HOST_RETRAIN
    if (rl_polling) return rl_read(p);
#endif
    u32 word;
#ifdef HOST_CHIPID
#ifdef HOST_OOBR
#ifdef HOST_COREINFO
    if (core_page) {
        for (unsigned i = 0; i < ARRAY_SIZE(chip_token); i++) {
            if (p != chip_token + i) continue;
#ifdef IFACE_BASE
            if (router_loads >= PAIR_LOADS) {
                assert(i == IFACE_BASE / 4 + (router_loads - PAIR_LOADS) / 2);
                return router_read();
            }
#endif
            assert(i == 2 * (router_loads / 4) + router_loads % 2);
            return router_read();
        }
    }
    if (core_page && id_case == CORE_ROUTE && router_loads == position && !injected) {
        injected = true;
        return ~0U;
    }
#endif
#ifdef HOST_OOBR_CORES
    if (router_switches) {
        for (unsigned i = 0; i < ARRAY_SIZE(chip_token); i++) {
            if (p != chip_token + i) continue;
            unsigned j = router_loads < 2 ? 0 : router_loads - 2;
            assert(4 * i == (router_loads < 2 ? 0 : 0x140 + 0x80 * (j / 4) + 4 * (j % 2)));
            return router_read();
        }
    }
#else
    if (p == chip_token && router_switches) return router_read();
#endif
    if (id_case == OOBR_ROUTE && router_loads == position && !injected) {
        injected = true;
        return ~0U;
    }
#endif
    if (p == chip_token) return chip_read();
#ifdef HOST_EROM
    if (p == chip_token + 0xfc / 4) return erom_read();
    if (id_case == EROM_ROUTE && erom_loads == position && !injected) {
        injected = true;
        return ~0U;
    }
#endif
    if (id_case == CHIP_ROUTE && chip_loads && !injected) {
        injected = true;
        return ~0U;
    }
#endif
    for (unsigned i = 0; i < ARRAY_SIZE(cfg_word); i++) {
        if (p != cfg_word + i) continue;
        static const u32 unavailable[] = {~0U, 0, 0xffff0001, 0x1234ffff};
        assert(id_writes == 6 && !id_undos);
#ifdef HOST_PCIE_CTL
        if (id_transactions == CFG_READS) return ctl_read(p, 4);
#endif
#ifdef HOST_L1SS
        if (id_transactions == CFG_READS) return l1_read(false, i);
#elif defined(HOST_EXTCAPS)
        if (id_transactions == CFG_READS) return ext_read(i);
#endif
#ifdef HOST_SELECTOR
        if (id_transactions == CFG_READS) return selector_read(i);
#endif
#ifdef HOST_BARS
        if (id_transactions == CFG_READS) return bar_read(i);
#elif defined(HOST_ASSIGN)
#ifdef HOST_CHIPID
#ifdef HOST_OOBR
        if (chip_idle_reads == 29 && (id_case == ID_OK || id_case >= OOBR_RECHECK))
            return router_config(i);
#endif
        if (id_transactions == CFG_READS) return chip_config(i);
#else
        if (id_transactions == CFG_READS) return assign_read(i);
#endif
#endif
        assert(id_transactions < CFG_READS);
#ifdef HOST_INVENTORY
        /* Skip the CIS pointer and expansion ROM. */
        static const unsigned order[] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 13};
#ifdef HOST_CAPS
        static const u32 reset[] = {0x444414e4, 0x00100000, 0x02800003, 0,
                                   4, 0, 4, 0, 12, 0, [11] = 0x439814e4, [13] = 0x48};
        unsigned index = id_transactions % (CFG_READS / 2);
        if (index < ARRAY_SIZE(order)) {
            assert(i == order[index]);
            word = reset[i];
        } else {
            assert(4*i == cap_order[index-12]);
            word = cap_words[index-12];
        }
#else
        static const u32 header[] = {0x444414e4, 0x00100000, 0x02800003, 0,
                                    0x12340004, 1, 0x5678000c, 2, 0x90000000, 0,
                                    [11] = 0xaabb14e4, [13] = 0x40};
        assert(i == order[id_transactions % ARRAY_SIZE(order)]);
        word = header[i];
#endif
#else
        static const u32 header[] = {0x444414e4, 0x00100000, 0x02800001, 0};
        assert(i == id_transactions % 4);
        word = header[i];
#endif
        assert(id_reads == 150 + 32 * id_transactions);
        assert(id_guards == 10 + 2 * id_transactions);
        id_transactions++;
        assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
        if (id_case == ID_EMPTY) return unavailable[position-1];
#ifdef HOST_CAPS
        if (id_case == CAPS_RESET && index == position + 3) return word ^ 4;
        if (id_case == CAPS_BAD && index == 12) {
            static const u32 bad[] = {0, 0x80ff, 0x3c01, 0x4101, 0xff01, 0x101};
            return bad[position-1];
        }
        if (id_case == CAPS_LOOP && index == 14) return (cap_order[position-1] << 8) | 1;
#ifdef HOST_PCIE_CTL
        if (id_case == CTL_POINTER && index == 14) return 0x0038b009;
#endif
#ifdef HOST_EXTCAPS
        if (id_case == EXT_POINTER && index == 14) return 0x00388009;
#endif
#ifdef HOST_SELECTOR
        if (id_case == SELECTOR_POINTER && index == 14)
            return position == 1 ? 0x00388009 : 0x00388809;
#endif
#if defined(HOST_BARS) || defined(HOST_ASSIGN) || defined(HOST_SELECTOR) || defined(HOST_EXTCAPS) || defined(HOST_PCIE_CTL)
        /* Stable list that differs only in the final capability word. */
        if (id_case == CAPS_LONG && index == 15) return word ^ 0x10000;
#else
        if (id_case == CAPS_LONG && index == 23) return 0xf809;
#endif
        if (id_case == CAPS_DRIFT && id_transactions == CFG_READS / 2 + 13) {
            static const u32 drift[] = {0x00010001, 0x0001a001, 0x00018005};
            return drift[position-1];
        }
#endif
#ifdef HOST_INVENTORY
        if (id_case == INVENTORY_BAD_FIELD) {
            static const unsigned field[] = {1, 1, 2, 3, 13, 13, 13, 13, 13};
            static const u32 bad[] = {0, 0x100008, 0x02800001, 1, 0, 0x3c, 0x42, 0xff, 0x140};
            if (i == field[position-1]) return bad[position-1];
        }
#endif
#ifdef HOST_HEADER
        if (id_case == HEADER_READ_ERROR && id_transactions == position) return ~0U;
        if (id_case == HEADER_BAD_FIELD) {
            static const unsigned field[] = {0, 1, 1, 1, 2, 3, 3};
            static const u32 bad[] = {0x444514e4, 1, 2, 4, 0x02000001, 0x10000, 0x800000};
            if (i == field[position-1]) return bad[position-1];
        }
        if (id_case == HEADER_DRIFT && id_transactions == CFG_READS / 2 + position)
            return word ^ (i == 1 || i >= 16 ? 0x10000U : 1U);
#endif
        return word;
    }
    if (p == apb + 0x54 || p == apb + 0x74) word = 1;
    else if (p == apb + 0x2e8) word = 0;
    else if (p == apb + 0x2c8) word = 0x11;
#ifdef HOST_DECODE
    else if (p == bridge_page + 1) word = decode_bridge_read();
#else
    else if (p == bridge_page + 1) word = 0x100000;
#endif
    else if (p == bridge_page + 3) word = 0x10000;
    else if (p == bridge_page + 6) word = id_bus;
    else if (p == bridge_page + 15) word = 0x1ff;
#ifdef HOST_RETRAIN
    else if (p == bridge_page + 32) {
        word = (0x30110000 ^ ccc_root) | rl_status;
        if (rl_settled && id_case == RL_DRIFT && id_guards == 11 + 2 * (CFG_READS + 38))
            word ^= BIT((position - 1) % 32);
    }
#elif defined(HOST_COMMON_CLOCK)
    else if (p == bridge_page + 32) word = 0x30110000 ^ ccc_root;
#else
    else if (p == bridge_page + 32) word = 0x30110000;
#endif
#if defined(HOST_PCI_READ) && !defined(HOST_PME)
    else if (p == bridge_page + 64) {
        assert(core_reads == CORE_READS && core_checks == CORE_CHECKS);
        assert(!size_reads && !size_checks);
        size_reads++;
        size_checks++;
        word = id_case == SIZE_HEADER ? bad_ext_header[position - 1] : DBI_HEADER;
    }
#endif
#ifdef HOST_LAYOUT
    else if (layout_read(p, &word)) { /* Local bridge and regions 1 and 2. */ }
#endif
    else if (p == outbound_page + 129 || p == outbound_page + 257) word = 0;
    else {
        unsigned i;
        for (i = 0; i < ARRAY_SIZE(id_fields); i++) if (p == outbound_page + i) break;
        assert(i < ARRAY_SIZE(id_fields));
        word = id_fields[i];
    }
    id_reads++;
    return id_case == ID_READ && id_reads == position ? ~0U : word;
}
static void id_write(u32 v, void *p)
{
    static const unsigned sequence[] = {7, 2, 4, 5, 0, 1};
    assert(mapped == 8 && claims == 7 && reset_high && start_count && !stop_count);
#ifdef HOST_ROM_SIZE
    if (p == cfg_word + 0x30 / 4) {
        assert(id_transactions == CFG_READS && id_writes == 6 && !id_undos && selector_reads == 7);
        assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
        assert(id_reads == 150 + 32 * (CFG_READS + 7) && id_guards == 10 + 2 * (CFG_READS + 7));
        assert(rom_writes < 2 && mask_read == (rom_writes == 1));
        assert(v == (rom_writes ? 0U : 0xfffff800U));
        rom_writes++;
        if (!v) rom_reg = id_case == ROM_STUCK ? 0xffff8000U : 0;
#ifdef HOST_ROM_ZERO
        else rom_reg = 0;
#else
        else rom_reg = 0xffff8000U;
#endif
        return;
    }
#endif
#ifdef HOST_CHIPID
    if (p == cfg_word + 0x80 / 4) {
#ifdef HOST_OOBR
        if (chip_switches == 2) {
            router_select(v);
            return;
        }
#endif
        chip_select(v);
        return;
    }
#elif defined(HOST_PAGE)
    if (p == cfg_word + 0x80 / 4) {
        page_write(v);
        return;
    }
#endif
#if defined(HOST_BARS) || defined(HOST_ASSIGN)
    for (unsigned i = 4; i <= 9; i++) {
        if (p == cfg_word + i) {
#ifdef HOST_ASSIGN
            assign_write(i, v);
#else
            bar_write(i, v);
#endif
            return;
        }
    }
#endif
#ifdef HOST_LAYOUT
    if (layout_write(p, v)) return;
#endif
    unsigned index = 7;
    u32 *field = &id_bus;
    if (p != bridge_page + 6) {
        for (index = 0; index < ARRAY_SIZE(id_fields); index++)
            if (p == outbound_page + index) break;
        assert(index < ARRAY_SIZE(id_fields));
        field = &id_fields[index];
    }
    assert(index == 1 || !id_fields[1]);
    bool undo = v == (index == 4 ? 0xfffU : 0U);
    if (undo) {
        assert(id_undos < id_writes && index == sequence[id_writes-1-id_undos]);
        id_undos++;
    } else {
        assert(!id_undos && id_writes < 6 && index == sequence[id_writes]);
        assert(v == (index == 7 ? 0x10100 : final_route[index]));
        id_writes++;
    }
    if (id_case != ID_DROP || position != id_writes + id_undos) *field = v;
}
static void id_result(int ret, bool uncertain)
{
    assert(start_count == 1 && stop_count == 1 && route_reads == 60 && route_guards == 4);
    assert(!reset_high && !enabled && raised == 1 && lowered == 1);
    assert(setup_count == 5 && undo_count == (uncertain ? 0 : 5));
    assert((!ret) == (id_case == ID_OK));
    if (id_case == ID_READ) assert(id_reads >= position);
    if (id_case == ID_PMU) assert(id_guards >= position);
#ifdef HOST_PAGE
    page_result();
#endif
#ifdef HOST_ROM_SIZE
    assert(rom_writes == 0 || rom_writes == 2);
    assert(mask_read == (rom_writes == 2));
#endif
    if (id_case == ID_DROP) assert(id_writes + id_undos >= position);
    if (id_case == ID_WRONG_ATU || id_case == ID_WRONG_LINK)
        assert(!id_reads && !id_writes && !id_transactions);
    if (!uncertain) {
        assert(!id_bus && id_undos == id_writes);
        for (unsigned i = 0; i < ARRAY_SIZE(id_fields); i++)
            assert(id_fields[i] == (i == 4 ? 0xfffU : 0U));
    }
#ifdef HOST_BARS
    bar_result();
#elif defined(HOST_ASSIGN)
#ifdef HOST_LAYOUT
#ifdef HOST_DECODE
#ifdef HOST_CHIPID
#ifdef HOST_OOBR
    router_result();
#endif
    chip_result();
#endif
    if (decode_result(uncertain)) return;
#endif
    layout_result(uncertain);
    if (id_case >= LAYOUT_FOREIGN) return;
#endif
    assign_result();
#endif
#ifdef HOST_RETRAIN
    if (id_case >= RL_TIMEOUT && id_case <= RL_DRIFT) {
        rl_result(uncertain);
        return;
    }
#endif
#ifdef HOST_COMMON_CLOCK
    if (id_case == ID_OK)
        assert(!ccc_root && !ccc_ep && ccc_writes == 4);
    if (id_case == CCC_PROFILE || id_case == CCC_BIT || id_case == CCC_DROP ||
        id_case == CCC_FOREIGN || id_case == CCC_STUCK) {
        assert(id_transactions == CFG_READS && id_writes == 6 && id_undos == 6);
        if (id_case == CCC_FOREIGN) {
            assert(ccc_writes == 2 && ccc_root == (0x40U ^ BIT(position - 1)));
            assert(uncertain == (position != 7));
        } else if (id_case == CCC_STUCK) {
            assert(uncertain && ccc_writes == 5 && ccc_root == 0x40 && !ccc_ep);
        } else {
            assert(!uncertain && !ccc_root);
            if (id_case == CCC_PROFILE) assert(!ccc_writes);
            if (id_case == CCC_BIT) {
                unsigned index = (position - 1 + (position > 48 ? 16 : 0)) / 32;
#ifdef HOST_RETRAIN
                static const unsigned count[] = {0, 0, 1, 3, 3, 4, 4};
#else
                static const unsigned count[] = {0, 0, 1, 3, 4, 4};
#endif
                assert(ctl_reads == 28 + index && ccc_writes == count[index/2]);
            }
            if (id_case == CCC_DROP) {
                assert(ccc_writes == (position < 3 ? position : position + 1));
                assert(ccc_ep == (position == 2 || position == 3 ? 0x40U : 0));
            }
        }
        return;
    }
#endif
    if (id_case == ID_OK || id_case >= ID_EMPTY) {
        unsigned expected = id_case == ID_OK ? CFG_READS : 1;
#ifdef HOST_HEADER
        if (id_case == HEADER_READ_ERROR) expected = position;
        if (id_case == HEADER_BAD_FIELD) {
            static const unsigned first_bad[] = {1, 2, 2, 2, 3, 4, 4};
            expected = first_bad[position-1];
        }
        if (id_case == HEADER_DRIFT) expected = CFG_READS / 2 + position;
#endif
#ifdef HOST_INVENTORY
        if (id_case == INVENTORY_BAD_FIELD) {
            static const unsigned first_bad[] = {2, 2, 3, 4, 12, 12, 12, 12, 12};
            expected = first_bad[position-1];
        }
#endif
#ifdef HOST_CAPS
        if (id_case == CAPS_RESET) expected = position + 4;
        if (id_case == CAPS_BAD) expected = 13;
        if (id_case == CAPS_LOOP) expected = 15;
        if (id_case == CAPS_LONG) expected = BAR_CHECKS ? CFG_READS : 24;
        if (id_case == CAPS_DRIFT) expected = CFG_READS / 2 + 13;
#endif
#ifdef HOST_BARS
        if (id_case >= BAR_DROP) expected = CFG_READS;
#elif defined(HOST_ASSIGN)
        if (id_case >= ASSIGN_DROP) expected = CFG_READS;
#endif
#ifdef HOST_PCIE_CTL
        unsigned extra = 0;
        if (id_case == CAPS_LONG) expected = 16;
        if (id_case == CTL_POINTER) expected = 15;
#ifdef HOST_RCB
        if (id_case == ID_OK || id_case == RCB_STATUS || id_case == RCB_POST ||
            id_case == RCB_PRE || id_case == RCB_PROFILE || id_case == RCB_DRIFT) {
            assert(rcb_writes == (id_case == ID_OK || id_case == RCB_STATUS ||
                                  id_case == RCB_POST || (id_case == RCB_DRIFT && position >= 3)));
            if (id_case == RCB_PRE) extra = position == 33 ? 29 : 28;
            if (id_case == RCB_STATUS) extra = 89;
            if (id_case == RCB_DRIFT) extra = position <= 2 ? 22 : 70 + 13 * (position - 3);
            if (id_case == RCB_PROFILE) extra = position == 4 ? 9 : 27;
            if (id_case == RCB_POST) extra = 29 + position;
            if (id_case == ID_OK) extra = 90;
        } else assert(!rcb_writes);
#elif defined(HOST_EP_INTX)
        if (id_case == ID_OK) extra = 40;
        if (id_case == INTX_DROP) extra = position == 1 ? 34 : 37;
        if (id_case == INTX_BAD_READ) extra = 27 + position;
        if (id_case == INTX_BIT) extra = 28 + (position - 1) / 16;
        if (id_case == INTX_PROFILE) extra = position == 4 ? 9 : 27;
        assert(intx_writes == (unsigned)(extra > 32) + (unsigned)(extra > 35));
        if (id_case == ID_OK) assert(!intx_command);
#elif defined(HOST_RETRAIN)
        if (id_case == ID_OK) extra = 41;
#elif defined(HOST_COMMON_CLOCK)
        if (id_case == ID_OK) extra = 39;
#else
        if (id_case == ID_OK) extra = BAR_CHECKS;
#endif
        if (id_case == CTL_ERROR) extra = position;
        if (id_case == CTL_COMMAND) extra = 13 * ((position - 1) / 3) + 1;
        if (id_case == CTL_CHANGE) extra = 14 + ctl_pair[position - 1];
        if (id_case == CTL_ONES) extra = 6 + (position - 1) * 3;
        if (id_case == CTL_LANE) extra = 13 * ((position - 1) / 6) + ctl_lane[(position - 1) % 6] + 1;
#ifdef HOST_PCI_READ
        unsigned dbi = 0;
        unsigned pm = 0;
        if (id_case == ID_OK) pm = PM_READS;
        if (id_case == PM_READ_ERROR) pm = position;
        if (id_case == PM_FIELD) pm = pm_guard[(position - 1) / 16];
        /* The final command read brackets even a changing PMCSR. */
        if (id_case == PM_DRIFT) pm = position <= 16 ? 15 : 20;
#ifdef HOST_PME
        if (id_case == PME_PROFILE) pm = 20;
        if (id_case == PME_DROP) pm = 20 + 10 * position;
        if (id_case == PME_EVENT) pm = 40;
        if (id_case == PME_POST) pm = 25 + 5 * ((position - 1) / 15);
        assert(pme_writes == (pm > 30 ? 2U : pm > 20));
        if (id_case == PME_EVENT) {
            assert(pm_state[0] == (position % 2 ? 0x8008U : 0x0008U));
            assert(pm_state[1] == (position % 2 ? 0x4108U : 0xc108U));
            assert(ret == -EAGAIN);
        }
        if (id_case == ID_OK) assert(pm_state[1] == 0x4108);
#else
        unsigned irq = 0;
        unsigned core = 0;
        unsigned sized = 0;
        unsigned retry = 0;
        if (id_case == ID_OK) retry = RETRY_READS;
#ifdef HOST_PCI_EXT
        bool ext_fault = id_case == EXT_BUS_EMPTY || id_case == EXT_BUS_ID || id_case == EXT_BUS_NEXT;
        unsigned nr = id_case == ID_OK ? EXT_HEADERS : ext_fault ? position : 0;
#ifdef HOST_PCI_VC
        unsigned vc = id_case == ID_OK ? VC_READS : 0;
        if (id_case == VC_EMPTY) vc = position;
        if (id_case == VC_DRIFT) vc = position * 2;
        if (id_case == VC_BAD_COUNT) vc = 2;
        assert(vc_reads == vc);
        if (vc) {
            nr = EXT_HEADERS;
            retry = RETRY_READS;
        }
#endif
        assert(ext_bus_reads == nr);
        assert(ext_bus_checks == (unsigned)(nr > 0) + (nr > 3) + (nr > 7) +
                                 (nr > 11) + (nr > 18) + (nr > 24));
        if (ext_fault) retry = RETRY_READS;
#endif
        if (id_case == RETRY_EMPTY) retry = position;
        if (id_case == RETRY_COMMAND) retry = retry_cmd[(position - 1) / 16];
        if (id_case == RETRY_DRIFT) retry = position <= 16 ? 9 : 10;
        assert(retry_reads == retry);
        if (retry) sized = SIZE_READS;
        if (id_case == SIZE_HEADER) sized = 1;
        if (id_case == SIZE_FAILURE || id_case == SIZE_CHANGE) sized = 1 + position;
        assert(size_reads == sized && size_checks == (unsigned)(sized != 0) + (sized > 1) + (sized > 4));
        if (sized) core = CORE_READS;
        if (id_case == CORE_ERROR || id_case == CORE_FIELD) core = position;
        if (id_case == CORE_POINTER) {
#ifdef HOST_ROOT_MSIX
            static const unsigned at[] = {4, 8, 14, 20, 26, 30, 35, 42};
#else
            static const unsigned at[] = {4, 8, 13, 19, 26, 30, 35, 42};
#endif
            core = at[position - 1];
        }
        assert(core_reads == core);
        if (core) irq = IRQ_READS;
        if (id_case == IRQ_EMPTY || id_case == IRQ_FIELD) irq = position;
        if (id_case == IRQ_FLAGS) {
            static const unsigned controls[] = {7, 16, 26, 35};
            irq = controls[(position - 1) / 16];
        }
        if (id_case == IRQ_DRIFT) irq = 24;
        if (id_case == IRQ_BAD_ROOT) irq = 5;
        assert(irq_reads == irq);
        if (irq) pm = PM_READS;
#endif
        assert(pm_reads == pm);
        if (pm) dbi = ROOT_READS;
        if (id_case == ROOT_VIEW) dbi = 25 + position;
        if (id_case == ROOT_ERROR) dbi = position;
        if (id_case == ROOT_DRIFT) dbi = 12 + position;
        if (id_case == ROOT_COMMAND) dbi = 12 * ((position - 1) / 3) + 1;
        if (id_case == ROOT_BAD) dbi = 1 + root_bad_slot[position - 1];
        if (dbi) extra = BAR_CHECKS;
        assert(dbi == root_reads);
        assert(pci_endpoint_reads == id_transactions + ctl_reads);
#endif
        if (extra) expected = CFG_READS;
        assert(ctl_reads == extra);
#endif
#ifdef HOST_L1SS
        if (id_case == CAPS_LONG) expected = 16;
        if (id_case == EXT_POINTER) expected = 15;
        if (l1_count()) expected = CFG_READS;
        assert(ext_reads == l1_count());
#elif defined(HOST_EXTCAPS)
        unsigned extra = 0;
        if (id_case == CAPS_LONG) expected = 16;
        if (id_case == EXT_POINTER) expected = 15;
        if (id_case == ID_OK) extra = BAR_CHECKS;
        if (id_case == EXT_ERROR) extra = position;
        if (id_case == EXT_COMMAND) extra = (position - 1) / 3 * 18 + 1;
        if (id_case == EXT_ID) extra = (position - 1) * 18 + 2;
        if (id_case == EXT_FIRST) extra = 3;
        if (id_case == EXT_BAD) extra = 4;
        if (id_case == EXT_LONG) extra = 18;
        if (id_case == EXT_DRIFT) extra = 20 + position;
        if (extra) expected = CFG_READS;
        assert(ext_reads == extra);
#endif
#ifdef HOST_SELECTOR
        unsigned extra = 0;
        if (id_case == CAPS_LONG) expected = 16;
        if (id_case == SELECTOR_POINTER) expected = 15;
        if (id_case == ID_OK) extra = 7;
        if (id_case == SELECTOR_ERROR) extra = position;
#ifdef HOST_ROM
        if (id_case == ROM_BAD_LOW) extra = 2;
        if (id_case == ROM_BAD_PIN) extra = 3;
#elif defined(HOST_EXTCFG)
        if (id_case == EXTCFG_ID) extra = 2 + 3 * (position - 1);
        if (id_case == EXTCFG_MIRROR) extra = 3 + 3 * (position - 1);
#endif
        if (id_case == SELECTOR_DRIFT) extra = position + 4;
        if (id_case == SELECTOR_COMMAND) extra = (position - 1) / 3 * 3 + 1;
#ifdef HOST_PAGE
        if (id_case >= PAGE_RESET) extra = 7;
#endif
#ifdef HOST_ROM_SIZE
        if (id_case == ROM_ORIGINAL) extra = 7;
        if (id_case == ID_OK || id_case == ROM_STUCK || id_case == ROM_MASK) extra = 14;
        if (id_case == ROM_CHANGE) extra = position == 1 ? 8 : 14;
        if (id_case == ROM_AFTER) extra = 7 + position;
        assert(rom_writes == (extra > 7 ? 2U : 0U));
#endif
        if (extra) expected = CFG_READS;
        assert(selector_reads == extra);
#endif
        assert(id_transactions == expected);
#ifdef HOST_PCIE_CTL
        expected += ctl_reads;
#ifdef HOST_RCB
        expected += rcb_writes;
#elif defined(HOST_EP_INTX)
        expected += intx_writes;
#elif defined(HOST_RETRAIN)
        if (id_case == ID_OK) expected += 6;
#elif defined(HOST_COMMON_CLOCK)
        if (id_case == ID_OK) expected += 5;
#endif
#ifdef HOST_PCI_READ
        expected += root_reads + pm_reads;
#ifdef HOST_PME
        expected += pme_writes;
#else
        expected += irq_reads + core_checks + size_checks + retry_reads;
#ifdef HOST_PCI_EXT
        expected += ext_bus_checks;
#ifdef HOST_PCI_VC
        expected += vc_reads;
#endif
#endif
#endif
#endif
#endif
#ifdef HOST_EXTCAPS
        expected += ext_reads;
#endif
#ifdef HOST_SELECTOR
        expected += selector_reads;
#endif
#ifdef HOST_PAGE
        /* Each recovery starts with a local check and a vendor ID read. */
        expected += page_reads + rechecks;
#endif
#ifdef HOST_BARS
        expected += bar_reads - bar_writes / 2;
#elif defined(HOST_ASSIGN)
        expected += assign_reads + assign_checks;
#endif
#ifndef HOST_LAYOUT
        unsigned link_reads = 0;
#if defined(HOST_PCI_READ) && !defined(HOST_PME)
        link_reads = core_reads + size_reads;
#ifdef HOST_PCI_EXT
        link_reads += ext_bus_reads;
#ifdef HOST_PCI_VC
        link_reads += vc_reads;
#endif
#endif
        if (id_case == ID_OK) assert(core_checks == CORE_CHECKS);
#endif
        assert(!uncertain && id_reads == 225 + 32 * (expected-1) + link_reads);
        assert(id_guards == 20 + 2 * (expected-1));
#endif
        assert(id_writes == 6 && id_undos == 6);
    }
    if (id_case == ID_DROP) {
        assert(uncertain == (position > 6));
        assert(id_transactions == (position > 6 ? CFG_READS : 0));
        if (position == 7) assert(id_fields[1] == BIT(31) && id_undos == 1);
    }
}
