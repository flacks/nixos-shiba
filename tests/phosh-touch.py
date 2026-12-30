#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Replay single-contact Goodix reports without accessing an input device."""
import os
from pathlib import Path
import struct
import subprocess
import tempfile


source = (Path(__file__).resolve().parents[1] / "tools/shiba-phosh-touch.sh").read_text()
for prefix in ("/sys/", "/dev/input/", "/proc/"):
    source = source.replace(prefix, "." + prefix)
source = source.replace("$EUID", "0").replace("-c ${nodes[0]}", "-f ${nodes[0]}")
stubs = r"""
uname() { echo aarch64; }
id() { echo 1000; }
systemctl() { echo mobile; }
dmesg() { echo 'phosh freezer thawed host idle'; }
runuser() {
    [[ $* == *GetActiveTime ]] || return 1
    if [[ -e checked ]]; then
        if [[ $mode != stalled ]]; then echo '91: 17 0 0 0 0 0 0 0 0 goodix-berlin' >proc/interrupts; fi
        if [[ $mode == reset ]]; then echo 'u 1'; else echo 'u 43'; fi
    else
        touch checked
        if [[ $mode == unlocked ]]; then echo 'u 0'; else echo 'u 41'; fi
    fi
}
"""
codes = {
    "+": (3, 57, 0), "-": (3, 57, -1), "s": (3, 47, 2), "p": (1, 330, 1), "r": (1, 330, 0),
    "x": (3, 53, 1234), "y": (3, 54, 2345), "X": (3, 0, 1234), "Y": (3, 1, 2345),
    ".": (0, 0, 0), "!": (0, 3, 0),
}


def check(events, *, mode="normal", valid=False):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for path in ("dev/input", "proc", "sys/bus/spi/devices/spi23.0", "sys/class/input/event7/device"):
            (root / path).mkdir(parents=True)
        device = root / "sys/class/input/event7/device"
        (device / "device").symlink_to(root / "sys/bus/spi/devices/spi23.0")
        (device / "name").write_text("other" if mode == "wrong" else "Goodix Berlin Capacitive TouchScreen")
        (root / "proc/cmdline").write_text("shiba.phosh_devpm=1\n")
        (root / "proc/interrupts").write_text("91: 15 0 0 0 0 0 0 0 0 goodix-berlin\n")
        raw = b"".join(struct.pack("<qqHHi", 0, 0, *codes[key]) for key in events)
        (root / "dev/input/event7").write_bytes(raw)
        proc = subprocess.run(["bash", "-c", stubs + source], cwd=root, capture_output=True,
                              env={"mode": mode, "PATH": os.environ["PATH"]}, timeout=5)
        assert (proc.returncode == 0) == valid, (events, mode, proc)
        assert proc.stdout in (b"", b"Ready for one tap\n",
                               b"Ready for one tap\nGoodix interrupt, press, release and Phosh lock time verified\n")
        assert (b"verified" in proc.stdout) == valid
        assert not proc.stderr


for seq in ("+p.-r.", "s+xypXY.x.-r.", "+p.-r.!"):
    check(seq, valid=True)
for seq in ("", "+p.", "+.-r.", "+p.-.", "x+p.-r.", "+p.!-r.", "+p.s-r.", "+p.r-.", "+p.-r", "+p.+-r."):
    check(seq)
for fault in ("unlocked", "reset", "stalled", "wrong"):
    check("+p.-r.", mode=fault)
print("Goodix tap, IRQ and lock timer checks passed with synthetic input.")
