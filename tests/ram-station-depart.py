#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the RAM-only departure recorder and the vendor disconnect wait."""

import os
from pathlib import Path
import re
import resource
import shlex
import subprocess
import sys
import tempfile


PATCH = Path(__file__).resolve().parents[1] / "pkgs/bcm4398/shiba-ram-depart.patch"

MODEL = r"""
#include <arpa/inet.h>
#include <assert.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <stdatomic.h>

typedef unsigned long long u64;
typedef unsigned int u32;
typedef unsigned char uint8;
struct net_device { int unused; };
struct bcm_cfg80211 { bool waiting; };
static struct net_device sta, other;
static struct bcm_cfg80211 cfg;
static int ticks, force;
static bool inject;
static atomic_ullong stamp = 5000000000ULL;

#define CONFIG_SHIBA_RAM_WLAN_INTERLEAVE 1
#define WLC_E_SET_SSID 0
#define WLC_E_STATUS_SUCCESS 0
#define WLC_E_DEAUTH 5
#define WLC_E_DEAUTH_IND 6
#define WLC_E_DISASSOC_IND 12
#define WLC_E_LINK 16
#define DEFINE_SPINLOCK(name) pthread_mutex_t name = PTHREAD_MUTEX_INITIALIZER
#define spin_lock_irqsave(lock, flags) do { flags = 1; assert(!pthread_mutex_lock(lock)); } while (0)
#define spin_unlock_irqrestore(lock, flags) assert(flags && !pthread_mutex_unlock(lock))
#define ktime_get_boottime_ns() (1000 * atomic_fetch_add(&stamp, 1))
#define KERN_INFO ""
#define _printk printf

/* Keep the real wait loop. Replace its callbacks and simulate event delivery. */
#define WAIT_FOR_DISCONNECT_MAX 20
#define DISCONNECTING 1
#define CONNECTING 2
#define CONNECTED 3
#define wl_get_drv_status(c, state, d) ((state) == DISCONNECTING && (c)->waiting)
#define wl_clr_drv_status(c, state, d) do { if (state == DISCONNECTING) (c)->waiting = false; } while (0)
#define WL_DBG(msg) ((void)0)
#define WL_INFORM_MEM(msg) ((void)0)
#define CLR_TS(c, field) ((void)0)
#define CFG80211_CONNECT_RESULT(...) assert(0)
#define CFG80211_DISCONNECTED(...) (++force)
static void tick(int ms);
#define OSL_SLEEP tick
struct wl_security { int auth_assoc_res_status; };
typedef struct { u32 status, reason; } wl_event_msg_t;
typedef struct {
    u32 status, reason, link_action;
    struct net_device *ndev;
    const wl_event_msg_t *event_msg;
} wl_assoc_status_t;
typedef int wl_assoc_state_t;
#define wl_read_prof(cfg, dev, field) ((void)(cfg), (void)(dev), NULL)
#define wl_set_link_action(state, up) ((state) && !(up))
#define ntoh32 ntohl
#include "recorder.h"

/* Exercise the actual SET_SSID completion handler and raw FW hook.
 * A processed status/reason can differ from the original wire fields.
 */
static void set_ssid(struct net_device *ndev, u32 status)
{
    const wl_event_msg_t msg = { .status = htonl(status), .reason = 0 };
    wl_assoc_status_t parsed = { .ndev = ndev, .status = status, .event_msg = &msg };
    wl_assoc_status_t *as = &parsed;
    const u32 event = WLC_E_SET_SSID;

    wl_cfg80211_handle_set_ssid_complete(&cfg, as, &msg, 1);
    assert(as->link_action == !!status);
    if (as->link_action) {
        as->status = as->reason = 99;
#include "fw.h"
    }
}

static void tick(int ms)
{
    assert(ms == 50);
    ticks++;
    if (inject) {
        shiba_depart_note(DEPART_FW, &sta, WLC_E_LINK, 0, 2, 0);
        cfg.waiting = false;
    }
}

static void *indication(void *dev)
{
    shiba_depart_note(DEPART_FW, dev, WLC_E_LINK, 0, 2, 0);
    return NULL;
}

static void begin(void)
{
    shiba_depart_note(DEPART_CALL, &sta, 0, 0, 0, 0);
}

static void returned(void)
{
    shiba_depart_note(DEPART_RET, &sta, 0, 0, 0, 0);
}

static void finish(void)
{
    shiba_depart_note(DEPART_DONE, &sta, 0, 0, 0, 0);
    shiba_depart_report();
}

int main(void)
{
    /* Firmware may run before the command thread returns. */
    begin(); indication(&sta); returned(); finish();
    for (inject = true; ; inject = false) {
        ticks = force = 0;
        cfg.waiting = true;
        begin(); returned();
        wl_cfg80211_wait_for_disconnection(&cfg, &sta);
        assert(!cfg.waiting && ticks == (inject ? 1 : 20) && force == !inject);
        finish();
        if (!inject)
            break;
    }
    begin(); returned();
    shiba_depart_note(DEPART_TIMEOUT, &sta, 0, 0, 0, 0);
    indication(&sta); finish();
    for (u32 i = 0; i < 3; i++) {
        u32 events[] = {WLC_E_DEAUTH, WLC_E_DEAUTH_IND, WLC_E_DISASSOC_IND};
        begin(); returned();
        shiba_depart_note(DEPART_FW, &sta, events[i], 0, ~0U, 0);
        finish();
    }
    /* None of these may be mistaken for one valid disconnect. */
    begin(); returned(); indication(&sta); indication(&sta); finish();
    begin(); returned(); indication(&other); finish();
    begin(); returned(); shiba_depart_note(DEPART_FW, &sta, 0, 0, 0, 0); finish();
    begin(); returned(); finish();
    begin(); shiba_depart_note(DEPART_RET, &sta, 0, 0, 0, -5); finish();
    begin(); returned(); indication(&sta); shiba_depart_report();
    begin(); begin(); returned(); indication(&sta); finish();
    begin(); returned(); indication(&sta);
    shiba_depart_note(DEPART_DONE, &sta, 0, 0, 0, 0);
    indication(&sta); shiba_depart_report();
    shiba_depart_report();
    /* Completion can precede, overlap or follow a local disconnect. */
    begin(); returned(); set_ssid(&sta, 1); finish();
    set_ssid(&sta, 0); begin(); returned(); indication(&sta); finish();
    begin(); set_ssid(&sta, 0); returned(); indication(&sta); finish();
    begin(); returned(); indication(&sta);
    shiba_depart_note(DEPART_DONE, &sta, 0, 0, 0, 0);
    set_ssid(&sta, 0); shiba_depart_report();
    set_ssid(&sta, 0); begin(); returned(); set_ssid(&sta, ~0U); finish();
    set_ssid(&sta, 0); begin(); returned(); set_ssid(&sta, 0); indication(&sta); finish();
    begin(); returned(); set_ssid(&other, 0); indication(&sta); finish();
    /* Race two writers. Completion follows both, and no prior state survives. */
    for (int i = 0; i < 32; i++) {
        pthread_t thread;
        begin();
        assert(!pthread_create(&thread, NULL, indication, &sta));
        returned();
        assert(!pthread_join(thread, NULL));
        finish();
    }
    return 0;
}
"""


def recorder(work):
    driver = (work / "wl_cfg80211.c").read_text()
    stop = (work / "dhd_linux.c").read_text().split("static ssize_t shiba_radio_stop(", 1)[1].split("\n}", 1)[0]
    assert stop.index("dhd_module_cleanup();") < stop.index("shiba_depart_report();") < stop.index('shiba_status("radio released")')
    disconnect = driver.split("\nwl_cfg80211_disconnect(", 1)[1].split("\n}", 1)[0]
    hooks = ["DEPART_CALL", "wldev_ioctl_set(dev, WLC_DISASSOC", "DEPART_RET",
             "wl_cfg80211_wait_for_disconnection(", "DEPART_DONE", "return err;"]
    assert [disconnect.index(h) for h in hooks] == sorted(disconnect.index(h) for h in hooks)
    down = driver.split("\nwl_handle_link_down(", 1)[1].split("\n}", 1)[0]
    assert down.index("wl_cfgvif_bssid_match_found(") < down.index("DEPART_FW") < down.index("CFG80211_DISCONNECTED(")
    start = driver.index("#ifndef CONFIG_SHIBA_RAM_WLAN_INTERLEAVE")
    end = driver.index("\n}", driver.index("static void wl_cfg80211_wait_for_disconnection(", start))
    fw = down[down.index("shiba_depart_note(DEPART_FW"):].split(";", 1)[0] + ";"
    (work / "fw.h").write_text(fw)
    join = driver.index("static void\nwl_cfg80211_handle_set_ssid_complete(")
    join_end = driver.index("\n}", join)
    return driver[start:end + 2] + "\n" + driver[join:join_end + 2]


def verify(lines):
    pattern = (r"shiba wlan: depart cycle=(\d+) joined_us=(\d+) call_us=(\d+) ret_us=(\d+) fw_us=(\d+) "
               r"timeout_us=(\d+) done_us=(\d+) print_us=(\d+) "
               r"event=(\d+) status=(\d+) reason=(\d+) rc=(-?\d+) bad=([01])")
    assert len(lines) == 55
    for i, line in enumerate(lines, 1):
        match = re.fullmatch(pattern, line)
        assert match, line
        cycle, joined, call, ret, fw, timeout, done, printed, event, status, reason, rc, bad = map(int, match.groups())
        assert cycle == i and bad == (8 <= i <= 16 or i in (22, 23)) and rc == (-5 if i == 12 else 0), line
        if bad:
            continue
        assert 5_000_000_000 <= call < ret < done < printed, line
        assert (ret < timeout < done) if i in (3, 4) else timeout == 0
        if i in (18, 21):
            assert 0 < joined < call
        elif i == 19:
            assert call < joined < ret
        elif i == 20:
            assert done < joined < printed
        else:
            assert joined == 0
        if i in (17, 21):
            assert ret < fw < done and event == reason == 0
            assert status == (1 if i == 17 else 2**32 - 1)
            continue
        assert status == 0
        if i == 3:
            assert fw == event == reason == 0
        else:
            assert call < fw < done and (fw < ret if i == 1 else True)
            if 5 <= i <= 7:
                assert event == (5, 6, 12)[i - 5] and reason == 2**32 - 1
            else:
                assert event == 16 and reason == 2


def main(driver):
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name in ("wl_cfg80211.c", "wl_cfg80211.h", "dhd_linux.c"):
            (work / name).write_bytes((driver / name).read_bytes())
        subprocess.run(["patch", "--batch", "--fuzz=0", "-p1"], cwd=work, check=True,
                       input=PATCH.read_bytes(), stdout=subprocess.DEVNULL)
        (work / "recorder.h").write_text(recorder(work))
        cc = shlex.split(os.environ.get("HOSTCC", "cc"))
        subprocess.run(cc + ["-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2", "-pthread",
                             "-Wno-unused-parameter",
                             "-fsanitize=undefined", "-fno-sanitize-recover=all", "-x", "c", "-", "-o", "model"],
                       cwd=work, input=MODEL, text=True, check=True)
        result = subprocess.run(["./model"], cwd=work, text=True, capture_output=True, timeout=5, check=True)
        assert not result.stderr
        verify(result.stdout.splitlines())
    print("RAM station departure passed SET_SSID, firmware, timeout, ordering and concurrent callback checks.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
