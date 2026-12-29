#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the managed MAX77759 callbacks and TCPM policy guard against modeled state."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile


drivers = Path(sys.argv[1]) / "drivers"
client = (drivers / "soc/samsung/shiba-tcpm.c").read_text()
policy = (drivers / "usb/typec/tcpm/tcpm.c").read_text()
sleep = (drivers / "soc/samsung/shiba-ram-s2idle.c").read_text()


def function(text, name):
    return re.search(r"^(?:static )?(?:bool|int) " + name + r"\(.*?^\}", text, re.M | re.S)[0] + "\n"


source = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#define CONFIG_SHIBA_RAM_USB_MANAGED 1
#define TCPC_POWER_STATUS_VBUS_PRES 8
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
typedef unsigned char u8;
struct mutex { bool held; };
struct tcpci_data { int unused; };
static const int shiba_attach_saved[7];
struct device { void *data; };
#define dev_get_drvdata(dev) ((dev)->data)
"""
source += client[client.index("enum shiba_attach_phase {"):client.index("static int shiba_attach_init(")]
source += r"""
enum { INVALID_STATE, SNK_READY, TYPEC_PORT_SNK, TYPEC_SINK, TYPEC_DEVICE, PD_MSG_NONE };
struct tcpm_port {
    struct mutex lock;
    bool pd_event_lock, registered, attached, connected, partner, sink, vbus_present, vbus_source;
    bool pd_supported, pd_capable, explicit_contract, swap_pending, state_machine_running;
    bool state_machine_timer, vdm_state_machine_timer, enable_frs_timer, vdm_discovery_timer;
    int pd_events, state, port_type, pwr_role, data_role, vbus_status, delayed_state, queued_message;
    int wq;
};
static struct shiba_attach chip;
static struct tcpm_port port;
static bool masked, busy_on_flush;
static unsigned int drained, markers;
static struct device dev = { &chip };
#define shiba_ram_s2idle_active() true
#define tcpm_port_is_sink(p) ((p)->sink)
#define hrtimer_active(timer) (*(timer))
static void disable_irq(int irq) { assert(irq == 18 && !masked && !chip.lock.held); masked = true; }
static void enable_irq(int irq) { assert(irq == 18 && masked && !chip.lock.held); masked = false; }
static struct tcpm_port *tcpci_get_tcpm_port(struct tcpci *tcpc)
{
    assert(masked && tcpc == chip.tcpci && tcpc);
    return &port;
}
static void kthread_flush_worker(int wq)
{
    assert(masked && !chip.lock.held && !port.lock.held && wq == 7);
    if (busy_on_flush) port.state_machine_timer = true;
    drained++;
}
static void mutex_lock(struct mutex *lock)
{
    assert(masked && !chip.lock.held && !port.lock.held);
    lock->held = true;
}
static void mutex_unlock(struct mutex *lock)
{
    assert(lock->held && !port.pd_event_lock);
    lock->held = false;
}
#define spin_lock_irqsave(p, f) do { assert(port->lock.held && !*(p)); *(p) = true; (f) = 1; } while (0)
#define spin_unlock_irqrestore(p, f) do { assert(*(p) && (f) == 1); *(p) = false; } while (0)
static void pr_info(const char *msg)
{
    assert(!port.lock.held && !chip.lock.held && !port.pd_event_lock);
    assert(!strcmp(msg, masked ? "shiba-ram-tcpm: managed alert paused\n" :
                                 "shiba-ram-tcpm: managed alert resumed\n"));
    markers++;
}
"""
source += function(policy, "shiba_tcpm_sink_idle")
source += function(client, "shiba_tcpm_suspend") + function(client, "shiba_tcpm_resume")
source += """
#define IS_ENABLED(x) 0
static unsigned long uptime;
#define ktime_get_boottime_seconds() uptime
"""
source += function(sleep, "ram_window_open")
source += "#undef CONFIG_SHIBA_RAM_USB_MANAGED\n"
source += function(sleep, "ram_window_open").replace("ram_window_open", "inherited_window")
source += r"""
#define REJECT(field, val) do { \
    __auto_type old = field; field = (val); \
    assert(shiba_tcpm_suspend(&dev) == -EBUSY); \
    assert(!masked && !chip.lock.held && !port.lock.held && !port.pd_event_lock && !markers); \
    field = old; \
} while (0)
int main(void)
{
    uptime = 44;
    assert(inherited_window() && ram_window_open());
    uptime = 45;
    assert(!inherited_window() && ram_window_open());
    uptime = 299;
    assert(ram_window_open());
    uptime = 300;
    assert(!ram_window_open());
    chip = (struct shiba_attach){ .irq = 18, .irq_enabled = true, .phase = ATTACH_MANAGING,
        .tcpci = (void *)&port, .initial_cc = 0x13, .cc = 0x13, .power = 0x0d, .have_sample = true };
    port = (struct tcpm_port){ .registered = true, .attached = true, .connected = true, .partner = true,
        .state = SNK_READY, .port_type = TYPEC_PORT_SNK, .pwr_role = TYPEC_SINK, .data_role = TYPEC_DEVICE,
        .sink = true, .vbus_present = true, .vbus_status = 1, .queued_message = PD_MSG_NONE, .wq = 7 };
    REJECT(chip.phase, ATTACH_ARMED);
    REJECT(chip.tcpci, NULL);
    REJECT(chip.stopping, true);
    REJECT(chip.irq_enabled, false);
    REJECT(chip.irq_faulted, true);
    REJECT(chip.io_errors, 1);
    REJECT(chip.have_sample, false);
    REJECT(chip.cc, 0x1c);
    REJECT(chip.power, 0x04);
    assert(!drained);
    REJECT(port.pd_events, 1);
    REJECT(port.registered, false);
    REJECT(port.attached, false);
    REJECT(port.connected, false);
    REJECT(port.partner, false);
    REJECT(port.state, INVALID_STATE);
    REJECT(port.port_type, -1);
    REJECT(port.pwr_role, -1);
    REJECT(port.data_role, -1);
    REJECT(port.sink, false);
    REJECT(port.vbus_present, false);
    REJECT(port.vbus_status, -EIO);
    REJECT(port.vbus_source, true);
    REJECT(port.pd_supported, true);
    REJECT(port.pd_capable, true);
    REJECT(port.explicit_contract, true);
    REJECT(port.swap_pending, true);
    REJECT(port.state_machine_running, true);
    REJECT(port.delayed_state, SNK_READY);
    REJECT(port.queued_message, -1);
    REJECT(port.vdm_state_machine_timer, true);
    REJECT(port.enable_frs_timer, true);
    REJECT(port.vdm_discovery_timer, true);
    REJECT(busy_on_flush, true);
    assert(port.state_machine_timer);
    port.state_machine_timer = false;
    for (unsigned int i = 1; i <= 5; i++) {
        unsigned int before = drained;
        assert(!shiba_tcpm_suspend(&dev) && masked && drained == before + 1);
        assert(!shiba_tcpm_resume(&dev) && !masked && markers == 2 * i);
    }
    return 0;
}
"""
with tempfile.TemporaryDirectory() as d:
    exe = Path(d) / "managed"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined", "-fno-sanitize-recover=all",
                    "-x", "c", "-", "-o", exe], input=source, text=True, check=True)
    subprocess.run([exe], timeout=3, check=True)
print("Managed TCPM idle, IRQ gating, worker drain, timers and five suspend cycles passed.")
