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
static unsigned link_waits, fail_wait, speed_updates;

static int pcie_wait_for_link_status(struct pci_dev *port, bool use_lt, bool active)
{
    assert(port == &root && use_lt && !active && link_waits < 2);
    return ++link_waits == fail_wait ? -ETIMEDOUT : 0;
}

static void pcie_update_link_speed(struct pci_bus *bus, unsigned reason)
{
    assert(bus == root.subordinate && reason == PCIE_LINK_RETRAIN && link_waits == 2);
    speed_updates++;
}

#include "pci-clock.h"

/* Derive ASPM support via set_pcie_port_type() from the captured link
 * capabilities. Slot clock status came from the live route and RCB tests.
 */
static void clock_case(unsigned ctl, unsigned timeout, unsigned denied)
{
    reset(15);
    struct pci_bus child = { .number = 1, .self = &root, .devices.next = &ep };
    struct pcie_link_state link = { .pdev = &root, .downstream = &ep };
    root.subordinate = &child;
    root.config[0x8c/4] = 0x00010000;
    root.writable[0x8c/4] = PCI_EXP_RTCTL_RRS_SVE;
    root.config[0x80/4] = 0x30110000 | ctl;
    ep.config[0xbc/4] = 0x10110000 | ctl;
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
    fail_wait = timeout;
    refuse = denied;
    pcie_aspm_cap_init(&link, 0);
    root.subordinate = NULL;
    if (ctl) {
        assert(!writes && !link_waits && !speed_updates);
        return;
    }
    unsigned n = 0;
    expect(n++, (struct transfer){&ep, 0xbc, 2, 0x40});
    expect(n++, (struct transfer){&root, 0x80, 2, 0x40});
    if (timeout != 1)
        expect(n++, (struct transfer){&root, 0x80, 2, denied == 2 ? 0x20 : 0x60});
    if (timeout) {
        expect(n++, (struct transfer){&ep, 0xbc, 2, 0});
        expect(n++, (struct transfer){&root, 0x80, 2, 0});
    }
    assert(link_waits == (timeout == 1 ? 1U : 2U));
    assert(speed_updates == (timeout != 1));
    assert(writes == n && errors == !!denied);
    assert(ep.config[0xbc/4] == (0x10110000U | (!timeout && denied != 1 ? 0x40 : 0)));
    assert(root.config[0x80/4] == (0x30110000U | (!timeout && denied != 2 ? 0x40 : 0)));
}

static void check_common_clock(void)
{
    clock_case(PCI_EXP_LNKCTL_CCC, 0, 0);
    for (unsigned timeout = 0; timeout <= 2; timeout++)
        clock_case(0, timeout, 0);
    for (unsigned denied = 1; denied <= 3; denied++)
        clock_case(0, 0, denied);
    puts("PCIe common clock passed two gates, initial, preconfigured, two timeout and three refusal cases.");
}
