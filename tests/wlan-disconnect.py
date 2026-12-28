#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile the USB observer's disconnect helper against a synthetic event queue."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

PATCH = Path(__file__).resolve().parents[1] / "pkgs/bcm4398/shiba-disconnect-complete.patch"
STUB = r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>

enum { NL80211_IFTYPE_STATION = 1, EVENT_DISCONNECTED, EVENT_ROAMED };
struct cfg80211_event {
    struct cfg80211_event *list;
    int type;
    struct { const char *ie; size_t ie_len; int reason; bool locally_generated; } dc;
};
struct wireless_dev {
    bool wiphy, connected, event_lock;
    int iftype;
    void *conn, *netdev;
    struct { struct { int ssid_len; } client; } u;
    struct cfg80211_event *event_list;
};
static struct wireless_dev dev;
static struct cfg80211_event *expected;
static int notified, freed;

#define lockdep_assert_wiphy(lock) assert(lock)
#define spin_lock_irqsave(lock, flags) do { \
    assert((lock) == &dev.event_lock && !*(lock)); *(lock) = true; (flags) = 42; \
} while (0)
#define spin_unlock_irqrestore(lock, flags) do { \
    assert((lock) == &dev.event_lock && *(lock) && (flags) == 42); *(lock) = false; \
} while (0)
#define list_first_entry_or_null(head, type, field) (assert(dev.event_lock), *(head))
static void list_del(struct cfg80211_event **link)
{
    assert(dev.event_lock && expected && dev.event_list == expected);
    assert(link == &expected->list);
    dev.event_list = *link;
}
static void __cfg80211_disconnected(void *netdev, const char *ie, size_t len,
                                    int reason, bool from_ap)
{
    assert(dev.wiphy && !dev.event_lock && expected && !notified && !freed);
    assert(netdev == dev.netdev && dev.event_list == expected->list);
    assert(ie == expected->dc.ie && len == expected->dc.ie_len);
    assert(reason == expected->dc.reason && !from_ap);
    dev.connected = false;
    dev.u.client.ssid_len = 0;
    notified++;
}
static void kfree(struct cfg80211_event *ev)
{
    assert(!dev.event_lock && ev == expected && notified == 1 && !freed);
    freed++;
}
"""
MAIN = r"""
static void check(bool consume)
{
    struct cfg80211_event *head = dev.event_list;
    struct cfg80211_event *next = head ? head->list : NULL;
    bool connected = dev.connected;
    int len = dev.u.client.ssid_len;

    expected = consume ? head : NULL;
    notified = freed = 0;
    assert(shiba_complete_disconnect(&dev) == consume);
    assert(!dev.event_lock && notified == consume && freed == consume);
    assert(dev.event_list == (consume ? next : head));
    assert(consume || !head || head->list == next);
    assert(dev.connected == (consume ? false : connected));
    assert(dev.u.client.ssid_len == (consume ? 0 : len));
}

int main(void)
{
    struct cfg80211_event second = { NULL, EVENT_DISCONNECTED, { NULL, 0, 8, true } };
    struct cfg80211_event first = { &second, EVENT_ROAMED, { "abc", 3, 3, true } };
    dev.wiphy = dev.connected = true;
    dev.iftype = NL80211_IFTYPE_STATION;
    dev.netdev = &dev;
    dev.u.client.ssid_len = 4;
    check(false); /* empty */
    dev.event_list = &first;
    check(false); /* never skip a roam to reach a later disconnect */
    first.type = EVENT_DISCONNECTED;
    first.dc.locally_generated = false;
    check(false);
    first.dc.locally_generated = true;
    dev.iftype = 0;
    check(false);
    dev.iftype = NL80211_IFTYPE_STATION;
    dev.conn = &dev;
    check(false);
    dev.conn = NULL;
    dev.connected = false;
    check(false);
    dev.connected = true;
    dev.u.client.ssid_len = 0;
    check(false);
    dev.u.client.ssid_len = 4;
    check(true);  /* consume only the first event */
    check(false); /* the disconnected station leaves the second queued */
    dev.connected = true;
    dev.u.client.ssid_len = 4;
    check(true);  /* single event with no IE */
    check(false);
    return 0;
}
"""


class Disconnect(unittest.TestCase):
    def test_queued_disconnect(self):
        added = "\n".join(line[1:] for line in PATCH.read_text().splitlines()
                          if line.startswith("+") and not line.startswith("+++"))
        start = added.index("static bool shiba_complete_disconnect(")
        body = added[start:added.index("\n}", start) + 2]
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "disconnect"
            subprocess.run(shlex.split(os.environ.get("CC", "cc")) +
                           ["-std=c11", "-Wall", "-Wextra", "-Werror", "-x", "c", "-o", exe, "-"],
                           input=STUB + body + MAIN, check=True, text=True)
            subprocess.run([exe], check=True)


if __name__ == "__main__":
    unittest.main()
