// SPDX-License-Identifier: GPL-2.0-only
/* Workstation model for the powered sequence. The endpoint has no mapping. */
enum train_case {
    TRAIN_L0, TRAIN_FIRST, TRAIN_POLLS, TRAIN_TIME, TRAIN_SLOW_STOP, TRAIN_LONG, TRAIN_PRE,
    TRAIN_DBI, TRAIN_BUS, TRAIN_STATE, TRAIN_START_DROP, TRAIN_START_IO,
    TRAIN_POLL_IO, TRAIN_DSTATE, TRAIN_PMU, TRAIN_PIN, TRAIN_RESET,
    TRAIN_STOP_PMU, TRAIN_STOP_DROP, TRAIN_STOP_IO, TRAIN_STOP_BUSY, TRAIN_STOP_D3, TRAIN_STOP_FLAP,
    TRAIN_PRE_BLIP, TRAIN_PRE_D3, TRAIN_PRE_TIMEOUT, TRAIN_PRE_LOST,
    TRAIN_END
};
static enum train_case train_case;
#ifdef HOST_ROUTE
#else
static unsigned train_cases(void)
{
    switch (train_case) {
    case TRAIN_DBI: case TRAIN_BUS: return 28;
    case TRAIN_STATE: return 4;
    case TRAIN_POLL_IO: case TRAIN_DSTATE: case TRAIN_PMU: case TRAIN_START_IO: return 6;
    case TRAIN_PIN: return 30;
    case TRAIN_STOP_IO: return 6;
    case TRAIN_PRE_BLIP: case TRAIN_PRE_D3: return 100;
    case TRAIN_PRE_LOST: return 12;
    default: return 1;
    }
}

#endif

static const unsigned setup_addr[] = {0x3bc, 0x3a0, 0x74, 0x3a8, 0x474};
static u32 setup_word[] = {0, 0, 0, 0x577, 0};
static unsigned setup_count, undo_count, bridge_count, idle_reads, start_count, stop_count;
static unsigned poll_count, stop_reads, stop_samples, train_guards, last_pin;
static unsigned restore_samples;
static u64 now_ns;
static bool enabled, train_checked, restoring;
#ifdef HOST_ROUTE
#include "route-model.h"
#endif
static u64 ktime_get_ns(void) { return now_ns; }

static int train_reset(int high)
{
    if (high) {
        assert(!raised++ && !reset_high && bridge_count == 14 && !setup_count && !start_count);
        reset_high = true;
    } else {
        if (train_case == TRAIN_RESET && lowered) {
            assert(!reset_high && !stop_count && !undo_count);
            return 0;
        }
        assert(raised && !lowered++ && reset_high && !undo_count && !stop_count);
        reset_high = false;
        if (train_case == TRAIN_RESET) return -EIO;
    }
    return 0;
}
static int train_guard(u32 word)
{
    assert(word == 0x401 && powered && low && !settle && latch == 0x400);
    assert(pin_step >= last_pin + (reset_high ? 5 : 4));
    last_pin = pin_step;
    if (start_count && !stop_count) {
        if (reset_high) {
#ifdef HOST_ROUTE
            if (route_waits) {
#ifdef HOST_ID
                if (route_reads == 60) {
#ifdef HOST_RETRAIN
                    if (rl_polling) {
                        if (rl_index == 2) return rl_guard();
                        /* Timeout exits without another endpoint access. */
                        assert(id_case == RL_TIMEOUT && (rl_index == 11 || !rl_index));
                        rl_polling = false;
                    }
#endif
                    id_guards++;
                    return id_case == ID_PMU && position == id_guards ? -EIO : 0;
                }
#endif
                route_guards++;
                if (route_case == ROUTE_PMU && position == route_guards) return -EIO;
            }
#endif
            train_guards++;
            if (train_case == TRAIN_PMU && position == train_guards) return -EIO;
        } else if (train_case == TRAIN_STOP_PMU) return -EIO;
    }
    return 0;
}
static void train_delay(unsigned min, unsigned max)
{
#ifdef HOST_RETRAIN
    if (rl_polling) {
        rl_delay(min, max);
        return;
    }
#endif
#ifdef HOST_ROUTE
    if (min == 100000) {
        assert(max == 101000 && enabled && reset_high && poll_count == 6 && !route_waits++);
        return;
    }
#ifdef HOST_LAYOUT
    if (route_reads == 60 && enabled) {
        assert(reset_high && min == 10 && max == 20);
        return;
    }
#endif
    if (route_waits && enabled) {
        assert(min == 10 && max == 20 && !route_gaps++ && route_reads == 30);
        return;
    }
#endif
    if (min == 15000) {
        assert(reset_high && !waits++ && max == 17000 && !setup_count);
    } else {
        assert(min == 10 && max == (enabled ? 12U : 20U));
    }
    now_ns += enabled && train_case == TRAIN_TIME ? 50000000U : min * 1000;
}
static void train_write(u32 v, void *p)
{
#ifdef HOST_ID
    if (enabled && reset_high && route_reads == 60) {
        id_write(v, p);
        return;
    }
#endif
    static const u32 target[] = {0x11, 2, 1, 0, 1};
    if (p == apb + 0x54) {
        assert(setup_count == 5 && !undo_count && waits == 1 && bridge_count == 28);
        if (v) {
            assert(reset_high && v == 1 && !enabled && !start_count++ && !stop_count);
            enabled = train_case != TRAIN_START_DROP;
            if (train_case == TRAIN_PIN) pin_fail = pin_step + position;
        } else {
            assert(!reset_high && lowered == 1 && start_count == 1 && !stop_count++);
            enabled = train_case == TRAIN_STOP_DROP;
        }
        return;
    }
    if (reset_high) {
        assert(waits == 1 && !start_count && setup_count < 5);
        unsigned i = setup_count++;
        assert(p == apb + setup_addr[i] && v == target[i]);
        setup_word[i] = i ? v : 1;
    } else {
        assert(!enabled && setup_count == 5 && undo_count < 5 && lowered);
        if (start_count) assert(stop_count == 1 && stop_samples >= 2);
        unsigned i = 4 - undo_count++;
        assert(p == apb + setup_addr[i] && v == (i == 3 ? 0x577U : 0U));
        setup_word[i] = v;
    }
}

static u32 train_read(void *p)
{
#ifdef HOST_WINDOWS
    if (in_window || p == bridge_page + 8) return window_read(p);
#endif
#ifdef HOST_ROUTE
#ifdef HOST_ID
    if (enabled && reset_high && route_reads == 60)
        return id_read(p);
#endif
    if (enabled && reset_high && route_waits)
        return route_read(p);
#endif
    static const unsigned dbi[] = {4, 0xc, 0x18, 0x3c, 0x300004, 0x300204, 0x300404};
    static const u32 values[] = {0x100000, 0x10000, 0, 0x1ff, 0, 0, 0};
    static const u32 changed[] = {0x100004, 0, 0x10100, 0x4001ff, BIT(31), BIT(31), BIT(31)};
    static const u32 path[] = {0, 1, 1, 2, 0xd, 0x11};
    if (p == apb + 0x54) {
        if (start_count && !stop_count && train_case == TRAIN_START_IO && position == train_guards)
            return ~0U;
        if (stop_count && !undo_count && train_case == TRAIN_STOP_IO && ++stop_reads == position)
            return ~0U;
        return enabled;
    }
    if (p == apb + 0x2e8 || p == apb + 0x2c8) {
        bool link = p == apb + 0x2c8;
        if (enabled) {
            assert(reset_high && !lowered && !stop_count && train_guards == poll_count + 1);
            if (!link) return train_case == TRAIN_DSTATE && position == train_guards;
            assert(poll_count < 4800);
            unsigned i = poll_count++;
            if (train_case == TRAIN_POLL_IO && position == poll_count) return ~0U;
            if (train_case == TRAIN_PRE_TIMEOUT) return 2;
            if (train_case == TRAIN_L0 || train_case >= TRAIN_DBI) assert(i < ARRAY_SIZE(path));
            if (train_case == TRAIN_POLLS || train_case == TRAIN_TIME) return 2;
            if (train_case == TRAIN_FIRST) return 0x11;
            if (train_case == TRAIN_LONG) return i < 20 ? i % 8 : 0x11;
            return path[i] | 0x8000;
        }
        if (stop_count && (train_case == TRAIN_PRE || train_case >= TRAIN_PRE_BLIP)) {
            if (!link) return train_case == TRAIN_PRE_D3 && stop_samples + 1 == position ? 3 : 0;
            if (restoring) {
                restore_samples++;
                return train_case == TRAIN_PRE_LOST && restore_samples == position ? 0 : 5;
            }
            stop_samples++;
            return train_case == TRAIN_PRE_BLIP && stop_samples == position ? 1 : 5;
        }
        if (stop_count && !restoring) {
            if (train_case == TRAIN_STOP_IO && ++stop_reads == position) return ~0U;
            if (!link && train_case == TRAIN_STOP_D3) return 0x803;
            if (link) {
                stop_samples++;
                if (train_case == TRAIN_STOP_BUSY) return 0x11;
                if (train_case == TRAIN_STOP_FLAP) return stop_samples % 2 ? 0x81 : 0x80;
                if (train_case == TRAIN_SLOW_STOP && (stop_samples == 1 || stop_samples == 3))
                    return 1;
            }
        }
        if (link && !start_count && bridge_count && !(bridge_count % 7) &&
            bridge_count / 7 > idle_reads) {
            if (++idle_reads == position && train_case == TRAIN_STATE) return 2;
        }
        return 0;
    }
    for (unsigned i = 0; i < ARRAY_SIZE(setup_addr); i++) {
        if (p != apb + setup_addr[i]) continue;
        assert(!enabled && (!start_count || stop_count));
        if (stop_count) restoring = true;
        return setup_word[i];
    }
    assert(!start_count && bridge_count < 28 && reset_high == (bridge_count >= 14));
    assert(setup_count == (reset_high ? 5U : 0U));
    unsigned i = bridge_count++ % ARRAY_SIZE(dbi);
    assert(p == (i < 4 ? bridge_page + dbi[i]/4 : outbound_page + (dbi[i]-0x300000)/4));
    if (position == bridge_count && train_case == TRAIN_DBI) return ~0U;
    if (position == bridge_count && train_case == TRAIN_BUS) return changed[i];
    return values[i];
}

static void train_result(int ret, bool uncertain)
{
    assert(!train_checked && !reset_high && lowered == raised);
    train_checked = true;
#ifdef HOST_WINDOWS
    assert(!in_window && !uncertain);
    if (route_case >= WINDOW_IO) {
        unsigned fail = route_case == WINDOW_IO ? position :
                        route_case == WINDOW_DRIFT ? 18 + position :
                        (position-1)/2 * 18 + (position%2 ? 6 : 13);
        assert(ret < 0 && window_reads == fail);
        assert(raised == (fail > 36) && setup_count == 5 * raised && undo_count == setup_count);
        assert(start_count == (fail > 72) && stop_count == start_count);
        return;
    }
    if (!ret) assert(window_reads == 108);
#endif
#ifdef HOST_ID
    id_result(ret, uncertain);
    return;
#endif
    bool refused = train_case == TRAIN_BUS || train_case == TRAIN_DBI || train_case == TRAIN_STATE;
    bool blocked = train_case >= TRAIN_STOP_PMU;
    assert(uncertain == blocked && start_count == !refused);
    assert(stop_count == (!refused && train_case != TRAIN_STOP_PMU));
#ifdef HOST_ROUTE
    assert((ret == 0) == (route_case < ROUTE_BAD_READ));
    assert(start_count == 1 && stop_count == 1 && route_waits == 1);
    if (route_case == ROUTE_BAD_READ) assert(position == route_reads);
    if (route_case == ROUTE_DRIFT) assert(41 + position == route_reads);
    if (route_case == ROUTE_PMU) assert(route_guards == position);
    if (route_case == ROUTE_SPEED) assert(route_reads == 12);
#else
    assert((ret == 0) == (train_case < TRAIN_DBI));
#endif
    if (refused) {
        assert(ret == -EBUSY);
        assert(raised == (position > (train_case == TRAIN_STATE ? 2U : 14U)));
    }
    assert(setup_count == 5 * raised);
    if (train_case == TRAIN_PRE_LOST) {
        assert(restore_samples == position && undo_count == (position - 1) / 2);
    } else {
        assert(undo_count == (blocked ? 0 : setup_count));
    }
    if (train_case == TRAIN_PRE) assert(stop_samples == 100 && restore_samples == 12);
    if (train_case == TRAIN_POLLS) assert(poll_count == 4800);
    if (train_case == TRAIN_TIME) assert(poll_count == 2);
    if (train_case == TRAIN_SLOW_STOP) assert(stop_samples == 5);
    if (train_case >= TRAIN_STOP_BUSY) assert(stop_samples == 100);
    if (train_case == TRAIN_PIN) assert(pin_step >= pin_fail);
}
static void train_cleanup(int ret)
{
    assert(train_checked && requests == 1 && latch == 0x400 && clears == 1);
    assert(!mapped && !claims && pmu.value == 0xc0);
    if (bit10_blocked) {
        assert(!strcmp(hold_order, "LXG") && !down_writes && !restore_writes);
    } else {
        assert(!strcmp(hold_order, "LXGgxl") && down_writes == 10 && restore_writes == 1);
        assert(!level && gate == 0x10140 && source == 7 && input == 4);
    }
#ifdef HOST_ID
    if (id_case != ID_OK) {
        assert(ret < 0 && !successes && errors && !reports);
        return;
    }
    assert(!ret && successes == 1 && !errors);
#ifdef HOST_CAPS
#if defined(HOST_BARS) || defined(HOST_ASSIGN) || defined(HOST_SELECTOR) || defined(HOST_EXTCAPS) || defined(HOST_PCIE_CTL)
#ifdef HOST_EROM2_CORES
    assert(reports == 104);
#elif defined(HOST_EROM2)
    assert(reports == 64);
#elif defined(HOST_EROM1)
    assert(reports == 75);
#elif defined(HOST_COREINFO)
    assert(reports == 40);
#elif defined(HOST_OOBR_CORES)
    assert(reports == 50);
#elif defined(HOST_OOBR)
    assert(reports == 38);
#elif defined(HOST_EROM)
    assert(reports == 36);
#elif defined(HOST_CHIPID)
    assert(reports == 35);
#elif defined(HOST_L1SS)
    assert(reports == 45);
#elif defined(HOST_EXTCAPS)
    assert(reports == 46);
#elif defined(HOST_PME)
    assert(reports == 36);
#elif defined(HOST_PCI_VC)
    assert(reports == 42);
#elif defined(HOST_PCI_EXT)
    assert(reports == 41);
#elif defined(HOST_PCI_READ)
    assert(reports == 40);
#elif defined(HOST_RCB) || defined(HOST_EP_INTX) || defined(HOST_COMMON_CLOCK)
    assert(reports == 32);
#elif defined(HOST_PCIE_CTL)
    assert(reports == 31);
#elif defined(HOST_DECODE)
    assert(reports == 32);
#elif defined(HOST_LAYOUT) || defined(HOST_PAGE) || defined(HOST_ROM_SIZE)
    assert(reports == 31);
#else
    assert(reports == 30);
#endif
    assert(!strcmp(info[5], "CFG0 01:00.0 id=444414e4 cmdstat=00100000 classrev=02800003 "
                            "misc=00000000 passes=2 reads=32 restored=1\n"));
#if defined(HOST_PAGE) || defined(HOST_CHIPID)
    assert(!strcmp(info[11], "CFG0 selector 80=18001000 88=00080080 passes=2 reads=7 writes=0 cmd=0\n"));
    assert(!strcmp(info[12], "CFG0 page 80=18001000/18000000/18001000 88=00080080 reads=14 writes=2 cmd=0 restored=1\n"));
#elif defined(HOST_ROM_SIZE)
    assert(!strcmp(info[11], "CFG0 rom 30=00000000 3c=00000100 passes=2 reads=7 writes=0 cmd=0\n"));
    assert(!strcmp(info[12], "CFG0 rom-size 30=00000000 mask="
#ifdef HOST_ROM_ZERO
                            "00000000"
#else
                            "ffff8000"
#endif
                            " restored=00000000 reads=8 writes=2 cmd=0\n"));
#elif defined(HOST_ROM)
    assert(!strcmp(info[11], "CFG0 rom 30=12345000 3c=005a04fe passes=2 reads=7 writes=0 cmd=0\n"));
#elif defined(HOST_EXTCFG)
    assert(!strcmp(info[11], "CFG0 extcfg 00=444414e4 100=18010001 passes=2 reads=7 writes=0 cmd=0\n"));
#elif defined(HOST_PCIE_CTL)
    assert(!strcmp(info[11], "CFG0 pcie-ctl 06=0010 3d=01 3c=00 passes=2 reads=27 writes=0 cmd=0\n"));
#if defined(HOST_RCB) || defined(HOST_EP_INTX) || defined(HOST_COMMON_CLOCK)
    assert(!strcmp(info[12], "CFG0 pcie b0=10008f82 b4=2c10 b8=0046f813 bc=0000 d0=0009081f d4=0000\n"));
#ifdef HOST_RETRAIN
    char expect[180];
    assert(rl_settled && rl_started && !rl_polling);
    bool observed = position != 2 && position != 6;
    assert(rl_polls == (position == 4 ? 3 : observed ? 2 : 1));
    snprintf(expect, sizeof(expect),
             "CFG0 retrain request=0060 polls=%u lt=%u lbms=%u link=%08x width=16 writes=5 restored=1 cmd=0\n",
             rl_polls, observed, position != 1,
             rl_gen3() ? 0x70130000 : position == 1 ? 0x30110000 : 0x70110000);
    assert(!strcmp(info[13], expect));
#elif defined(HOST_COMMON_CLOCK)
    assert(!strcmp(info[13], "CFG0 clock bc=0000/0040/0040/0000/0000 80=0000/0000/0040/0040/0000 width=16 writes=4 retrain=0 cmd=0\n"));
#elif defined(HOST_EP_INTX)
    assert(!strcmp(info[13], "CFG0 INTx 04=0000/0400/0000 06=0010 width=16 reads=13 writes=2 root=0 restored=1\n"));
#else
    assert(!strcmp(info[13], "CFG0 RCB bc=10110000/10110000 width=16 writes=1 repeat=59 cmd=0\n"));
#endif
#else
    assert(!strcmp(info[12], "CFG0 pcie b0=10008001 b4=20e0 b8=00000013 bc=0048 d0=00000800 d4=0400\n"));
#endif
#ifdef HOST_PCI_READ
    assert(!strcmp(info[13], "PCI read 00:00.0 id=a5a5144d classrev=00000001 type=01 cap=40 70=00420010 root=53 ep=69 writes=0 cmd=0\n"));
    assert(!strcmp(info[14], "PCI root 74=04108001 78=2040 7c=00736813 80=0000 94=00000800 98=0400\n"));
    assert(!strcmp(info[15], "PCI class view=06040001 lanes=7 passes=2 3e=0000 raw-after=00000001\n"));
#ifdef HOST_PME
    assert(!strcmp(info[16], "PCI PMCSR 44=0008/0008 4c=4108/4108 width=16 passes=2 writes=0 cmd=0\n"));
    assert(!strcmp(info[17], "CFG0 PME 44=0008/0008 4c=4008/4108 width=16 reads=20 writes=2 cmd=0 restored=1\n"));
#else
    assert(!strcmp(info[16], "PCI PMCSR 44=0008/0008 4c=8103/8103 width=16 passes=2 writes=0 cmd=0\n"));
#ifdef HOST_ROOT_MSIX
    assert(!strcmp(info[17], "PCI IRQ root 40=5001 50=80037011 52=8003 70=0010 reads=18 passes=2 writes=0 cmd=0\n"));
#else
    assert(!strcmp(info[17], "PCI IRQ root 40=5001 50=018a7005 52=018a 70=0010 reads=18 passes=2 writes=0 cmd=0\n"));
#endif
    assert(!strcmp(info[18], "PCI IRQ ep 48=5801 58=008a6805 5a=008a 68=ac09 ac=0010 reads=20 passes=2 writes=0 cmd=0\n"));
#ifdef HOST_ROOT_MSIX
    assert(!strcmp(info[19], "PCI core present=1/1 pm=40/48 msi=00/58 pcie=70/ac msix=50/00 reads=22/24 writes=0\n"));
    assert(!strcmp(info[20], "PCI size root100=00000000 ep100=13c10001 bytes=4096/4096 reads=4/3 writes=0\n"));
    assert(!strcmp(info[21], "PCI retry 8c=0019/0019 8e=0001/0001 cmd=0/0 width=16 reads=8/4 passes=2 writes=0\n"));
#else
    assert(!strcmp(info[19], "PCI core present=1/1 pm=40/48 msi=50/58 pcie=70/ac msix=00/00 reads=22/24 writes=0\n"));
    assert(!strcmp(info[20], "PCI size root100=14820001 ep100=13c10001 bytes=4096/4096 reads=4/3 writes=0\n"));
    assert(!strcmp(info[21], "PCI retry 8c=0000/0000 8e=0000/0000 cmd=0/0 width=16 reads=8/4 passes=2 writes=0\n"));
#ifdef HOST_PCI_EXT
    assert(!strcmp(info[22], "PCI ext aspm=off l1ss=160/240 rebar=000/220 dlf=170/000 reads=11/21 writes=0\n"));
#ifdef HOST_VC_SINGLE
    assert(!strcmp(info[23], "PCI VC 164=00000000 168=00000000 count=1 caps=00000001/00000000/00000000/00000000/00000000 passes=2 writes=0\n"));
#elif defined(HOST_PCI_VC)
    assert(!strcmp(info[23], "PCI VC 164=00000044 168=ff000002 count=5 caps=00000001/00000002/00000003/00000004/ff000005 passes=2 writes=0\n"));
#endif
#endif
#endif
#endif
#endif
#elif defined(HOST_L1SS)
    assert(!strcmp(info[11], "CFG0 extcaps 00=444414e4 count=8 passes=2 reads=21 writes=0 cmd=0\n"));
    assert(!strcmp(info[20], "DBI extcaps count=4 passes=2 reads=8 writes=0 cmd=0\n"));
    assert(!strcmp(info[23], position == 2 ? "DBI ext offset=154 word=16410015\n" :
                                           "DBI ext offset=154 word=1641001e\n"));
    assert(!strcmp(info[25], position == 2 ? "L1SS root absent\n" :
                   "L1SS root offset=154 cap=0001081f ctl1=00000000 ctl2=00000008 passes=2\n"));
    assert(!strcmp(info[26], "L1SS ep offset=240 cap=0002041e ctl1=00000400 ctl2=00000010 passes=2\n"));
#elif defined(HOST_EXTCAPS)
    assert(!strcmp(info[11], "CFG0 extcaps 00=444414e4 count=16 passes=2 reads=37 writes=0 cmd=0\n"));
    for (unsigned i = 0; i < 16; i++) {
        char expected[64];
        snprintf(expected, sizeof(expected), "CFG0 ext offset=%03x word=%08x\n",
                 ext_offset[i], ext_word(i));
        assert(!strcmp(info[12+i], expected));
    }
#elif defined(HOST_SELECTOR)
    assert(!strcmp(info[11], "CFG0 selector 80=18000000 88=005aa500 passes=2 reads=7 writes=0 cmd=0\n"));
#endif
#ifdef HOST_DECODE
#ifdef HOST_CHIPID
    unsigned first = 13;
#else
    unsigned first = 11;
#endif
    assert(!strcmp(info[first], "CFG0 assigned=60400004/60000004/6050000c upper=0 reads=120 writes=6 restored=6\n"));
    assert(!strcmp(info[first+1], "CFG0 layout=60506000 atu1=60000000/605fffff/60000000 enable=0/1/0 cmd=0/0 restored=1\n"));
    assert(!strcmp(info[first+2], "CFG0 decode ep=0/2/2/2/0 bridge=0/0/2/0/0 width=16 writes=4 restored=1\n"));
#ifdef HOST_EROM
    assert(!strcmp(info[16], "BAR0 chipid=60034398 addr=60400000 reads=1 writes=0 cfg_checks=14\n"));
#ifdef HOST_OOBR
    assert(!strcmp(info[17], "BAR0 erom2=18007118 addr=604000fc reads=2 writes=0 cfg_checks=6 stable=1\n"));
    assert(!strcmp(info[18], "CFG0 router 80=18001000/18006000/18001000 reads=30 writes=2 layout=2 restored=1\n"));
#ifdef HOST_OOBR_CORES
    assert(!strcmp(info[19], "BAR0 oobr=17b5214b cores=11 total=46 reads=2 writes=0 cfg_checks=9 stable=1\n"));
    for (unsigned i = 0; i < 11; i++) {
        char row[128];
        snprintf(row, sizeof(row), "BAR0 coreinfo=%08x iface=%08x id=%03x rev=17 interfaces=3 router=%03x\n",
                 0x11000 + i, 0x3000 + 8 * i, 0x800 + i, 0x140 + 0x80 * i);
        assert(!strcmp(info[20+i], row));
    }
    assert(!strcmp(info[31], "BAR0 router entries=11 last=644 reads=44 writes=0 cfg_checks=132 stable=1\n"));
#elif defined(HOST_COREINFO)
    assert(!strcmp(info[19], "BAR0 oobr=17b5214b cores=11 total=46 reads=2 writes=0 cfg_checks=9 stable=1\n"));
    assert(!strcmp(info[20], "CFG0 erom1 80=18001000/18007000/18001000 reads=30 writes=2 layout=3 restored=1\n"));
#ifdef HOST_EROM2
    assert(!strcmp(info[21], "BAR0 coreinfo=00000065 iface=0000227c id=865 rev=0 interfaces=2 reads=4 writes=0 cfg_checks=15 stable=1\n"));
    for (unsigned i = 0; i < 88; i += 4) {
        char row[128];
        snprintf(row, sizeof(row), "BAR0 iface-data %03x=%08x/%08x/%08x/%08x\n",
                 0x118 + 4 * i, iface_word(i), iface_word(i+1), iface_word(i+2), iface_word(i+3));
        assert(!strcmp(info[22+i/4], row));
    }
    assert(!strcmp(info[44], "BAR0 iface-data 278=00000058\n"));
    assert(!strcmp(info[45], "BAR0 interfaces words=89 last=278 reads=178 writes=0 cfg_checks=534 stable=1\n"));
#elif defined(HOST_EROM1)
    assert(!strcmp(info[21], "BAR0 coreinfo=00000065 iface=0000227c id=865 rev=0 interfaces=2 reads=4 writes=0 cfg_checks=15 stable=1\n"));
    for (unsigned i = 1; i < 35; i++) {
#ifdef HOST_EROM2_CORES
        if (i == 34) {
            assert(!strcmp(info[55], "BAR0 coreinfo=1820043b iface=00001430 id=43b rev=0 interfaces=1 offset=110\n"));
            continue;
        }
#endif
        char row[128];
        snprintf(row, sizeof(row), "BAR0 coreinfo=%08x iface=%08x id=%03x rev=33 interfaces=4 offset=%03x\n",
                 0x21000 + i, 0x4000 + 8 * i, 0x800 + i, 8 * i);
        assert(!strcmp(info[21+i], row));
    }
    assert(!strcmp(info[56], "BAR0 erom1 entries=35 last=114 reads=140 writes=0 cfg_checks=423 stable=1\n"));
#ifdef HOST_EROM2_CORES
    for (unsigned i = 0; i < 108; i += 4) {
        char row[128];
        snprintf(row, sizeof(row), "BAR0 iface-data %03x=%08x/%08x/%08x/%08x\n",
                 0x27c + 4 * i, i, i+1, i+2, i+3);
        assert(!strcmp(info[57+i/4], row));
    }
    assert(!strcmp(info[84], "BAR0 iface-data 42c=0000006c/0000006d/08000110/0000006f\n"));
    assert(!strcmp(info[85], "BAR0 interfaces words=112 last=438 reads=224 writes=0 cfg_checks=672 stable=1\n"));
#endif
#else
    assert(!strcmp(info[21], "BAR0 coreinfo=013a5017 iface=00003008 id=817 rev=165 interfaces=3 reads=4 writes=0 cfg_checks=15 stable=1\n"));
#endif
#else
    assert(!strcmp(info[19], "BAR0 oobr=00200013 cores=19 total=54 reads=2 writes=0 cfg_checks=9 stable=1\n"));
#endif
#else
    assert(!strcmp(info[17], "BAR0 erom2=18101078 addr=604000fc reads=2 writes=0 cfg_checks=6 stable=1\n"));
#endif
#elif defined(HOST_CHIPID)
    assert(!strcmp(info[16], "BAR0 chipid=1ab34398 addr=60400000 reads=1 writes=0 cfg_checks=14\n"));
#endif
#elif defined(HOST_LAYOUT)
    assert(!strcmp(info[11], "CFG0 assigned=60400004/60000004/6050000c upper=0 reads=88 writes=6 restored=6\n"));
    assert(!strcmp(info[12], "CFG0 layout=60506000 atu1=60000000/605fffff/60000000 enable=0/1/0 cmd=0/0 restored=1\n"));
#elif defined(HOST_ASSIGN)
    assert(!strcmp(info[11], "CFG0 assigned=60400004/60000004/6050000c upper=0 reads=80 writes=6 restored=6\n"));
#elif defined(HOST_BARS)
    assert(!strcmp(info[11], "CFG0 masks=ffff8004/ffffffff/ffe00004/000000ff/ff00000c/ffffffff "
                             "reads=37 writes=12 restored=6\n"));
#endif
#else
    assert(reports == 37);
    assert(!strcmp(info[5], "CFG0 01:00.0 id=444414e4 cmdstat=00100000 classrev=02800003 "
                            "misc=00000000 passes=2 reads=48 restored=1\n"));
#endif
    assert(!strcmp(info[6], "CFG0 bars=00000004/00000000/00000004/00000000/0000000c/00000000 "
                            "subsys=439814e4 cap=00000048\n"));
    for (unsigned i = 0; i < ARRAY_SIZE(cap_order); i++) {
        char expected[64];
        snprintf(expected, sizeof(expected), "CFG0 cap offset=%02x word=%08x\n", cap_order[i], cap_words[i]);
        assert(!strcmp(info[7+i], expected));
    }
#elif defined(HOST_INVENTORY)
    assert(reports == 25);
    assert(!strcmp(info[5], "CFG0 01:00.0 id=444414e4 cmdstat=00100000 classrev=02800003 "
                            "misc=00000000 passes=2 reads=24 restored=1\n"));
    assert(!strcmp(info[6], "CFG0 bars=12340004/00000001/5678000c/00000002/90000000/00000000 "
                            "subsys=aabb14e4 cap=00000040\n"));
#elif defined(HOST_HEADER)
    assert(reports == 24);
    assert(!strcmp(info[5], "CFG0 01:00.0 id=444414e4 cmdstat=00100000 classrev=02800001 "
                            "misc=00000000 passes=2 reads=8 restored=1\n"));
#else
    assert(reports == 24);
    assert(!strcmp(info[5], "CFG0 01:00.0 id=444414e4 reads=1 restored=1\n"));
#endif
    assert(strstr(info[reports-1], "isolation=000004c0"));
#elif defined(HOST_ROUTE)
    if (route_case >= ROUTE_BAD_READ) {
        assert(ret < 0 && !successes && errors && !reports);
        return;
    }
    assert(!ret && successes == 1 && !errors);
#ifdef HOST_WINDOWS
    assert(reports == 26);
    assert(!strcmp(info[5], "Route memory=60406000 pref=60516051 upper=00000001/00000002 "
                            "reset=2 released=2 link=2\n"));
    assert(!strcmp(info[6], "Route ATU1 ctrl=00000000/00000000 base=60000000/00000003 "
                            "limit=601fffff target=20000000/00000004\n"));
    assert(!strcmp(info[7], "Route ATU2 ctrl=00000004/00000000 base=60200000/00000005 "
                            "limit=602fffff target=30000000/00000006\n"));
#else
    assert(reports == 23);
#endif
    assert(route_reads == 60 && route_guards == 4 && route_gaps == 1);
    unsigned speed = route_case == ROUTE_GEN1 ? 1 : route_case == ROUTE_GEN2 ? 2 : 3;
    char expected[128];
    snprintf(expected, sizeof(expected), "Route link=101%u0000 buses=00000000 samples=2 wait_ms=100\n", speed);
    assert(!strcmp(info[3], expected));
    assert(!strcmp(info[4], "Route ATU0 ctrl=00000000/00000000 base=60000000/00000000 limit=60001fff target=01000000/00000000\n"));
    assert(strstr(info[reports-1], "isolation=000004c0"));
#else
    if (train_case >= TRAIN_DBI) {
        assert(ret < 0 && !successes && errors && !reports);
        if (train_case >= TRAIN_STOP_BUSY && train_case <= TRAIN_STOP_FLAP) {
            assert(!strcmp(messages[0], "LTSSM error=0 polls=6 last=11 stop=-110 checks=100\n"));
            assert(!strcmp(messages[1], "LTSSM changes=5 path=0001020d110000000000000000000000\n"));
            const char *stop = train_case == TRAIN_STOP_BUSY ? "first=011 last=011 transitions=0 quiet=0" :
                               train_case == TRAIN_STOP_D3 ? "first=300 last=300 transitions=0 quiet=0" :
                               "first=001 last=000 transitions=99 quiet=50";
            assert(strstr(messages[2], stop));
        }
        if (train_case == TRAIN_STOP_IO)
            assert(!!strstr(messages[2], "LTSSM stop first=") == (position > 3));
        return;
    }
    assert(!ret && successes == 1 && !errors && reports == 21);
    assert(!strcmp(info[1], "PERST levels=0/1/1/0 ltssm=0/1/0 checks=36 delay_us=15000-17000\n"));
    const char *result = train_case == TRAIN_POLLS ? "timeout polls=4800 last=02 changes=1 path=02000000" :
                         train_case == TRAIN_TIME ? "timeout polls=2 last=02 changes=1 path=02000000" :
                         train_case == TRAIN_FIRST ? "L0 polls=1 last=11 changes=1 path=11000000" :
                         train_case == TRAIN_LONG ? "L0 polls=21 last=11 changes=21 path=00010203040506070001020304050607" :
                         "L0 polls=6 last=11 changes=5 path=0001020d11000000";
    const char *stopped = train_case == TRAIN_SLOW_STOP ? " stop=5 parked=00\n" :
                          train_case == TRAIN_PRE ? " stop=100 parked=05\n" : " stop=2 parked=00\n";
    assert(strstr(info[2], result) && strstr(info[2], stopped));
    for (unsigned i = 3; i <= 15; i++)
        assert(strstr(info[i], train_case == TRAIN_PRE && i >= 10 ? "02c8=05\n" : "02c8=00\n"));
    assert(strstr(info[20], "isolation=000004c0"));
#endif
}
