# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the offline decoder without a board, a kernel or firmware."""
from pathlib import Path
import runpy

tool = runpy.run_path(str(Path(__file__).resolve().parents[2] / "tools/shiba-wlan-erom2.py"))
decode, extract = tool["decode"], tool["extract"]


def reject(fn, value):
    try:
        fn(value)
    except ValueError:
        return
    raise AssertionError("accepted invalid capture")


# Synthetic interfaces at the measured byte offsets. Include the measured
# PCIe region formats, with the final inclusive limit spanning two words.
payloads = {
    "m": (1 << 26, []),
    "s": (0, [0x18000004]),
    "b": (0, [0x18000040, 0x18001FFF]),
    "t": (1 << 24, [0x18000004, 0x18100003]),
    "w": (0, [0x18000020, 2, 0x18003FFF, 2]),
    "p": (3 << 24, [0x18001004, 0x18002004, 0x18003004, 0x1800D004]),
    "l": (1 << 24, [0x08000013, 0x20, 0x80000000, 0xFFFFFFFF, 0xFFFFFFFF]),
}
words = []
for i, pattern in enumerate(("mmw", "mpl", "ms", "mmmss", "mmmss", "mss", "ms", "bt", "ms", "", "sss")):
    for kind in pattern:
        flags, payload = payloads[kind]
        bp = 0 if kind == "l" else 3
        desc = (1 + len(payload)) << 28 | flags | bp << 20 | (0x140 + i * 0x80)
        words.extend([0x18100001, desc, *payload])
assert len(words) == 89
lines = ["BAR0 iface-data %03x=" % (0x118 + 4*i) + "/".join(f"{x:08x}" for x in words[i:i+4])
         for i in range(0, 89, 4)] + [tool["TOTALS"]]
assert extract(lines) == extract(["[ 0.123] shiba-wlan-pcie: " + s + "\n" for s in lines]) == words
assert extract(lines)[23:25] == [0xFFFFFFFF] * 2
for i, word in ((4, "610001c0"), (5, "08000013"), (5, "00000020"),
                (5, "80000000"), (5, "ffffffff")):
    bad = lines.copy()
    bad[i] = bad[i].replace(word, word[:-1] + "1")
    reject(extract, bad)
rows = decode(words)
assert len(rows) == 30 and rows[0][:6] == (0x118, 0x140, "CC", True, 3, 0x18100001)
assert rows[2][-1] == [(0x218000000, 0x218003FFF)]
assert rows[4][0] == 0x148 and rows[4][-1][0] == (0x18001000, 0x18001FFF)
assert rows[5][0] == 0x160 and rows[5][-1] == [
    (0x08000000, 0x0FFFFFFF), (0x8000000000000000, 0xFFFFFFFFFFFFFFFF)
]
assert rows[23][-1] == [(0x18000000, 0x18001FFF)]
assert rows[24][-1] == [(0x18000000, 0x18000FFF), (0x18100000, 0x181007FF)]
assert [r[1] for r in rows[-3:]] == [0x640] * 3 and rows[-3][0] == 0x258
windows = tool["register_windows"](rows)
assert windows[0x1C0] == ("PCIE2", 0x18001000, 0x18001FFF)
assert 0x5C0 not in windows and windows[0x4C0] == ("SYSMEM", 0x18000000, 0x18001FFF)
assert [owner for owner, (name, *_) in windows.items() if name == "D11"] == [0x2C0, 0x340, 0x3C0]
for bp in range(16):
    slave = (0x120, 0x140, "CC", False, bp, 0, [(0x18000000, 0x18000FFF)])
    assert bool(tool["register_windows"]([slave])) == (2 <= bp <= 8)
for i in range(len(lines)):
    reject(extract, lines[:i] + lines[i+1:])
    reject(extract, lines[:i] + lines[i:] + lines[i:])
for value in ["ffffffff", "00000000/00000001", "0000000g", "1"]:
    reject(extract, lines[:-2] + ["BAR0 iface-data 278=" + value, lines[-1]])
for i in range(len(words)):
    reject(decode, words[:i] + words[i+1:])
for i, value in ((1, words[1] ^ 0x80), (1, words[1] | 1 << 27), (1, words[1] | 1 << 24),
                 (1, words[1] ^ 1 << 28), (9, 1), (-1, 0x18000020), (-1, 0xFFFFFF1F)):
    bad = words.copy()
    bad[i] = value
    reject(decode, bad)
print("BCM4398 EROM2 interface boundaries, region formats and rejection cases passed.")
