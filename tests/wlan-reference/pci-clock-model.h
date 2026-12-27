// SPDX-License-Identifier: GPL-2.0-only
/* One root port with one single-function child. Model only common-clock
 * configuration. Link training and speed notifications stay in memory.
 */
#define BUG_ON(cond) assert(!(cond))
#define list_entry(ptr, type, member) (ptr)
#define list_for_each_entry(item, head, member) \
    for ((item) = (head)->next; (item); (item) = NULL)
#define PCIE_LINK_STATE_ASPM_ALL 0xff
#define PCIE_LINK_RETRAIN 1
/* CONFIG_PCIEPORTBUS is disabled in the release image. */
#define pcie_reset_lbms(port) ((void)(port))
struct pcie_link_state {
    struct pci_dev *pdev, *downstream;
    unsigned aspm_enabled, aspm_disable;
};
static bool aspm_disabled, aspm_force;
static unsigned link_waits, speed_updates;
static unsigned busy_ms[2], polls[2];
static unsigned long ticks;
static bool signal_lbms;

/* Feed the target wait loop a deterministic training interval for each
 * wait. One tick per millisecond, including across unsigned wraparound.
 */
static int link_status(struct pci_dev *port, int pos, u16 *value)
{
    unsigned i = link_waits - 1;

    assert(port == &root && pos == PCI_EXP_LNKSTA && i < 2);
    assert(writes == i + 2 && polls[i] < 1000);
    assert(!pcie_capability_read_word(port, pos, value));
    if (polls[i]++ < busy_ms[i])
        *value |= PCI_EXP_LNKSTA_LT;
    else if (signal_lbms && i == 1) {
        *value |= PCI_EXP_LNKSTA_LBMS;
        root.config[0x80/4] |= (u32)PCI_EXP_LNKSTA_LBMS << 16;
    }
    return 0;
}

#define jiffies ticks
#define msecs_to_jiffies(ms) (ms)
#define msleep(ms) do { assert((ms) == 1); ticks++; } while (0)
#define time_before(a, b) ((long)((a) - (b)) < 0)
#define pcie_capability_read_word link_status
#define pcie_wait_for_link_status poll_link
#include "pci-clock-wait.h"
#undef pcie_wait_for_link_status
#undef pcie_capability_read_word
#undef time_before
#undef msleep
#undef msecs_to_jiffies
#undef jiffies

static int pcie_wait_for_link_status(struct pci_dev *port, bool use_lt, bool active)
{
    assert(port == &root && use_lt && !active && link_waits < 2);
    link_waits++;
    return poll_link(port, use_lt, active);
}

static void pcie_update_link_speed(struct pci_bus *bus, unsigned reason)
{
    assert(bus == root.subordinate && reason == PCIE_LINK_RETRAIN && link_waits == 2);
    speed_updates++;
}

#define __init
enum { POLICY_DEFAULT };
static int aspm_policy;
static unsigned passed_gate;
#include "pci-clock.h"
#undef __init

/* pcie_no_aspm() and the boot parameter take different paths. */
static void check_link_gate(void)
{
    assert(!aspm_disabled && !aspm_force && aspm_support_enabled);
    test_link_gate(&root);
    assert(passed_gate == 1);
    pcie_no_aspm();
    test_link_gate(&root);
    assert(aspm_disabled && aspm_support_enabled && passed_gate == 2);

    aspm_disabled = false;
    assert(pcie_aspm_disable("off") == 1);
    test_link_gate(&root);
    assert(aspm_disabled && !aspm_support_enabled && passed_gate == 2);
    assert(!writes && !link_waits && !speed_updates);
    aspm_disabled = false;
    aspm_support_enabled = true;
    passed_gate = 0;
}

struct clock_pair {
    u16 endpoint, port;
};

/* Derive ASPM support via set_pcie_port_type() from the captured link
 * capabilities. Slot clock status came from the live route and RCB tests.
 */
static void clock_case(struct clock_pair initial, unsigned before, unsigned after,
                       unsigned denied, bool lbms)
{
    reset(15);
    struct pci_bus child = { .number = 1, .self = &root, .devices.next = &ep };
    struct pcie_link_state link = { .pdev = &root, .downstream = &ep };
    root.subordinate = &child;
    root.config[0x8c/4] = 0x00010000;
    root.writable[0x8c/4] = PCI_EXP_RTCTL_RRS_SVE;
    root.config[0x80/4] = 0x30110000 | initial.port;
    ep.config[0xbc/4] = 0x10110000 | initial.endpoint;
    root.writable[0x80/4] = PCI_EXP_LNKCTL_CCC;
    ep.writable[0xbc/4] |= PCI_EXP_LNKCTL_CCC;
    set_pcie_port_type(&root);
    set_pcie_port_type(&ep);
    assert(writes == 1 && root.config[0x8c/4] == 0x00010010);
    expect(0, (struct transfer){&root, 0x8c, 2, 0x10});
    writes = 0;
    assert(root.aspm_l1_support && ep.aspm_l1_support);
    assert(!root.aspm_l0s_support && !ep.aspm_l0s_support);
    assert(!pcie_aspm_sanity_check(&root));
    link_waits = speed_updates = 0;
    check_link_gate();
    /* No common-clock access when L1 is unavailable at one end or
     * the endpoint fails the PCIe sanity check.
     */
    ep.aspm_l1_support = false;
    pcie_aspm_cap_init(&link, 0);
    ep.aspm_l1_support = true;
    ep.config[0xb0/4] &= ~PCI_EXP_DEVCAP_RBER;
    int blacklist = !!pcie_aspm_sanity_check(&root);
    assert(blacklist);
    pcie_aspm_cap_init(&link, blacklist);
    assert(!writes && !link_waits && !speed_updates);
    ep.config[0xb0/4] |= PCI_EXP_DEVCAP_RBER;
    link = (struct pcie_link_state){ .pdev = &root, .downstream = &ep };
    assert(PCIE_LINK_RETRAIN_TIMEOUT_MS == 1000);
    unsigned timeout = before >= 1000 ? 1 : after >= 1000 ? 2 : 0;
    busy_ms[0] = before;
    busy_ms[1] = after;
    signal_lbms = lbms;
    polls[0] = polls[1] = 0;
    ticks = 0UL - 500;
    refuse = denied;
    pcie_aspm_cap_init(&link, 0);
    root.subordinate = NULL;
    if (initial.port && initial.endpoint) {
        assert(!polls[0] && !polls[1]);
        assert(!writes && !link_waits && !speed_updates);
        return;
    }
    unsigned n = 0;
    expect(n++, (struct transfer){&ep, 0xbc, 2, 0x40});
    expect(n++, (struct transfer){&root, 0x80, 2, 0x40});
    if (timeout != 1) {
        unsigned request = PCI_EXP_LNKCTL_RL | (denied == 2 ? initial.port : PCI_EXP_LNKCTL_CCC);
        expect(n++, (struct transfer){&root, 0x80, 2, request});
    }
    if (timeout) {
        expect(n++, (struct transfer){&ep, 0xbc, 2, initial.endpoint});
        expect(n++, (struct transfer){&root, 0x80, 2, initial.port});
    }
    assert(link_waits == (timeout == 1 ? 1U : 2U));
    assert(polls[0] == (timeout == 1 ? 1000 : before + 1));
    assert(polls[1] == (timeout == 1 ? 0 : timeout == 2 ? 1000 : after + 1));
    assert(ticks + 500 == polls[0] + polls[1] - link_waits + !!timeout);
    assert(speed_updates == (timeout != 1));
    assert(writes == n && errors == !!denied);
    /* On timeout the last two writes are restores, either of which
     * can itself be refused. Each run refuses at most one write.
     */
    bool ep_set = initial.endpoint || (timeout ? denied == n - 1 : denied != 1);
    bool root_set = initial.port || (timeout ? denied == n : denied != 2);
    assert(ep.config[0xbc/4] == (0x10110000U | (ep_set ? 0x40 : 0)));
    assert(root.config[0x80/4] == ((lbms ? 0x70110000U : 0x30110000U) |
                                   (root_set ? 0x40 : 0)));
}

static void check_common_clock(void)
{
    const u16 ccc = PCI_EXP_LNKCTL_CCC;
    const struct clock_pair initial[] = { {0, 0}, {ccc, 0}, {0, ccc} };

    clock_case((struct clock_pair){ccc, ccc}, 0, 0, 0, false);
    for (unsigned i = 0; i < ARRAY_SIZE(initial); i++) {
        for (unsigned denied = 0; denied <= 3; denied++)
            clock_case(initial[i], 0, 0, denied, false);
        for (unsigned denied = 0; denied <= 4; denied++)
            clock_case(initial[i], 1000, 0, denied, false);
        for (unsigned denied = 0; denied <= 5; denied++)
            clock_case(initial[i], 0, 1000, denied, false);
    }
    clock_case(initial[0], 999, 999, 0, true);
    clock_case(initial[0], 0, 0, 0, true);
    puts("PCIe common clock passed global and capability gates and 48 cases including partial setup, wait deadlines, LBMS and refused restores.");
}
