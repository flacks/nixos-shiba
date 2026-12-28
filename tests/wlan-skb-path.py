#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the USB kernel's skb allocator and path reader against host fixtures."""

import argparse
import os
from pathlib import Path
import re
import resource
import shlex
import subprocess
import tempfile


MODEL = Path(__file__).resolve().with_name("wlan-reference") / "skb-path-model.c"


def function(source, name):
    match = re.search(r"^static\s+(?:__\w+\s+)?void \*" + name +
                      r"\([^;]*?\n\{.*?\n\}", source, re.M | re.S)
    assert match, name
    return match[0]


def prepare(kernel):
    slub = (kernel / "mm/slub.c").read_text()
    skb = (kernel / "net/core/skbuff.c").read_text()
    api = (kernel / "include/linux/shiba_skb_path.h").read_text()
    paths = (kernel / "mm/shiba-skb-path.h").read_text()
    assert '#ifdef SHIBA_SKB_PATH\n#include "shiba-skb-path.h"' in slub
    assert "kmalloc_reserve(&size, gfp_mask, node, skb)" in skb
    start = slub.index("#ifdef SHIBA_SKB_PATH\nenum shiba_path {")
    stop = slub.index("\n};", slub.index("struct slab_alloc_context {")) + 3
    production = "\n".join([
        api, slub[start:stop],
        function(slub, "alloc_from_pcs"), function(slub, "slab_alloc_node"),
        function(slub, "__do_kmalloc_node"),
        paths[:paths.index("static const struct proc_ops")],
        function(skb, "kmalloc_reserve"),
    ])
    return re.sub(r"^#include <linux/.*>$", "", production, flags=re.M) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, help="Shiba Linux source tree")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Werror",
             "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
             "-DCONFIG_SHIBA_WLAN_FREEZER_TEST=1"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "production.h").write_text(prepare(args.kernel))
        binary = work / "skb-path"
        subprocess.run([*cc, *flags, "-I", work, MODEL, "-o", binary], check=True)
        subprocess.run([binary], check=True, timeout=15)


if __name__ == "__main__":
    main()
