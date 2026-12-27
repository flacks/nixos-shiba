#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the patched DHD DMA and teardown paths with host-side PCI stubs."""

import argparse
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile


PATCH = Path(__file__).resolve().parents[1] / "pkgs/bcm4398/shiba-packet-drain.patch"

SHIM = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef int atomic_t, spinlock_t, gfp_t, bcm_mem_link_t, hnddma_seg_map_t;
typedef long long atomic64_t;
typedef unsigned int uint32;
typedef unsigned long long dmaaddr_t, dma_addr_t;
typedef struct { bool pkttag, mmbus; } osl_pubinfo_t;
typedef struct osl_info osl_t;
enum { PCI_BUS, SI_BUS, SDIO_BUS, USB_BUS, SPI_BUS, RPC_BUS, OS_HANDLE_MAGIC };
enum { DMA_RXTX, DMA_TX, DMA_RX, GFP_KERNEL, GFP_ATOMIC };
#define atomic_read(p) (*(p))
#define atomic_set(p,n) (*(p) = (n))
#define atomic_add(n,p) (*(p) += (n))
#define atomic_sub(n,p) (*(p) -= (n))
#define atomic_inc(p) (++*(p))
#define atomic64_read atomic_read
#define atomic64_inc atomic_inc
#define atomic64_add atomic_add
#define atomic64_sub atomic_sub
#define FALSE false
#define TRUE true
#define ASSERT assert
#define ASSERT_NULL assert
#define CAN_SLEEP() true
#define kmalloc(n,f) ((void)(f), memset(malloc(n), 0xa5, (n)))
#define kfree free
#define spin_lock_init(p)
#define bcm_object_trace_init()
#define bcm_object_trace_deinit()
#define DMA_LOCK_INIT(p)
#define DMA_LOCK(p)
#define DMA_UNLOCK(p)
#define BCMFASTPATH(name) name
#define BCMDMA64OSL
#define PHYSADDRLOSET(a,n) ((a) = (n))
#define PHYSADDRHISET(a,n) ((a) |= (dmaaddr_t)(n) << 32)
#define PHYSADDRTOULONG(a,n) ((n) = (a))
#define OSL_PRINT(msg)
#define _printk printf
#define KERN_INFO ""
static int effective;
#define DHD_DMA_MAP_SINGLE(dev,va,n,d) (effective = (d), (va) ? 0x100000007ULL : 0ULL)
#define DHD_DMA_MAPPING_ERROR(dev,a) (!(a))
#define DHD_DMA_UNMAP_SINGLE(dev,a,n,d) (assert((a) == 0x100000007ULL), effective = (d))

typedef struct { unsigned skb_q, max_size; } pkt_pool_t;
typedef struct { int parent, thr_pid; } tsk_ctl_t;
typedef struct {
    struct { osl_t *osh; } pub;
    pkt_pool_t rx_pkt_pool;
    tsk_ctl_t rx_pktpool_thread;
    unsigned rx_napi_queue, rx_process_queue;
} dhd_info_t;
#define PROC_STOP_USING_BINARY_SEMA(t) ((t)->thr_pid = -1)
#define skb_queue_len(p) (*(p))
#define skb_queue_purge(p) (*(p) = 0)
#define DHD_PRINT(msg)
#define DHD_ERROR(msg)
"""

CASES = r"""
int main(void) {
    osl_t *a = osl_attach(NULL, PCI_BUS, false);
    dhd_info_t d = { {a}, {1024, 1024}, {1, 1}, 2, 3 };
    a->cmn->pktalloced = -7;
    dmaaddr_t tx = osl_dma_map(a, a, 512, DMA_TX, NULL, NULL);
    assert(effective == DMA_TX);
    dmaaddr_t rx = osl_dma_map(a, a, 2048, DMA_RX, NULL, NULL);
    assert(effective == DMA_RXTX);
    osl_dma_unmap(a, tx, 512, DMA_TX);
    assert(effective == DMA_TX);
    osl_dma_unmap(a, rx, 2048, DMA_RX);
    assert(effective == DMA_RXTX);
    dhd_rx_pktpool_deinit(&d);
    assert(!d.rx_pkt_pool.skb_q && d.rx_pktpool_thread.thr_pid < 0);
    osl_detach(a);

    a = osl_attach(NULL, PCI_BUS, false);
    assert(!osl_dma_map(a, NULL, 512, DMA_TX, NULL, NULL));
    tx = osl_dma_map(a, a, 128, DMA_TX, NULL, NULL);
    rx = osl_dma_map(a, a, 256, DMA_RX, NULL, NULL);
    osl_dma_unmap(a, tx, 127, DMA_TX);
    osl_dma_unmap(a, rx, 257, DMA_RXTX);
    osl_dma_map(a, a, 64, DMA_TX, NULL, NULL);
    osl_detach(a);
    osl_detach(osl_attach(NULL, PCI_BUS, false));
}
"""


def extract(path, begin, end):
    text = path.read_text()
    start = text.index(begin)
    return text[start:text.index(end, start)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", nargs="?", type=Path, default=os.getenv("BCM4398_SOURCE"),
                        help="unpatched bcm4398 directory or pinned source archive root")
    source = parser.parse_args().driver
    if not source:
        parser.error("provide the pinned source path or set BCM4398_SOURCE")
    if not (source / "linux_osl.c").exists():
        source = source / "private/google-modules/wlan/bcm4398"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "include").mkdir()
        for name in ("include/linux_osl.h", "linux_osl_priv.h", "linux_osl.c", "dhd_linux_rx.c"):
            shutil.copyfile(source / name, work / name)
        subprocess.run(["patch", "-s", "-p1", "--batch", "--forward", "--fuzz=0",
                        "-i", PATCH], cwd=work, check=True)
        osl = work / "linux_osl.c"
        code = SHIM + extract(work / "linux_osl_priv.h", "struct osl_cmn_info {",
                              "#endif /* _LINUX_OSL_PRIV_H_")
        code += extract(osl, "#ifdef SHARED_OSL_CMN\nosl_t *", "/* APIs to set/get")
        code += extract(osl, "dmaaddr_t\nBCMFASTPATH(osl_dma_map)", "/* OSL function for CPU relax")
        code += extract(work / "dhd_linux_rx.c", "void\ndhd_rx_pktpool_deinit", "#endif /* RX_PKT_POOL")
        cc = shlex.split(os.getenv("HOSTCC", "cc"))
        exe = work / "drain"
        subprocess.run([*cc, "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-UNDEBUG", "-x", "c", "-", "-o", exe],
                       input=code + CASES, text=True, check=True)
        out = subprocess.check_output([exe], text=True, timeout=10)
    expected = "".join(
        f"shiba wlan: packet drain refs=1 packets={packets} pool={pool} pending={pending} "
        f"maps={maps} unmaps={unmaps} tx_bytes={tx} bidir_bytes={rx} errors={errors}\n"
        for packets, pool, pending, maps, unmaps, tx, rx, errors in
        [(-7, 1024, 5, 2, 2, 0, 0, 0), (0, 0, 0, 3, 2, 65, -1, 1), (0, 0, 0, 0, 0, 0, 0, 0)])
    if out != expected:
        raise SystemExit("unexpected packet drain reports or extra output")
    print("DHD packet drain accounting passed on three host attachments")


if __name__ == "__main__":
    main()
