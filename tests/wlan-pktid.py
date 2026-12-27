#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the patched DHD packet-ID lifecycle on the host."""

import argparse
import os
from pathlib import Path
import shlex
import subprocess
import tempfile


PATCH = Path(__file__).resolve().parents[1] / "pkgs/bcm4398/shiba-pktid.patch"

SHIM = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
typedef uint64_t uint64;
typedef struct {
    void *pktid_ctrl_map, *pktid_rx_map, *pktid_tx_map;
    int active_tx_count;
} dhd_prot_t;
typedef struct { void *osh; dhd_prot_t *prot; int dhd_induce_error; } dhd_pub_t;
enum { DMA_RXTX, DMA_TX, DMA_RX, DHD_INDUCE_PKTID_INVALID_SAVE, DHD_INDUCE_PKTID_INVALID_FREE };
#define TRUE true
#define FALSE false
#define INLINE inline
#define BCMFASTPATH(name) name
#define BCMDMA64OSL
#define ASSERT assert
#define DHD_ERROR(msg)
#define DHD_INFO(msg)
#define DHD_PRINT(msg) do { if (0) printf msg; } while (0)
#define _printk printf
#define KERN_INFO ""
#define VMALLOC(osh,n) ((void)(osh), memset(malloc(n), 0xa5, (n)))
#define VMALLOCZ(osh,n) ((void)(osh), calloc(1, (n)))
#define VMFREE(osh,p,n) ((void)(n), free(p))
#define DHD_PKTID_LOCK_INIT(osh) calloc(1, sizeof(bool))
#define DHD_PKTID_LOCK_DEINIT(osh,p) free(p)
#define DHD_PKTID_LOCK(p,f) do { assert(!*(bool *)(p)); *(bool *)(p) = true; (f) = 1; } while (0)
#define DHD_PKTID_UNLOCK(p,f) do { assert((f) && *(bool *)(p)); *(bool *)(p) = false; } while (0)
#define OSL_ATOMIC_DEC(osh,p) (--*(p))
static int unmapped, released;
#define DMA_UNMAP(osh,pa,len,dir,p,h) ((void)(osh), ++unmapped)
#define dhd_prot_packet_free(dhd,p,type,tx) (++released)
"""

CASES = r"""
static dhd_prot_t prot;
static dhd_pub_t dev = { .prot = &prot };
static int packets[4];
static const dmaaddr_t addr = { .hiaddr = 2, .loaddr = 0x1800 };

static uint32 post(void *map, int index, int dir, dhd_pkttype_t type)
{
    uint32 id = dhd_pktid_map_alloc(&dev, map, packets + index, addr, 512, dir, NULL, NULL, type);
    assert(id);
    return id;
}

static void complete(void *map, uint32 id, void *packet, dhd_pkttype_t type, bool reserve)
{
    dmaaddr_t pa;
    uint32 len;
    void *h, *sec;
    assert(dhd_pktid_map_free(&dev, map, id, &pa, &len, &h, &sec, type, reserve) == packet);
    if (type != PKTTYPE_NO_CHECK) {
        assert(pa.hiaddr == addr.hiaddr && pa.loaddr == addr.loaddr && len == 512);
        assert(!h && !sec);
    }
}

static void cycle(void)
{
    void *tx = prot.pktid_tx_map = dhd_pktid_map_init(&dev, 3);
    void *rx = prot.pktid_rx_map = dhd_pktid_map_init(&dev, 3);
    void *ctrl = prot.pktid_ctrl_map = dhd_pktid_map_init(&dev, 3);
    /* Rollback before and after save. Only saved buffers count as posted. */
    uint32 id = dhd_pktid_map_reserve(&dev, tx, packets, PKTTYPE_DATA_TX);
    assert(id);
    complete(tx, id, packets, PKTTYPE_NO_CHECK, false);
    assert(id == dhd_pktid_map_reserve(&dev, tx, packets, PKTTYPE_DATA_TX));
    dhd_pktid_map_save(&dev, tx, packets, id, addr, 512, DMA_TX, NULL, NULL, PKTTYPE_DATA_TX);
    complete(tx, id, packets, PKTTYPE_NO_CHECK, false);
    assert(id == post(tx, 0, DMA_TX, PKTTYPE_DATA_TX));
    complete(tx, id, packets, PKTTYPE_DATA_TX, false);
    assert(id == post(tx, 1, DMA_TX, PKTTYPE_DATA_TX));
    prot.active_tx_count = 1;

    id = post(ctrl, 0, DMA_RX, PKTTYPE_IOCTL_RX);
    complete(ctrl, id, packets, PKTTYPE_IOCTL_RX, true);
    dhd_pktid_map_save(&dev, ctrl, packets + 2, id, addr, 512, DMA_RX, NULL, NULL, PKTTYPE_EVENT_RX);
    complete(ctrl, id, packets + 2, PKTTYPE_EVENT_RX, true);

    id = post(rx, 0, DMA_RX, PKTTYPE_DATA_RX);
    shiba_pktid_rx_batch(&dev, 1, 1);
    complete(rx, id, packets, PKTTYPE_DATA_RX, false);
    assert(id == post(rx, 3, DMA_RXTX, PKTTYPE_DATA_RX));
    shiba_pktid_rx_batch(&dev, 5, 1);
    unmapped = released = 0;
    dhd_pktid_map_fini(&dev, ctrl);
    assert(!unmapped && !released);
    dhd_pktid_map_reset(&dev, rx);
    assert(unmapped == 1 && released == 1);
    shiba_pktid_rx_batch(&dev, 3, 0);
    assert(id == post(rx, 3, DMA_RX, PKTTYPE_DATA_RX));
    shiba_pktid_rx_batch(&dev, 2, 1);
    dhd_pktid_map_fini(&dev, rx);
    assert(unmapped == 2 && released == 2);
    dhd_pktid_map_fini(&dev, tx);
    assert(unmapped == 3 && released == 3 && !prot.active_tx_count);
    memset(&prot, 0, sizeof(prot));
}

static void anomaly(int test)
{
    void *rx = prot.pktid_rx_map = dhd_pktid_map_init(&dev, 3);
    dhd_pktid_map_t *map = rx;
    uint32 id = post(rx, 0, DMA_RX, PKTTYPE_DATA_RX);
    dhd_pktid_item_t *record = &map->lockers[id];
    shiba_pktid_rx_batch(&dev, 1, 1);
    switch (test) {
    case 0: record->pa.loaddr++; break;
    case 1: record->pa.hiaddr++; break;
    case 2: record->pkt = packets + 1; break;
    case 3: record->len--; break;
    case 4: record->dir = DMA_RXTX; break;
    case 5:
        record->pkttype = PKTTYPE_EVENT_RX;
        complete(rx, id, packets, PKTTYPE_EVENT_RX, false);
        break;
    case 6:
        complete(rx, id, packets, PKTTYPE_DATA_RX, false);
        record->state = LOCKER_IS_RSVD;
        assert(id == post(rx, 1, DMA_RX, PKTTYPE_DATA_RX));
        shiba_pktid_rx_batch(&dev, 1, 1);
        break;
    case 7: map->keys[1] = map->keys[2]; break;
    case 8: shiba_pktid_rx_batch(&dev, 0, 1); break;
    }
    dhd_pktid_map_fini(&dev, rx);
}

int main(void)
{
    cycle();
    cycle();
    for (int i = 0; i < 9; i++)
        anomaly(i);
}
"""


def extract(text, begin, end):
    start = text.index(begin)
    return text[start:text.index(end, start)]


def model(source, work):
    msgbuf = work / "dhd_msgbuf.c"
    text = (source / msgbuf.name).read_text()
    # The earlier compat.patch changes the trailing locker array to a flexible array.
    msgbuf.write_text(text.replace(" lockers[0];", " lockers[];", 1))
    subprocess.run(["patch", "-s", "-p1", "--batch", "--forward", "--fuzz=0",
                    "-i", PATCH], cwd=work, check=True)
    text = msgbuf.read_text()
    dma = (source / "include/bcmdefs.h").read_text()
    return (SHIM
            + extract(dma, "typedef struct {\n\tuint32 loaddr;", "/* One physical DMA segment")
            + extract(text, "typedef enum dhd_pkttype", "/* Construct a packet id mapping")
            + extract(text, "typedef enum dhd_locker_state", "#define DHD_NATIVE_TO_PKTID_RESET_IOCTL")
            + extract(text, "static dhd_pktid_map_handle_t *\ndhd_pktid_map_init", "#ifdef DHD_DUMP_RXPKTIDMAP")
            + extract(text, "static void\ndhd_pktid_map_reset(", "#ifdef IOCTLRESP_USE_CONSTMEM")
            + extract(text, "static void\ndhd_pktid_map_fini(", "#ifdef IOCTLRESP_USE_CONSTMEM")
            + extract(text, "static INLINE uint32\ndhd_pktid_map_reserve", "#else /* ! DHD_PCIE_PKTID */")
            + CASES)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", nargs="?", type=Path, default=os.getenv("BCM4398_SOURCE"),
                        help="unpatched bcm4398 directory or pinned source archive root")
    source = parser.parse_args().driver
    if not source:
        parser.error("provide the pinned source path or set BCM4398_SOURCE")
    if not (source / "dhd_msgbuf.c").exists():
        source = source / "private/google-modules/wlan/bcm4398"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        exe = work / "pktid"
        cc = shlex.split(os.getenv("HOSTCC", "cc"))
        subprocess.run([*cc, "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-UNDEBUG", "-fsanitize=undefined",
                        "-fno-sanitize-recover=undefined", "-x", "c", "-", "-o", exe],
                       input=model(source, work), text=True, check=True)
        out = subprocess.check_output([exe], cwd=work, text=True, timeout=10)
    cycle = [("ctrl", 2, 2, 0, 0), ("rx", 3, 1, 2, 0), ("tx", 3, 2, 1, 0)]
    faults = [("rx", 1, 0, 1, 1)] * 5 + [
        ("rx", 1, 1, 0, 1), ("rx", 2, 1, 1, 1), ("rx", 1, 0, 1, 2), ("rx", 1, 0, 1, 1)]
    expected = []
    for counts in cycle * 2 + faults:
        name, posted, _, _, errors = counts
        if name == "rx":
            empty, tail = (0, 0) if errors else (3, 5)
            mapped = posted + empty + tail
            expected.append(f"shiba wlan: rx batch mapped={mapped} empty={empty} tail={tail}")
        expected.append("shiba wlan: pktid map=%s posted=%d returned=%d reclaimed=%d errors=%d" % counts)
    for i, (line, want) in enumerate(zip(out.splitlines(), expected, strict=True)):
        if line != want:
            raise SystemExit(f"unexpected packet-ID report {i + 1}, expected {want}")
    print("DHD packet-ID and RX batch accounting passed two lifetimes and nine anomaly checks")


if __name__ == "__main__":
    main()
