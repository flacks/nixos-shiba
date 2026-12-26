#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Decode the Pixel 8 BCM4398 router interface capture from stdin, offline."""

import re
import sys

# Router offset, first interface offset, interface count and ID from the
# measured CoreInfo/InterfaceConfig pairs. See docs/wlan-pcie.md. The second
# BT entry has no descriptors. GCI starts at the same offset.
ROUTER = (
    (0x140, 0x118, 3, "CC"),
    (0x1C0, 0x140, 3, "PCIE2"),
    (0x240, 0x17C, 2, "ARMCA7"),
    (0x2C0, 0x190, 5, "D11"),
    (0x340, 0x1C0, 5, "D11"),
    (0x3C0, 0x1F0, 3, "D11"),
    (0x440, 0x210, 2, "D11_SAQM"),
    (0x4C0, 0x224, 2, "SYSMEM"),
    (0x540, 0x244, 2, "BT"),
    (0x5C0, 0x258, 0, "BT"),
    (0x640, 0x258, 3, "GCI"),
)
START, END = 0x118, 0x27C
PCIE2_DESC = (0x164 - START) // 4
PCIE2_PREFIX = [0x610001C0, 0x08000013, 0x20, 0x80000000]
TOTALS = "BAR0 interfaces words=89 last=278 reads=178 writes=0 cfg_checks=534 stable=1"


def extract(lines):
    """Accept one ordered table with or without the kernel log prefix."""
    words = []
    complete = False
    for line in lines:
        line = line.rstrip("\n").split("shiba-wlan-pcie: ", 1)[-1]
        if line.startswith("BAR0 interfaces"):
            if complete or line != TOTALS or len(words) != (END - START) // 4:
                raise ValueError("unexpected interface totals")
            complete = True
        elif line.startswith("BAR0 iface-data"):
            pos = START + 4 * len(words)
            prefix = f"BAR0 iface-data {pos:03x}="
            if complete or pos >= END or not line.startswith(prefix):
                raise ValueError(f"unexpected row at {pos:03x}")
            fields = line[len(prefix):].split("/")
            if len(fields) != min(4, (END - pos) // 4):
                raise ValueError(f"bad row length at {pos:03x}")
            for field in fields:
                offset = START + 4 * len(words)
                if not re.fullmatch("[0-9a-f]{8}", field):
                    raise ValueError(f"invalid data at {offset:03x}")
                if field == "ffffffff" and not (
                    (offset == 0x174 or (offset == 0x178 and words[-1] == 0xFFFFFFFF))
                    and words[PCIE2_DESC:PCIE2_DESC + 4] == PCIE2_PREFIX
                ):
                    raise ValueError(f"unexpected all-ones data at {offset:03x}")
                words.append(int(field, 16))
    if not complete:
        raise ValueError("missing interface totals")
    return words


def decode(words):
    """Walk the captured words in order. Never index by a device address."""
    if len(words) != (END - START) // 4:
        raise ValueError("incorrect capture length")
    pos = START
    rows = []

    def take():
        nonlocal pos
        if pos >= END:
            raise ValueError("truncated interface")
        value = words[(pos - START) // 4]
        pos += 4
        return value

    for owner, first, count, name in ROUTER:
        if pos != first:
            raise ValueError(f"{name} at {owner:03x} expected {first:03x}, got {pos:03x}")
        for _ in range(count):
            start = pos
            node, desc = take(), take()
            # nciutils.c ID_CORETYPE, ID_COREINFOPTR, ID_MI and ID_NADDR.
            if desc & (1 << 27) or (desc & 0x1FFF) != owner:
                raise ValueError(f"wrong core at {start:03x}, expected router {owner:03x}")
            master = bool(desc & (1 << 26))
            regions = (desc >> 24) & 3
            if master and regions:
                raise ValueError(f"master with address regions at {start:03x}")
            spans = []
            for _ in range(0 if master else regions + 1):
                addr = take()
                base = addr & 0xFFFFFF00
                if addr & 0x20:
                    base |= take() << 32
                    last = take() | (take() << 32)
                elif addr & 0x40:
                    last = take()
                else:
                    last = base + (1 << (8 + (addr & 31))) - 1
                if last < base or (not addr & 0x20 and last > 0xFFFFFFFF):
                    raise ValueError(f"invalid address range at {start:03x}")
                spans.append((base, last))
            # Measured from the descriptor word itself, after the node.
            if start + 4 + (desc >> 28) * 4 != pos:
                raise ValueError(f"incorrect next interface offset at {start:03x}")
            rows.append((start, owner, name, master, (desc >> 20) & 15, node, spans))
    if pos != END:
        raise ValueError(f"unexpected end at {pos:03x}")
    return rows


def register_windows(rows):
    """Apply nci_get_curmap to the measured non-bridge router cores."""
    windows = {}
    for _, owner, name, master, bp, _, spans in rows:
        # Pick region zero on the first PMNI slave for each router entry.
        # Nodes may be shared and distinct cores can have the same ID.
        if not master and 2 <= bp <= 8 and owner not in windows:
            windows[owner] = (name, *spans[0])
    return windows


def main():
    try:
        rows = decode(extract(sys.stdin))
    except ValueError as error:
        sys.exit(f"EROM2: {error}")
    print("offset router core     role   bp node     type regions")
    for start, owner, name, master, bp, node, spans in rows:
        role = "master" if master else "slave"
        regions = " ".join(f"{lo:08x}-{hi:08x}" for lo, hi in spans)
        print(f"{start:03x}    {owner:03x}    {name:8} {role:6} {bp:2} {node & ~7:08x} {node & 7:4} {regions or '-'}")
    print(f"{len(rows)} interfaces, {sum(len(row[-1]) for row in rows)} address regions")
    print("router core     register window")
    for owner, (name, lo, hi) in register_windows(rows).items():
        print(f"{owner:03x}    {name:8} {lo:08x}-{hi:08x}")


if __name__ == "__main__":
    main()
