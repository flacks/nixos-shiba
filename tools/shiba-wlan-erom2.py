#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Decode the Pixel 8 BCM4398 interface captures from stdin, offline."""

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
# Measured CoreInfo and InterfaceConfig pairs, ordered by EROM1 offset.
# Bind the interpretation of these words to the same boot as the capture.
# Names come from hndsoc.h where available. Use the ID for unknown entries.
CORE_PAIRS = (
    (0x00000065, 0x227C, "DAP"),
    (0x0003903B, 0x1294, "ACPHY"),
    (0x0003903B, 0x12A0, "ACPHY"),
    (0x0003A03B, 0x12AC, "ACPHY"),
    (0x0002E027, 0x12B8, "PMU"),
    (0x0000B04A, 0x12C4, "RADIODIG"),
    (0x0000B04A, 0x12D0, "RADIODIG"),
    (0x0000B04A, 0x12DC, "RADIODIG"),
    (0x0000B04A, 0x12E8, "RADIODIG"),
    (0x0000C04A, 0x12F4, "RADIODIG"),
    (0x0000C04A, 0x1300, "RADIODIG"),
    (0x0000C04A, 0x130C, "RADIODIG"),
    (0x0000C04A, 0x1318, "RADIODIG"),
    (0x0000D04A, 0x1324, "RADIODIG"),
    (0x0000D04A, 0x1330, "RADIODIG"),
    (0x0000705E, 0x133C, "SDTC"),
    (0x0000705E, 0x1348, "SDTC"),
    (0x00100060, 0x1354, "0x860"),
    (0x00100066, 0x1360, "0x866"),
    (0x00008055, 0x136C, "SPMI"),
    (0x00008055, 0x1378, "SPMI"),
    (0x0000305C, 0x1384, "HND_OOBR"),
    (0x0000D041, 0x1390, "SR"),
    (0x0000D041, 0x139C, "SR"),
    (0x0000D041, 0x13A8, "SR"),
    (0x0000D041, 0x13B4, "SR"),
    (0x0820043B, 0x13C0, "0x43B"),
    (0x09200420, 0x13D0, "CCI400"),
    (0x0A20043B, 0x13DC, "0x43B"),
    (0x0B20043B, 0x13F0, "0x43B"),
    (0x0C20043B, 0x1400, "0x43B"),
    (0x0D20043B, 0x140C, "0x43B"),
    (0x0E20043B, 0x1418, "0x43B"),
    (0x0F20043B, 0x1424, "0x43B"),
    (0x1820043B, 0x1430, "0x43B"),
)
EROM1 = tuple((8*i, cfg & 0xFFF, cfg >> 12, name) for i, (_, cfg, name) in enumerate(CORE_PAIRS))
BRIDGES = {8*i for i, (core, _, _) in enumerate(CORE_PAIRS) if core & (1 << 27)}
START, END = 0x118, 0x27C
CORES_END = 0x43C
PCIE2_DESC = (0x164 - START) // 4
PCIE2_PREFIX = [0x610001C0, 0x08000013, 0x20, 0x80000000]
TOTALS = "BAR0 interfaces words=89 last=278 reads=178 writes=0 cfg_checks=534 stable=1"
CORE_TOTALS = "BAR0 interfaces words=112 last=438 reads=224 writes=0 cfg_checks=672 stable=1"


def core_report():
    for i, (core, cfg, _) in enumerate(CORE_PAIRS):
        cid = core & 0xFFF
        if cid < 0xFF:
            cid += 0x800
        suffix = f"offset={8*i:03x}" if i else "reads=4 writes=0 cfg_checks=15 stable=1"
        yield (f"BAR0 coreinfo={core:08x} iface={cfg:08x} id={cid:03x} "
               f"rev={(core >> 12) & 255} interfaces={cfg >> 12} {suffix}")
    yield "BAR0 erom1 entries=35 last=114 reads=140 writes=0 cfg_checks=423 stable=1"


def extract(lines, *, cores=False):
    """Accept one ordered table with or without the kernel log prefix."""
    base, end, totals = (END, CORES_END, CORE_TOTALS) if cores else (START, END, TOTALS)
    inventory = list(core_report()) if cores else []
    matched = 0
    words = []
    complete = False
    for line in lines:
        line = line.rstrip("\n").split("shiba-wlan-pcie: ", 1)[-1]
        if cores and line.startswith(("BAR0 coreinfo=", "BAR0 erom1 ")):
            if matched >= len(inventory) or line != inventory[matched]:
                raise ValueError(f"unexpected EROM1 inventory row {matched}")
            matched += 1
        elif line.startswith("BAR0 interfaces"):
            if complete or line != totals or len(words) != (end - base) // 4:
                raise ValueError("unexpected interface totals")
            complete = True
        elif line.startswith("BAR0 iface-data"):
            if matched != len(inventory):
                raise ValueError("missing EROM1 inventory")
            pos = base + 4 * len(words)
            prefix = f"BAR0 iface-data {pos:03x}="
            if complete or pos >= end or not line.startswith(prefix):
                raise ValueError(f"unexpected row at {pos:03x}")
            fields = line[len(prefix):].split("/")
            if len(fields) != min(4, (end - pos) // 4):
                raise ValueError(f"bad row length at {pos:03x}")
            for field in fields:
                offset = base + 4 * len(words)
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


def decode(words, *, cores=False):
    """Walk the captured words in order. Never index by a device address."""
    inventory, table = (EROM1, "EROM1") if cores else (ROUTER, "router")
    base_offset, end = (END, CORES_END) if cores else (START, END)
    if len(words) != (end - base_offset) // 4:
        raise ValueError("incorrect capture length")
    pos = base_offset
    rows = []

    def take():
        nonlocal pos
        if pos >= end:
            raise ValueError("truncated interface")
        value = words[(pos - base_offset) // 4]
        pos += 4
        return value

    for owner, first, count, name in inventory:
        if pos != first:
            raise ValueError(f"{name} at {owner:03x} expected {first:03x}, got {pos:03x}")
        for _ in range(count):
            start = pos
            node, desc = take(), take()
            # nciutils.c ID_CORETYPE, ID_COREINFOPTR, ID_MI and ID_NADDR.
            if bool(desc & (1 << 27)) != cores or (desc & 0x1FFF) != owner:
                raise ValueError(f"wrong core at {start:03x}, expected {table} {owner:03x}")
            last_core = cores and start == 0x430
            if last_core and desc not in (0x08000110, 0x28000110):
                raise ValueError("unexpected final EROM1 descriptor")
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
            # Only the last advertised interface may use the zero end marker.
            if not (last_core and desc >> 28 == 0) and start + 4 + (desc >> 28) * 4 != pos:
                raise ValueError(f"incorrect next interface offset at {start:03x}")
            rows.append((start, owner, name, master, (desc >> 20) & 15, node, spans))
    if pos != end:
        raise ValueError(f"unexpected end at {pos:03x}")
    return rows


def register_windows(rows):
    """Apply nci_get_curmap to the two measured, disjoint sets of offsets."""
    windows = {}
    for _, owner, name, master, bp, _, spans in rows:
        # Bridges use their first slave. Other cores require a PMNI slave.
        # Nodes may be shared and distinct cores can have the same ID.
        if not master and (owner in BRIDGES or 2 <= bp <= 8) and owner not in windows:
            windows[owner] = (name, *spans[0])
    return windows


def main():
    if sys.argv[1:] not in ([], ["--cores"]):
        sys.exit("usage: shiba-wlan-erom2.py [--cores] < capture.log")
    cores = bool(sys.argv[1:])
    label = "EROM1 " if cores else "router"
    try:
        rows = decode(extract(sys.stdin, cores=cores), cores=cores)
    except ValueError as error:
        sys.exit(f"EROM2: {error}")
    print(f"offset {label} core     role   bp node     type regions")
    for start, owner, name, master, bp, node, spans in rows:
        role = "master" if master else "slave"
        regions = " ".join(f"{lo:08x}-{hi:08x}" for lo, hi in spans)
        print(f"{start:03x}    {owner:03x}    {name:8} {role:6} {bp:2} {node & ~7:08x} {node & 7:4} {regions or '-'}")
    print(f"{len(rows)} interfaces, {sum(len(row[-1]) for row in rows)} address regions")
    print(f"{label} core     register window")
    for owner, (name, lo, hi) in register_windows(rows).items():
        print(f"{owner:03x}    {name:8} {lo:08x}-{hi:08x}")


if __name__ == "__main__":
    main()
