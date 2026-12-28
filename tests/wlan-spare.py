#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the RAM Wi-Fi spare sheaf checks against synthetic slab metadata."""

import argparse
import os
from pathlib import Path
import resource
import shlex
import subprocess
import tempfile


MODEL = Path(__file__).resolve().with_name("wlan-reference") / "spare-model.c"


def check_hooks(slub):
    # Each swap removes and installs. Check transfers before the old spare
    # can escape to another CPU or be reordered by a bulk free.
    lines = [line.strip() for line in slub.splitlines() if line.strip()]
    check = "shiba_spare_check(s, pcs, false);"
    flush = "shiba_spare_check(s, pcs, true);"
    save = "shiba_spare_save(s, pcs);"
    swap = "swap(pcs->main, pcs->spare);"
    for i, line in enumerate(lines):
        if line == swap:
            assert lines[i-1] == check
        if line == swap or (line.startswith("pcs->spare = ") and line != "pcs->spare = NULL;"):
            assert lines[i+1] == save, line
        if line == "pcs->spare = NULL;":
            assert check in lines[i-3:i] or lines[i-1] == flush
        if line in ("barn_put_empty_sheaf(barn, pcs->spare);", "sheaf_flush_unused(s, pcs->spare);"):
            assert lines[i-1] == check
    assert lines.count(save) == 12 and lines.count(check) == 11 and lines.count(flush) == 1
    i = lines.index(flush)
    assert lines[i+1:i+4] == ["pcs->spare = NULL;", "local_unlock(&s->cpu_sheaves->lock);",
                             "sheaf_flush_unused(s, to_flush);"]


def prepare(kernel):
    slub = (kernel / "mm/slub.c").read_text()
    spare = (kernel / "mm/shiba-spare.h").read_text()
    assert '#include "shiba-spare.h"' in slub
    check_hooks(slub)
    # Exercise the production shadow layout, accessors, and counter reader.
    start = slub.index("struct slub_percpu_sheaves {")
    end = slub.index("\n};", start) + 3
    hooks = spare[:spare.index("static const struct proc_ops shiba_spare_ops")]
    return slub[start:end] + "\n" + hooks + "#endif\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, help="Shiba Linux source tree")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Werror",
             "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
             "-DCONFIG_SHIBA_RAM_WLAN_SPARE=1"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "production.h").write_text(prepare(args.kernel))
        binary = work / "spare"
        subprocess.run([*cc, *flags, "-I", work, MODEL, "-o", binary], check=True)
        subprocess.run([binary], check=True, timeout=15)


if __name__ == "__main__":
    main()
