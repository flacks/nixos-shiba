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

# Use the measured core boundaries but synthetic one- to three-region
# descriptors. Give bridges BP 0 and reuse a node across all the cores.
inventory = tool["EROM1"]
assert len(inventory) == 35 and sum(r[2] for r in inventory) == 36
core_words = []
for i, (owner, first, count, _) in enumerate(inventory):
    assert owner == 8*i and first == 0x27C + 4*len(core_words)
    end = inventory[i+1][1] if i+1 < len(inventory) else 0x43C
    size = (end - first) // (4 * count)
    bp = 0 if owner >= 0xD0 else 3
    desc = (size-1) << 28 | 1 << 27 | (size-3) << 24 | bp << 20 | owner
    for _ in range(count):
        core_words.extend([0x18500000, desc, *[0x18000004 + j*0x1000 for j in range(size-2)]])
assert len(core_words) == 112
core_lines = list(tool["core_report"]())
assert len(core_lines) == 36 and "coreinfo=0003903b iface=00001294" in core_lines[1]
core_lines += ["BAR0 iface-data %03x=" % (0x27C + 4*i) +
               "/".join(f"{x:08x}" for x in core_words[i:i+4]) for i in range(0, 112, 4)]
core_lines.append(tool["CORE_TOTALS"])


def parse_cores(records):
    return decode(extract(records, cores=True), cores=True)


core_rows = parse_cores(core_lines)
assert len(core_rows) == 36 and core_rows[-1][:2] == (0x430, 0x110)
assert len(tool["register_windows"](core_rows)) == 35
assert len(core_rows[29][-1]) == 3
reject(extract, core_lines)
reject(parse_cores, lines)
reject(parse_cores, core_lines[36:])
for old, new in (("0003903b", "1003903b"), ("00001294", "00001298")):
    reject(parse_cores, [core_lines[0], core_lines[1].replace(old, new), *core_lines[2:]])
for i in range(len(core_lines)):
    reject(parse_cores, core_lines[:i] + core_lines[i+1:])
    reject(parse_cores, core_lines[:i] + core_lines[i:] + core_lines[i:])
assert core_words[-2] == 0x28000110
assert decode(core_words[:-2] + [0x08000110, core_words[-1]], cores=True) == core_rows
for last in (0x18000020, 0x18000040):
    reject(lambda values: decode(values, cores=True), core_words[:-1] + [last])
for old, new in (("42c=", "430="), ("28000110", "08100110"), ("18000004", "ffffffff")):
    tail = core_lines[-2].replace(old, new)
    assert tail != core_lines[-2]
    reject(parse_cores, core_lines[:-2] + [tail, tool["CORE_TOTALS"]])
for start, *_ in core_rows:
    idx = (start-0x27C)//4 + 1
    for mask in [1 << 28, 1 << 27, 1 << 24, 8]:
        bad = core_words.copy()
        bad[idx] ^= mask
        reject(lambda values: decode(values, cores=True), bad)
print("BCM4398 EROM1 interface ownership, boundaries and bridge selection passed.")
